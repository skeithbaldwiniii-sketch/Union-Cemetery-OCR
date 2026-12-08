"""Review candidate fields against the scanned books, 25 records per batch.
Usage: python cemetery_review_remaining_safe.py RECORDS_DIR --pdf-dir data
Requires pymupdf and Pillow, plus Python's Windows Tkinter installation.
Saves an evidence-bound decision journal; does not apply decisions or edit records.
"""
import argparse,datetime,hashlib,json,os,time,tempfile
from pathlib import Path
import tkinter as tk
from tkinter import ttk,messagebox
from tkinter.scrolledtext import ScrolledText
import fitz
from PIL import Image,ImageTk

BOOKS={'I':'3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de',
       'II':'37ab08c0fe6e213b9a241f5ca351966ddf4266787e77b4f049c75e5811a04640'}
FIELDS=['Lot','Site','Full name','Lot division','Birthday','Death Day','Burial',
        'Cause of Death','Place of Death','# Age','Unit of time','notes']


def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1048576),b''):h.update(chunk)
    return h.hexdigest()


def target_fields(r):
    flags=r['review_flags'];fields=[]
    if any(f.startswith('lot:') for f in flags):fields+=['Lot']
    if any(f.startswith('site:') for f in flags):fields+=['Site']
    if any(f.startswith('name:') for f in flags):fields+=['Full name']
    if any(f.startswith('boundary:') for f in flags):fields+=['Site','Full name']
    if fields:return list(dict.fromkeys(fields))
    if r['section']=='APPENDIX':return ['Lot','Site','Full name','Birthday','Death Day','Burial']
    for f in ('Birthday','Death Day','Burial'):
        if any(flag.startswith(f+':') for flag in flags):fields.append(f)
    if any(flag.startswith('dates:') for flag in flags):fields+=['Birthday','Death Day','Burial']
    if any(flag.startswith('age:') for flag in flags):fields+=['# Age','Unit of time']
    if any(flag.startswith('place:') for flag in flags):fields+=['Place of Death']
    return list(dict.fromkeys(fields or FIELDS))


def atomic_save_journal(path,journal,expected_hash):
    """Retry transient Windows sharing failures; retain a complete failed save.

    expected_hash guards against another application changing the live journal.
    The .json.tmp written by the original reviewer is never removed here.
    """
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    payload=json.dumps(journal,indent=2,ensure_ascii=False).encode('utf-8')
    actual=digest(path) if path.exists() else None
    if actual!=expected_hash:
        raise OSError('The decisions file changed outside this window. Do not overwrite it; preserve both copies for reconciliation.')
    descriptor,temporary=tempfile.mkstemp(prefix=path.stem+'_pending_',suffix='.json',dir=str(path.parent))
    pending=Path(temporary)
    try:
        with os.fdopen(descriptor,'wb') as stream:
            stream.write(payload);stream.flush();os.fsync(stream.fileno())
        # First save in this session preserves the pre-session file separately.
        for attempt in range(7):
            try:
                actual=digest(path) if path.exists() else None
                if actual!=expected_hash:
                    raise OSError('The decisions file changed outside this window; both copies are preserved.')
                os.replace(pending,path)
                return hashlib.sha256(payload).hexdigest()
            except PermissionError:
                if attempt==6:raise
                time.sleep(min(.15*(2**attempt),.8))
    except OSError as error:
        raise OSError(str(error)+'\n\nThe primary save did not finish. Keep this window open.\nA recovery snapshot may be available at:\n'+str(pending)) from error


def correction_prompt(field):
    if field in ('Birthday','Death Day','Burial'):
        return field+' as printed (YYYY-MM-DD, YYYY-MM, or YYYY):'
    if field=='Site':return 'Site number as printed (0 is valid):'
    if field=='Lot':return 'Lot number as printed (use .5 for a half-lot):'
    return field+' as printed:'


