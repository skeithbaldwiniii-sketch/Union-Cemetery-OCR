"""Read-only scan/OCR/parser/workbook inspector for cemetery_v2 output.
Run: python cemetery_inspect_fit.py data/book_i.pdf data/plat_a.xlsx runs/plat_a_002
--check validates inputs and field mappings without starting Tkinter.
No review decisions or source values are changed.
"""
import argparse,base64,csv,datetime,hashlib,json,re
from pathlib import Path
import fitz,openpyxl


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def display(v):
    if v is None:return '(blank)'
    if isinstance(v,(datetime.date,datetime.datetime)):return v.isoformat().split('T')[0]
    return str(v)


def load(pdf,workbook,run):
    summary=json.loads((run/'summary.json').read_text(encoding='utf-8'))
    if summary.get('parser_version') not in ['2.0-lot-divisions','3.0-record-boundaries','4.0-date-candidates']:raise ValueError('Select your cemetery_v2 run.')
    hashes=summary['source_sha256']
    for path,suffix in [(pdf,'.pdf'),(workbook,'.xlsx')]:
        expected=[v for k,v in hashes.items() if k.lower().endswith(suffix)]
        if expected!=[sha(path)]:raise ValueError(f'{path.name} does not match this extraction run.')
    records=json.loads((run/'parsed_records.json').read_text(encoding='utf-8'))
    with (run/'record_links.csv').open(encoding='utf-8-sig',newline='') as f:links={r['candidate_id']:r for r in csv.DictReader(f)}
    wb=openpyxl.load_workbook(workbook,read_only=True,data_only=True)
    try:
        values=list(wb.active.values);sheet=wb.active.title
    finally:wb.close()
    headers=values[0];rows={};plat=lot=None
    for n,vals in enumerate(values[1:],2):
        d=dict(zip(headers,vals));plat=d['Plat'] if d['Plat'] is not None else plat;lot=d['Lot'] if d['Lot'] is not None else lot
        rows[n]={'stored':d,'effective':{**d,'Plat':plat,'Lot':lot}}
    assert len(links)==len(records)
    return records,links,rows,headers,sheet


def comparison(rec,manual,headers):
    result=[]
    for h in headers:
        value=display(manual['effective'].get(h)) if manual else '(no workbook row selected)'
        if manual and h in ['Plat','Lot'] and manual['stored'].get(h) is None:value+=' [carried forward]'
        if h in ['Birthday','Death Day','Burial']:
            parsed=rec.get(h) or '(not parsed)'
            diag=rec.get('date_diagnostics',{}).get(h,{})
            tokens='; '.join(x['raw']+' ['+x['method']+']' for x in diag.get('assertions',[]))
            status=(diag.get('status','Candidate date')+'; OCR: '+tokens+'; NOT VERIFIED')
        elif h=='Plat':parsed='A';status='Assigned from selected book section'
        elif h=='Lot':parsed=rec.get('lot') or '(unknown)';status='Detected lot; not verified'
        elif h=='Site':parsed=rec.get('site') or '(unknown)';status='Detected site; not verified'
        elif h in ['Last Name','First Name/Initial','Middle Name/Initial']:
            parsed='NOT IMPLEMENTED';status='Parser stores one name_raw string; no component split'
        else:parsed='NOT IMPLEMENTED';status='No structured extraction for this column yet'
        result.append((h,value,parsed,status))
    result.append(('Full extracted name','See workbook name components',rec['name_raw'],'OCR/parser candidate; not an accepted name'))
    result.append(('Lot division','Not in original workbook',rec.get('lot_division') or '(none)','Separate from GIS base lot'))
    return result


