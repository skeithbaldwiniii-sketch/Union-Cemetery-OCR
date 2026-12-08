"""Review reconciled new date conflicts without modifying source files.
Usage: python cemetery_review_new.py PDF WORKBOOK V4_RUN RECONCILIATION_DIR
Requires PyMuPDF and openpyxl; Tkinter is part of standard Windows Python.
"""
import argparse,base64,csv,datetime,hashlib,json,sqlite3,sys
from pathlib import Path
import fitz
import openpyxl


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_queue(pdf,workbook,run,reconciliation):
    summary=json.loads((run/'summary.json').read_text(encoding='utf-8'))
    if summary.get('parser_version')!='4.0-date-candidates':raise ValueError('Select the version 4 run.')
    for path,suffix in [(pdf,'.pdf'),(workbook,'.xlsx')]:
        expected=[v for k,v in summary['source_sha256'].items() if k.lower().endswith(suffix)]
        if expected!=[digest(path)]:raise ValueError('Source file differs from the version 4 run: '+path.name)
    mapping=json.loads((reconciliation/'mapped_reviews.json').read_text(encoding='utf-8'))
    if sorted(mapping['new_run_source_hashes'].values())!=sorted(summary['source_sha256'].values()):raise ValueError('Reconciliation source files do not match this run.')
    records={r['candidate_id']:r for r in json.loads((run/'parsed_records.json').read_text(encoding='utf-8'))}
    def read(path):
        with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
    comparisons=read(run/'date_comparison.csv');current={(r['candidate_id'],r['field']):r for r in comparisons}
    prior={(cid,e['original_item']['field']):e for e in mapping['decisions'] if e['status']=='mapped_review_preserved' for cid in e['new_candidate_ids'] if e['original_item']['kind']=='Date comparison'}
    queue=[]
    def append(row,previous=None):
        rec=records[row['candidate_id']]
        if row['pdf_page']!=str(rec['pdf_page']):raise ValueError('Source page mismatch.')
        diag=rec['date_diagnostics'][row['field']]
        note=''
        if previous:
            choice=previous['choice'];note=f"Previous review: {choice['action']}, value {choice['value']}. Reason: {choice['note']}\nThe extraction boundary changed. Reaffirm or revise against the corrected evidence.\n\n"
        queue.append(dict(id=f"v4:{row['candidate_id']}:{row['field']}",kind='Date comparison',page=rec['pdf_page'],
            title=rec['name_raw'],field=row['field'],original=row['workbook_value'] or '(blank)',original_value=row['workbook_value'],
            proposed=row['ocr_value'] or '(not parsed)',proposed_value=row['ocr_value'],
            scope={'candidate_id':row['candidate_id'],'excel_row':int(row['excel_row']),'sheet':'Sheet1'},
            detail=note+f"Lot {rec['lot']}, division {rec.get('lot_division') or '-'}, site {rec['site']}. Match is provisional.\n\nDate extraction evidence:\n"+json.dumps(diag,indent=2)+"\n\nRecord text (may contain extraction errors):\n"+rec['raw_text'],bbox=rec['bbox']))
    # Changed evidence is separate from the new-conflict queue, and shown first.
    for entry in mapping['decisions']:
        if entry['status']!='mapped_but_source_text_changed':continue
        ids=entry['new_candidate_ids']
        if len(ids)!=1:raise ValueError('Ambiguous changed-evidence record.')
        row=current[(ids[0],entry['original_item']['field'])]
        if row['excel_row']!=str(entry['original_item']['scope']['excel_row']):raise ValueError('Changed workbook association.')
        append(row,entry)
    for row in read(reconciliation/'new_date_queue.csv'):
        key=(row['candidate_id'],row['field'])
        if key in prior:raise ValueError('Already reviewed item unexpectedly present in new queue.')
        actual=current.get(key)
        if actual is None or any(row.get(k)!=v for k,v in actual.items()):raise ValueError('Reconciliation queue differs from this run. Recreate reconciliation.')
        if not any(it['id']==f"v4:{key[0]}:{key[1]}" for it in queue):append(actual)
    provenance={'pdf_sha256':digest(pdf),'workbook_sha256':digest(workbook),
        'records_sha256':digest(run/'parsed_records.json'),'comparisons_sha256':digest(run/'date_comparison.csv'),
        'mapping_sha256':digest(reconciliation/'mapped_reviews.json'),
        'queue_sha256':hashlib.sha256(json.dumps(queue,sort_keys=True).encode()).hexdigest()}
    return queue,provenance