def ask_correction(parent,field,initial):
    """Compact modal editor whose actual text area expands with the window."""
    window=tk.Toplevel(parent)
    window.withdraw();window.title('Correct '+field);window.transient(parent)
    window.resizable(True,True)
    window.columnconfigure(0,weight=1)
    window.rowconfigure(1,weight=1)
    prompt=ttk.Label(window,text=correction_prompt(field),wraplength=600)
    prompt.grid(row=0,column=0,sticky='ew',padx=12,pady=(10,6))
    editor=ScrolledText(window,wrap='word',font=('Segoe UI',12),undo=True,
                        width=55,height=5 if field=='notes' else 2)
    editor.grid(row=1,column=0,sticky='nsew',padx=12,pady=4)
    editor.insert('1.0','' if initial is None else str(initial))
    editor.tag_add('sel','1.0','end-1c')
    buttons=ttk.Frame(window);buttons.grid(row=2,column=0,sticky='ew',padx=12,pady=10)
    buttons.columnconfigure(0,weight=1)
    ttk.Label(buttons,text='Ctrl+Enter saves; Esc cancels.').grid(row=0,column=0,sticky='w')
    result=[None]
    def cancel(event=None):
        window.destroy();return 'break'
    def accept(event=None):
        result[0]=editor.get('1.0','end-1c')
        window.destroy();return 'break'
    ttk.Button(buttons,text='Cancel',command=cancel).grid(row=0,column=1,padx=5)
    ttk.Button(buttons,text='Save correction',command=accept).grid(row=0,column=2)
    window.bind('<Escape>',cancel);window.bind('<Control-Return>',accept)
    if field!='notes':editor.bind('<Return>',accept)
    window.protocol('WM_DELETE_WINDOW',cancel)
    # This binding changes label wrapping only; the editor expands via grid weights.
    window.bind('<Configure>',lambda event:prompt.configure(wraplength=max(200,event.width-30)) if event.widget is window else None)
    window.update_idletasks()
    sw,sh=window.winfo_screenwidth(),window.winfo_screenheight()
    width=min(660,max(320,sw-60));height=min(280 if field=='notes' else 210,max(160,sh-120))
    window.minsize(min(width,420),min(height,170))
    x=max(0,min(parent.winfo_rootx()+(parent.winfo_width()-width)//2,sw-width))
    y=max(0,min(parent.winfo_rooty()+(parent.winfo_height()-height)//2,sh-height-50))
    window.geometry(f'{width}x{height}+{x}+{y}')
    window.deiconify();window.wait_visibility();window.grab_set();editor.focus_set()
    parent.wait_window(window)
    if parent.winfo_exists():parent.focus_set()
    return result[0]


class Reviewer:
    def __init__(self,root,args):
        self.root=root;self.args=args;self.folder=args.records
        data_path=self.folder/'candidate_records.json'
        self.records={r['candidate_id']:r for r in json.loads(data_path.read_text(encoding='utf-8'))}
        self.batches=json.loads((self.folder/'review_batches.json').read_text(encoding='utf-8'))
        self.data_hash=digest(data_path);self.docs={};self.pdf_paths={}
        needed={r['book'] for r in self.records.values()}
        for p in sorted(args.pdf_dir.glob('*.pdf')):
            h=digest(p)
            for book in needed:
                if h==BOOKS[book]:self.pdf_paths.setdefault(book,p)
        if set(self.pdf_paths)!=needed:raise ValueError('Both original scanned PDFs must be in '+str(args.pdf_dir))
        for book,p in self.pdf_paths.items():self.docs[book]=fitz.open(p)
        self.path=args.decisions or self.folder.parent/'field_review_decisions.json'
        self.journal=dict(schema='remaining-field-review-1.0',candidate_records_sha256=self.data_hash,decisions={})
        if self.path.exists():
            self.journal=json.loads(self.path.read_text(encoding='utf-8'))
            if self.journal.get('candidate_records_sha256')!=self.data_hash:raise ValueError('Decision file belongs to different candidate data')
        self.saved_hash=digest(self.path) if self.path.exists() else None
        self.dirty=False;self.start_backup_done=False
        self.batch=max(0,min(args.batch-1,len(self.batches)-1));self.index=0;self.segment=0;self.full=False;self.zoom=1.0
        root.title('Union Cemetery - remaining plats: field review (save protection)');root.geometry('1100x850');root.minsize(760,620)
        self.title=tk.StringVar();ttk.Label(root,textvariable=self.title,wraplength=1050).pack(fill='x',padx=8,pady=4)
        toolbar=ttk.Frame(root);toolbar.pack(fill='x',padx=8)
        for label,fn in [('Previous source',lambda:self.source(-1)),('Next source',lambda:self.source(1)),('Full page / record',self.toggle_full),('Zoom +',lambda:self.set_zoom(1.25)),('Zoom -',lambda:self.set_zoom(.8)),('Lot heading',self.show_heading)]:ttk.Button(toolbar,text=label,command=fn).pack(side='left',padx=2)
        splitter=ttk.PanedWindow(root,orient='vertical');splitter.pack(fill='both',expand=True,padx=8,pady=4)
        imageframe=ttk.Frame(splitter);imageframe.rowconfigure(0,weight=1);imageframe.columnconfigure(0,weight=1)
        self.canvas=tk.Canvas(imageframe,background='#dddddd',highlightthickness=0)
        sy=ttk.Scrollbar(imageframe,orient='vertical',command=self.canvas.yview);sx=ttk.Scrollbar(imageframe,orient='horizontal',command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=sy.set,xscrollcommand=sx.set);self.canvas.grid(row=0,column=0,sticky='nsew');sy.grid(row=0,column=1,sticky='ns');sx.grid(row=1,column=0,sticky='ew')
        splitter.add(imageframe,weight=3)
        lower=ttk.Frame(splitter);lower.rowconfigure(0,weight=1);lower.columnconfigure(0,weight=1)
        self.tree=ttk.Treeview(lower,columns=('field','value','review'),show='headings',height=7,selectmode='browse')
        for field,width in [('field',165),('value',530),('review',200)]:self.tree.heading(field,text=field.title());self.tree.column(field,width=width,minwidth=80)
        self.tree.grid(row=0,column=0,sticky='nsew');scroll=ttk.Scrollbar(lower,orient='vertical',command=self.tree.yview);scroll.grid(row=0,column=1,sticky='ns');self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind('<<TreeviewSelect>>',self.details)
        self.detail=tk.Text(lower,height=5,wrap='word');self.detail.grid(row=1,column=0,columnspan=2,sticky='nsew')
        ds=ttk.Scrollbar(lower,orient='vertical',command=self.detail.yview);ds.grid(row=1,column=2,sticky='ns');self.detail.configure(yscrollcommand=ds.set)
        splitter.add(lower,weight=2)
        savebar=ttk.Frame(root);savebar.pack(fill='x',padx=8,pady=2)
        self.save_status=tk.StringVar(value='Loaded saved decisions; no pending changes.')
        ttk.Label(savebar,textvariable=self.save_status,wraplength=850).pack(side='left',fill='x',expand=True)
        ttk.Button(savebar,text='Save now / retry',command=self.save_now).pack(side='right')
        self.reason=tk.StringVar();ttk.Label(root,text='Review note (optional; use Defer when unclear)').pack(anchor='w',padx=8)
        ttk.Entry(root,textvariable=self.reason).pack(fill='x',padx=8,pady=3)
        buttons=ttk.Frame(root);buttons.pack(fill='x',padx=8,pady=3)
        for label,fn in [('Confirm selected field',lambda:self.decide('confirm')),('Enter correction',self.correct),('Printed field is blank',lambda:self.decide('printed_blank',None)),('Defer selected field',lambda:self.decide('defer'))]:ttk.Button(buttons,text=label,command=fn).pack(side='left',expand=True,fill='x',padx=2)
        nav=ttk.Frame(root);nav.pack(fill='x',padx=8,pady=3)
        for label,fn in [('Previous record',lambda:self.move(-1)),('Next record',lambda:self.move(1)),('Next pending',self.next_pending),('Previous batch',lambda:self.change_batch(-1)),('Next batch',lambda:self.change_batch(1))]:ttk.Button(nav,text=label,command=fn).pack(side='left',expand=True,fill='x',padx=2)
        ttk.Label(root,text='Only the selected field is recorded. Decisions save immediately; source files, records, and GIS remain unchanged.',wraplength=1050).pack(fill='x',padx=8,pady=3)
        self.canvas.bind('<Configure>',self.resize);self.render_job=None
        root.protocol('WM_DELETE_WINDOW',self.close);self.load_record()

    def current(self):return self.records[self.batches[self.batch]['items'][self.index]['candidate_id']]
    def value(self,r,field):
        if field=='Lot':return r['lot']
        if field=='Site':return r['site']
        if field=='Full name':return r['name_raw']
        if field=='Lot division':return r['lot_division']
        return r['fields'].get(field,{}).get('value')
    def key(self,r,field):return r['candidate_id']+':'+field
    def load_record(self):
        r=self.current();self.segment=0;self.full=False;self.zoom=1.0;self.heading_page=None;self.viewed_pages=set();self.reason.set('')
        self.title.set(f"Batch {self.batch+1}/{len(self.batches)} | Record {self.index+1}/{len(self.batches[self.batch]['items'])} | {r['candidate_id']} | Lot {r['lot']} {r['lot_division']} | {r['name_raw'] or r['entry_type']} | PDF page {r['pdf_page']}")
        for item in self.tree.get_children():self.tree.delete(item)
        targets=target_fields(r)
        for f in FIELDS:
            d=self.journal['decisions'].get(self.key(r,f));state=d['decision'] if d else 'TARGET' if f in targets else 'unreviewed'
            value=d['value'] if d and d['decision']!='defer' else self.value(r,f)
            self.tree.insert('', 'end',iid=f,values=(f,'(no candidate)' if value is None else value,state))
        selected=next((f for f in targets if self.key(r,f) not in self.journal['decisions'] or self.journal['decisions'][self.key(r,f)]['decision']=='defer'),targets[0])
        self.tree.selection_set(selected);self.tree.see(selected);self.render()
    def resize(self,event):
        if self.render_job:self.root.after_cancel(self.render_job)
        self.render_job=self.root.after(120,self.render)
    def render(self):
        self.render_job=None;r=self.current();segment=r['source_segments'][self.segment]
        page_num=self.heading_page if getattr(self,'heading_page',None) else segment['pdf_page']
        page=self.docs[r['book']][page_num-1];self.viewed_pages.add(page_num)
        clip=page.rect if self.full or getattr(self,'heading_page',None) else fitz.Rect(0,max(0,segment['bbox'][1]-12),page.rect.width,min(page.rect.height,segment['bbox'][3]+12))
        scale=max(.6,min(3.0,(max(600,self.canvas.winfo_width())-20)/clip.width))*self.zoom
        pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),clip=clip,alpha=False)
        self.image=ImageTk.PhotoImage(Image.frombytes('RGB',(pix.width,pix.height),pix.samples))
        self.canvas.delete('all');self.canvas.create_image(0,0,anchor='nw',image=self.image);self.canvas.configure(scrollregion=(0,0,pix.width,pix.height));self.canvas.xview_moveto(0);self.canvas.yview_moveto(0)
    def details(self,event=None):
        selected=self.tree.selection()
        if not selected:return
        f=selected[0];r=self.current();d=self.journal['decisions'].get(self.key(r,f))
        content=f"FIELD: {f}\nCANDIDATE: {self.value(r,f)}\nSaved decision: {json.dumps(d,ensure_ascii=False) if d else '(none)'}\n"
        content+='Flags: '+'; '.join(r['review_flags'])+'\n'
        content+='Field evidence: '+json.dumps(r['fields'].get(f,{}),ensure_ascii=False)+'\n\nSOURCE OCR (may contain errors):\n'+r['raw_text']
        self.detail.configure(state='normal');self.detail.delete('1.0','end');self.detail.insert('1.0',content);self.detail.configure(state='disabled')
    def source(self,delta):
        r=self.current();self.segment=max(0,min(self.segment+delta,len(r['source_segments'])-1));self.heading_page=None;self.render()
    def toggle_full(self):self.full=not self.full;self.heading_page=None;self.render()
    def set_zoom(self,mult):self.zoom=max(.5,min(4,self.zoom*mult));self.render()
    def show_heading(self):
        self.heading_page=self.current().get('heading_pdf_page') or self.current()['pdf_page'];self.render()
    def persist(self):
        if not self.dirty:return
        if self.path.exists() and not self.start_backup_done:
            backup=self.path.parent/'decision_backups'
            backup.mkdir(parents=True,exist_ok=True)
            descriptor,name=tempfile.mkstemp(prefix='before_session_',suffix='.json',dir=str(backup))
            with os.fdopen(descriptor,'wb') as stream:
                stream.write(self.path.read_bytes());stream.flush();os.fsync(stream.fileno())
            self.start_backup_done=True
        self.saved_hash=atomic_save_journal(self.path,self.journal,self.saved_hash)
        self.dirty=False
        self.save_status.set(f'SAVED: {len(self.journal["decisions"])} field decisions | '+datetime.datetime.now().strftime('%H:%M:%S'))
    def save_now(self):
        try:self.persist()
        except OSError as error:
            self.save_status.set('UNSAVED CHANGES - keep this window open and use Save now / retry.')
            messagebox.showerror('Save still pending',str(error))
            return False
        return True
    def decide(self,action,value='CURRENT'):
        selected=self.tree.selection()
        if not selected:return
        field=selected[0];r=self.current();candidate=self.value(r,field)
        existing=self.journal['decisions'].get(self.key(r,field))
        displayed=existing['value'] if existing and existing['decision']!='defer' else candidate
        if action=='confirm' and displayed is None:
            messagebox.showinfo('No extracted value','Use Enter correction, Printed field is blank, or Defer.');return
        if value=='CURRENT':value=displayed
        if field in ('Lot','Site') and value is not None:
            import re
            pattern=r'\d+(?:\.5)?' if field=='Lot' else r'\d+'
            if not re.fullmatch(pattern,str(value)):
                messagebox.showerror('Invalid identifier','Use a number; preserve half-lots as .5.');return
        self.journal['decisions'][self.key(r,field)]=dict(candidate_id=r['candidate_id'],field=field,
            original_candidate=candidate,value=value,decision=action,note=self.reason.get().strip(),
            source_evidence_sha256=r['source_evidence_sha256'],source_pdf_sha256=r['source_pdf_sha256'],
            viewed_pdf_pages=sorted(self.viewed_pages),
            timestamp=datetime.datetime.now(datetime.timezone.utc).isoformat(),whole_record_validated=False)
        self.dirty=True;self.save_status.set('Saving...')
        if not self.save_now():return
        self.tree.item(field,values=(field,'(blank)' if value is None else value,action));self.reason.set('');self.details()
        pending=[f for f in target_fields(r) if self.key(r,f) not in self.journal['decisions']]
        if pending:self.tree.selection_set(pending[0]);self.tree.see(pending[0])
        elif self.index+1<len(self.batches[self.batch]['items']):self.move(1)
        else:messagebox.showinfo('Batch reached its end','This batch has been visited. Deferred fields may remain. Use Next batch to continue.\nDecisions: '+str(self.path))
    def correct(self):
        selected=self.tree.selection()
        if not selected:return
        f=selected[0];r=self.current()
        existing=self.journal['decisions'].get(self.key(r,f))
        initial=existing['value'] if existing and existing['decision']!='defer' else self.value(r,f)
        v=ask_correction(self.root,f,initial)
        if v is not None:
            if not v.strip():messagebox.showinfo('Empty correction','Use Printed field is blank to explicitly record a blank.');return
            self.decide('correct',v.strip())
    def move(self,delta):self.index=max(0,min(self.index+delta,len(self.batches[self.batch]['items'])-1));self.load_record()
    def change_batch(self,delta):self.batch=max(0,min(self.batch+delta,len(self.batches)-1));self.index=0;self.load_record()
    def next_pending(self):
        items=self.batches[self.batch]['items']
        for step in range(1,len(items)+1):
            i=(self.index+step)%len(items);r=self.records[items[i]['candidate_id']]
            if any(self.key(r,f) not in self.journal['decisions'] or self.journal['decisions'][self.key(r,f)]['decision']=='defer' for f in target_fields(r)):
                self.index=i;self.load_record();return
        messagebox.showinfo('Batch complete','All targeted fields have decisions. Use Next batch to continue.')
    def close(self):
        if self.dirty and not self.save_now():
            messagebox.showwarning('Window kept open','Unsaved decisions remain in memory. The window will stay open so you can retry saving or preserve the recovery snapshot.')
            return
        for doc in self.docs.values():doc.close()
        self.root.destroy()


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('records',type=Path)
    parser.add_argument('--pdf-dir',type=Path,default=Path('data'));parser.add_argument('--batch',type=int,default=1);parser.add_argument('--decisions',type=Path)
    args=parser.parse_args();root=tk.Tk()
    try:Reviewer(root,args)
    except (OSError,ValueError,KeyError) as error:
        root.destroy();parser.exit(1,'Review could not start: '+str(error)+'\n')
    root.mainloop()

if __name__=='__main__':main()