def launch(pdf,records,links,rows,headers,sheet):
    import tkinter as tk
    from tkinter import ttk,messagebox
    root=tk.Tk();root.title('Union Cemetery - full record inspector (read only)')
    root.geometry(f'{min(1500,root.winfo_screenwidth()-60)}x{min(900,root.winfo_screenheight()-100)}');root.minsize(850,600)
    state={'rec':None,'page':None,'image':None,'mode':'context','zoom':1.7,'fit':True}
    doc=fitz.open(pdf);status=tk.StringVar();query=tk.StringVar();rowvar=tk.StringVar()
    top=ttk.Frame(root,padding=5);top.pack(fill='x')
    ttk.Label(top,text='Find name, candidate ID, or PDF page:').pack(side='left');ttk.Entry(top,textvariable=query,width=30).pack(side='left',padx=5)
    ttk.Label(root,textvariable=status,padding=5).pack(fill='x')
    panes=ttk.Panedwindow(root,orient='horizontal');panes.pack(fill='both',expand=True)
    sidebar=ttk.Frame(panes);evidence=ttk.Frame(panes);right=ttk.Frame(panes);panes.add(sidebar,weight=1);panes.add(evidence,weight=3);panes.add(right,weight=3)
    listing=tk.Listbox(sidebar,width=24,exportselection=False);ls=ttk.Scrollbar(sidebar,command=listing.yview);listing.configure(yscrollcommand=ls.set);ls.pack(side='right',fill='y')
    lx=ttk.Scrollbar(sidebar,orient='horizontal',command=listing.xview);listing.configure(xscrollcommand=lx.set);lx.pack(side='bottom',fill='x');listing.pack(fill='both',expand=True)
    toolbar=ttk.Frame(evidence);toolbar.pack(fill='x')
    frame=ttk.Frame(evidence);frame.pack(fill='both',expand=True)
    canvas=tk.Canvas(frame,background='#ddd');ys=ttk.Scrollbar(frame,command=canvas.yview);xs=ttk.Scrollbar(frame,orient='horizontal',command=canvas.xview)
    canvas.configure(yscrollcommand=ys.set,xscrollcommand=xs.set);ys.pack(side='right',fill='y');xs.pack(side='bottom',fill='x');canvas.pack(fill='both',expand=True)
    chooser=ttk.Frame(right,padding=5);chooser.pack(fill='x')
    ttk.Label(chooser,text='Workbook row:').pack(side='left');ttk.Entry(chooser,textvariable=rowvar,width=8).pack(side='left',padx=4)
    ttk.Label(right,text='Manual row selection is for inspection only; it does not establish a match.',wraplength=450,padding=5).pack(fill='x')
    tabs=ttk.Notebook(right);tabs.pack(fill='both',expand=True)
    fields=ttk.Frame(tabs);raw_frame=ttk.Frame(tabs);page_frame=ttk.Frame(tabs)
    tabs.add(fields,text='Field comparison');tabs.add(raw_frame,text='Parser input text');tabs.add(page_frame,text='PDF text in context')
    tree=ttk.Treeview(fields,columns=('field','workbook','parsed','status'),show='headings',height=8)
    for col,title,width in [('field','Field',135),('workbook','Workbook',160),('parsed','Parser output',170),('status','Extraction status',270)]:tree.heading(col,text=title);tree.column(col,width=width,stretch=False)
    vs=ttk.Scrollbar(fields,command=tree.yview);hs=ttk.Scrollbar(fields,orient='horizontal',command=tree.xview);tree.configure(yscrollcommand=vs.set,xscrollcommand=hs.set);vs.pack(side='right',fill='y');hs.pack(side='bottom',fill='x');tree.pack(fill='both',expand=True)
    def textbox(parent):
        box=tk.Text(parent,wrap='word',height=8,width=30);scroll=ttk.Scrollbar(parent,command=box.yview);box.configure(yscrollcommand=scroll.set);scroll.pack(side='right',fill='y');box.pack(fill='both',expand=True);return box
    raw=textbox(raw_frame);page_text=textbox(page_frame)
    ttk.Label(right,text='Double-click a field to read its full values. Nothing is written to the workbook or review database.',wraplength=440,padding=6).pack(fill='x')
    selected_text=tk.Text(right,height=6,width=30,wrap='word');selected_text.pack(fill='x',padx=5,pady=5)
    def put(box,text):box.configure(state='normal');box.delete('1.0','end');box.insert('1.0',text);box.configure(state='disabled')
    def populate():
        rec=state['rec']
        try:n=int(rowvar.get()) if rowvar.get().strip() else None
        except ValueError:messagebox.showwarning('Row','Enter an Excel row number.');return
        if n is not None and n not in rows:messagebox.showwarning('Row','That row is not in the workbook.');return
        tree.delete(*tree.get_children())
        for line in comparison(rec,rows.get(n),headers):tree.insert('','end',values=line)
        put(selected_text,'Select or double-click a field above to read full values here.')
    def context():
        p=doc[state['page']-1];rec=state['rec'];clip=p.rect
        if state['mode']=='context' and state['page']==rec['pdf_page']:
            b=rec['bbox'];clip=fitz.Rect(0,max(0,b[1]-45),p.rect.width,min(p.rect.height,b[3]+25))
        return p,clip
    def render():
        p,clip=context()
        root.update_idletasks()
        scale=max(.25,(canvas.winfo_width()-8)/clip.width) if state['fit'] else state['zoom']
        pix=p.get_pixmap(matrix=fitz.Matrix(scale,scale),clip=clip,alpha=False)
        state['image']=tk.PhotoImage(data=base64.b64encode(pix.tobytes('png')).decode());canvas.delete('all');canvas.create_image(0,0,anchor='nw',image=state['image']);canvas.configure(scrollregion=(0,0,pix.width,pix.height));canvas.yview_moveto(0)
        put(page_text,'Existing PDF text layer from the displayed context, geometrically sorted. May contain adjacent people and OCR errors. This is NOT independent recognition.\n\n'+p.get_text(clip=clip,sort=True))
    def select(event=None):
        sel=listing.curselection()
        if not sel:return
        rec=filtered[sel[0]];state['rec']=rec;state['page']=rec['pdf_page'];state['mode']='context';link=links[rec['candidate_id']];rowvar.set(link['excel_row'])
        flags=[]
        if re.search(r'\b(Burial|Birth|Death|Cause|Age)\b',rec['name_raw'],re.I):flags.append('field label found inside name')
        if not link['excel_row']:flags.append('no accepted workbook link')
        status.set(f"{rec['candidate_id']} | PDF page {rec['pdf_page']} | {sheet} row {link['excel_row'] or 'unlinked'} | {', '.join(flags) or 'Provisional match; not validated'}")
        put(raw,'Text supplied to the parser for this detected record. Candidate boundaries may be incorrect.\n\n'+rec['raw_text']);populate();render()
    filtered=[]
    def search():
        q=query.get().strip().lower();filtered[:]=[r for r in records if not q or q in r['name_raw'].lower() or q==r['candidate_id'].lower() or q==str(r['pdf_page'])]
        listing.delete(0,'end')
        for rec in filtered:listing.insert('end',f"p{rec['pdf_page']} {rec['name_raw']}")
        if filtered:listing.selection_set(0);select()
        else:status.set('No candidates match. This list includes detected candidates only; omitted source entries will not appear.')
    def page(delta):state['page']=max(1,min(len(doc),state['page']+delta));state['mode']='full';render()
    def full():state['page']=state['rec']['pdf_page'];state['mode']='full';render()
    def zoom(delta):state['fit']=False;state['zoom']=max(.7,min(3,state['zoom']+delta));render()
    def fit_width():state['fit']=True;render()
    def field_detail(event=None):
        sel=tree.selection()
        if sel:
            v=tree.item(sel[0],'values');put(selected_text,f'FIELD: {v[0]}\nWORKBOOK: {v[1]}\nPARSER: {v[2]}\nSTATUS: {v[3]}')
    ttk.Button(top,text='Find',command=search).pack(side='left');ttk.Button(chooser,text='Inspect row',command=populate).pack(side='left')
    for label,fn in [('Prev page',lambda:page(-1)),('Full page',full),('Next page',lambda:page(1)),('Fit width',fit_width),('+',lambda:zoom(.3)),('-',lambda:zoom(-.3))]:ttk.Button(toolbar,text=label,command=fn).pack(side='left')
    listing.bind('<<ListboxSelect>>',select);tree.bind('<<TreeviewSelect>>',field_detail);query.set('Laura V. Reed');search()
    resize_job={'id':None}
    def resized(event=None):
        if not state['fit'] or state['rec'] is None:return
        if resize_job['id'] is not None:root.after_cancel(resize_job['id'])
        def refit():
            resize_job['id']=None
            if canvas.winfo_width()>100:render()
        resize_job['id']=root.after(180,refit)
    canvas.bind('<Configure>',resized)
    root.after(250,resized)
    def close():
        if resize_job['id'] is not None:root.after_cancel(resize_job['id'])
        doc.close();root.destroy()
    root.protocol('WM_DELETE_WINDOW',close);root.mainloop()


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('pdf',type=Path);p.add_argument('workbook',type=Path);p.add_argument('run',type=Path);p.add_argument('--check',action='store_true');a=p.parse_args()
    try:
        records,links,rows,headers,sheet=load(a.pdf,a.workbook,a.run)
        if a.check:
            assert len(headers)==15
            for rec in records:
                link=links[rec['candidate_id']];manual=rows[int(link['excel_row'])] if link['excel_row'] else None
                assert len(comparison(rec,manual,headers))==17
            print(json.dumps({'candidates':len(records),'workbook_rows':len(rows),'workbook_columns':len(headers),'source_checksums_verified':True,'writes':0}));return
        launch(a.pdf,records,links,rows,headers,sheet)
    except (OSError,ValueError,KeyError) as e:p.exit(1,f'Inspector could not start: {e}\n')

if __name__=='__main__':main()