class Decisions:
    def __init__(self,path,provenance):
        self.db=sqlite3.connect(path)
        self.db.execute('CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY,value TEXT)')
        self.db.execute('CREATE TABLE IF NOT EXISTS events (sequence INTEGER PRIMARY KEY,item_id TEXT,action TEXT,value TEXT,note TEXT,created_utc TEXT,item_json TEXT)')
        current=dict(self.db.execute('SELECT key,value FROM metadata'))
        if current and current!=provenance:
            self.db.close();raise ValueError('Review database belongs to different inputs/results. Use a new review database.')
        if not current:
            self.db.executemany('INSERT INTO metadata VALUES (?,?)',provenance.items());self.db.commit()
    def latest(self):
        data={}
        for r in self.db.execute('SELECT item_id,action,value,note,created_utc FROM events ORDER BY sequence'):
            data[r[0]]=dict(action=r[1],value=r[2],note=r[3],created_utc=r[4])
        return data
    def save(self,item,action,value,note):
        with self.db:
            self.db.execute('INSERT INTO events(item_id,action,value,note,created_utc,item_json) VALUES (?,?,?,?,?,?)',
                (item['id'],action,value,note,datetime.datetime.now(datetime.timezone.utc).isoformat(),json.dumps(item)))
    def export(self,path):
        rows=[dict(sequence=r[0],item_id=r[1],action=r[2],value=r[3],note=r[4],created_utc=r[5],item=json.loads(r[6])) for r in self.db.execute('SELECT * FROM events ORDER BY sequence')]
        payload={'provenance':dict(self.db.execute('SELECT key,value FROM metadata')),'latest':self.latest(),'history':rows,'applied_to_workbook':False,'applied_to_parser':False}
        target=Path(path);tmp=target.with_suffix(target.suffix+'.tmp')
        tmp.write_text(json.dumps(payload,indent=2),encoding='utf-8');tmp.replace(target)


def launch(pdf,run,queue,store):
    import tkinter as tk
    from tkinter import ttk,messagebox,simpledialog,filedialog
    root=tk.Tk();root.title('Union Cemetery - record review');root.geometry(f'{min(1280,root.winfo_screenwidth()-60)}x{min(850,root.winfo_screenheight()-100)}');root.minsize(800,560)
    doc=fitz.open(pdf)
    state={'index':0,'image':None,'page':None,'mode':'context','scale':1.7,'fit':True}
    status=tk.StringVar();ttk.Label(root,textvariable=status,padding=8).pack(fill='x')
    panes=ttk.Panedwindow(root,orient='horizontal');panes.pack(fill='both',expand=True)
    left=ttk.Frame(panes);right=ttk.Frame(panes,padding=10);panes.add(left,weight=3);panes.add(right,weight=2)
    tools=ttk.Frame(left);tools.pack(fill='x')
    viewport=ttk.Frame(left);viewport.pack(fill='both',expand=True)
    canvas=tk.Canvas(viewport,background='#dddddd');sy=ttk.Scrollbar(viewport,orient='vertical',command=canvas.yview);sx=ttk.Scrollbar(viewport,orient='horizontal',command=canvas.xview)
    canvas.configure(yscrollcommand=sy.set,xscrollcommand=sx.set);sy.pack(side='right',fill='y');sx.pack(side='bottom',fill='x');canvas.pack(fill='both',expand=True)
    right.columnconfigure(0,weight=1);right.rowconfigure(0,weight=1)
    details_frame=ttk.Frame(right);details_frame.grid(row=0,column=0,sticky='nsew')
    text=tk.Text(details_frame,wrap='word',height=8,width=35,font=('Segoe UI',11))
    text_scroll=ttk.Scrollbar(details_frame,orient='vertical',command=text.yview)
    text.configure(yscrollcommand=text_scroll.set)
    text_scroll.pack(side='right',fill='y');text.pack(fill='both',expand=True)
    ttk.Label(right,text='Review reason (required for a decision)').grid(row=1,column=0,sticky='w',pady=(6,2))
    note=tk.Text(right,height=3,width=30,wrap='word');note.grid(row=2,column=0,sticky='ew')
    ttk.Label(right,text='Decisions save immediately; source files stay unchanged.',wraplength=360).grid(row=3,column=0,sticky='ew',pady=4)
    buttons=ttk.Frame(right);buttons.grid(row=4,column=0,sticky='ew')
    def item():return queue[state['index']]
    def render():
        page=doc[state['page']-1];clip=None
        if state['mode']=='context' and state['page']==item()['page'] and item()['bbox']:
            b=item()['bbox'];clip=fitz.Rect(0,max(0,b[1]-55),page.rect.width,min(page.rect.height,b[3]+20))
        root.update_idletasks()
        width=(clip or page.rect).width
        scale=max(.25,(canvas.winfo_width()-8)/width) if state['fit'] else state['scale']
        pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),clip=clip,alpha=False)
        state['image']=tk.PhotoImage(data=base64.b64encode(pix.tobytes('png')).decode())
        canvas.delete('all');canvas.create_image(0,0,image=state['image'],anchor='nw');canvas.configure(scrollregion=(0,0,pix.width,pix.height));canvas.yview_moveto(0);canvas.xview_moveto(0)
    def show():
        it=item();state['page']=it['page'];state['mode']='context';latest=store.latest();old=latest.get(it['id'])
        remaining=sum(x['id'] not in latest or latest[x['id']]['action'] in ['deferred','reopened'] for x in queue)
        status.set(f"Item {state['index']+1}/{len(queue)} | {remaining} pending/deferred | PDF page {it['page']} (not printed page label)")
        details=f"{it['kind']}\n{it['title']}\n\nField: {it['field']}\nWorkbook / current value: {it['original']}\nExtracted / proposed value: {it['proposed']}\n\nScope: {json.dumps(it['scope'])}\n\n{it['detail']}"
        if old:details+=f"\n\nSaved decision: {old['action']}\nValue: {old['value']}\nReason: {old['note']}"
        text.configure(state='normal');text.delete('1.0','end');text.insert('1.0',details);text.configure(state='disabled')
        note.delete('1.0','end');render()
    def move(delta):state['index']=(state['index']+delta)%len(queue);show()
    def next_pending():
        latest=store.latest()
        for step in range(1,len(queue)+1):
            i=(state['index']+step)%len(queue)
            if queue[i]['id'] not in latest or latest[queue[i]['id']]['action'] in ['deferred','reopened']:
                state['index']=i;show();return
        show();messagebox.showinfo('Review','All items in this queue have decisions. Missing/unparsed values and unmatched records still need separate review.')
    def decide(action):
        it=item();reason=note.get('1.0','end').strip()
        if action!='deferred' and not reason:messagebox.showwarning('Reason needed','Add a short reason based on the scan.');return
        if action=='accept_proposed':value=it['proposed_value']
        elif action=='keep_current':value=it['original_value']
        elif action=='custom':
            value=simpledialog.askstring('Corrected value','Enter the reviewed value. Leave empty only to explicitly mark the field blank.',parent=root)
            if value is None:return
            if not value and not messagebox.askyesno('Blank value','Record an explicitly blank value?'):return
        else:value=''
        if action=='accept_proposed' and it['kind']=='Date comparison':
            try:
                if len(value)==4:datetime.datetime.strptime(value,'%Y')
                elif len(value)==7:datetime.datetime.strptime(value,'%Y-%m')
                else:datetime.datetime.strptime(value,'%Y-%m-%d')
            except ValueError:messagebox.showwarning('Invalid date','The extracted date is invalid. Enter a corrected value or defer.');return
        try:store.save(it,action,value,reason)
        except sqlite3.Error as e:messagebox.showerror('Not saved',str(e));return
        next_pending()
    def export():
        path=filedialog.asksaveasfilename(initialdir=str(run),initialfile='additional_review_decisions.json',defaultextension='.json')
        if path:
            try:store.export(path);messagebox.showinfo('Exported','Decision history exported. Sources remain unchanged.')
            except OSError as e:messagebox.showerror('Export failed',str(e))
    def page_step(delta):state['page']=max(1,min(len(doc),state['page']+delta));state['mode']='full';render();status.set(f"Evidence PDF page {state['page']} | reviewing item on PDF page {item()['page']}")
    def full():state['mode']='full';state['page']=item()['page'];render()
    def zoom(delta):state['fit']=False;state['scale']=max(.8,min(3,state['scale']+delta));render()
    def fit_width():state['fit']=True;render()
    for label,fn in [('Previous page',lambda:page_step(-1)),('Full page',full),('Next page',lambda:page_step(1)),('Fit width',fit_width),('Zoom +',lambda:zoom(.3)),('Zoom -',lambda:zoom(-.3))]:ttk.Button(tools,text=label,command=fn).pack(side='left')
    for row,(label,action) in enumerate([('Accept extracted / proposed','accept_proposed'),('Keep workbook / current','keep_current'),('Enter correction','custom'),('Defer','deferred')]):ttk.Button(buttons,text=label,command=lambda a=action:decide(a)).grid(row=row//2,column=row%2,sticky='ew',padx=2,pady=3)
    buttons.columnconfigure(0,weight=1);buttons.columnconfigure(1,weight=1)
    nav=ttk.Frame(right);nav.grid(row=5,column=0,sticky='ew',pady=4)
    nav.columnconfigure(0,weight=1);nav.columnconfigure(1,weight=1)
    for i,(label,fn) in enumerate([('Previous item',lambda:move(-1)),('Next item',lambda:move(1)),('Next pending',next_pending),('Export decisions',export)]):ttk.Button(nav,text=label,command=fn).grid(row=i//2,column=i%2,sticky='ew',padx=2,pady=2)
    resize_job={'id':None}
    def resized(event=None):
        if not state['fit']:return
        if resize_job['id'] is not None:root.after_cancel(resize_job['id'])
        def refit():
            resize_job['id']=None
            if canvas.winfo_width()>100:render()
        resize_job['id']=root.after(180,refit)
    canvas.bind('<Configure>',resized)
    root.after(250,resized)
    def close():
        if resize_job['id'] is not None:root.after_cancel(resize_job['id'])
        doc.close();store.db.close();root.destroy()
    root.protocol('WM_DELETE_WINDOW',close)
    latest=store.latest()
    for i,it in enumerate(queue):
        if it['id'] not in latest or latest[it['id']]['action'] in ['deferred','reopened']:state['index']=i;break
    show();root.mainloop()


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('pdf',type=Path);p.add_argument('workbook',type=Path);p.add_argument('run',type=Path);p.add_argument('reconciliation',type=Path);p.add_argument('--check',action='store_true',help='Validate inputs and print queue counts without opening a window or saving decisions.')
    a=p.parse_args()
    try:
        queue,provenance=load_queue(a.pdf,a.workbook,a.run,a.reconciliation)
        if not queue:print('No items in this review scope. Other validation work may remain.');return
        if a.check:
            from collections import Counter
            print(json.dumps({'items':len(queue),'kinds':dict(Counter(x['kind'] for x in queue)),'sources_verified':True},indent=2));return
        store=Decisions(a.reconciliation/'additional_review.sqlite',provenance);launch(a.pdf,a.run,queue,store)
    except (OSError,ValueError,sqlite3.Error,KeyError) as e:p.exit(1,f'Review could not start: {e}\n')

if __name__=='__main__':main()
