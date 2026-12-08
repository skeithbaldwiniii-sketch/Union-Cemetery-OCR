r"""Tkinter review of the installed remaining_working_006 OCR cleanup.

From the cemetery project root:
  .\.venv\Scripts\python.exe .\reviews\appendix_review_001\cemetery_review_appendix.py

Uses bundled PNG scans. Pillow/PyMuPDF are optional for smoother zoom/full PDF pages.
Saves a separate, fingerprint-bound review journal; never applies changes to records or GIS.
"""
import argparse
import base64
import copy
import datetime
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time

SCHEMA = 'cemetery-appendix-tk-decisions-1.0'
ACTIONS = {'confirm', 'correct', 'printed_blank', 'defer'}
ACCEPTED = {'confirm', 'correct', 'printed_blank'}
LABELS = {'_record_context': 'Appendix relationship'}


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1048576), b''):
            h.update(block)
    return h.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))



def snapshot_projection(records):
    """Compare all contents except redundant merge-input journal file hashes.

    The earlier reviewer may update its cursor/timestamp on close. That changes
    its file hash, which the merge copies into three annotation structures.
    Keep every record value, source assertion, status, note and review decision.
    """
    records = copy.deepcopy(records)
    for record in records:
        for key in ('completed_ocr_finish_review', 'working_interpretation_review'):
            annotation = record.get(key)
            if isinstance(annotation, dict):
                annotation.pop('journal_sha256', None)
        for annotation in record.get('reviewed_date_values', {}).values():
            if isinstance(annotation, dict):
                annotation.pop('journal_sha256', None)
    return hashlib.sha256(json.dumps(records, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()

# Compatibility for the unchanged appendix_review_001 queue.
SNAPSHOT_PROJECTION_COMPATIBILITY = {'35cec70a652d3db542f833cf8d12eb22d295b98328559fc9ffdce68b4115b595': '57484b6b6ed092b9e9b33a97444aad62eb70ca8cdebf8123f80d9dcc20c40ad0'}

def stamp():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')


def atomic_save(path, data, expected_hash):
    """Write through a unique temporary file; detect concurrent edits and retry locks."""
    path = Path(path)
    actual = digest(path) if path.exists() else None
    if actual != expected_hash:
        raise OSError('The journal changed outside this window. Preserve both copies; do not overwrite it.')
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2, ensure_ascii=False).encode('utf-8')
    descriptor, name = tempfile.mkstemp(prefix='review_pending_', suffix='.json', dir=path.parent)
    pending = Path(name)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        for attempt in range(7):
            actual = digest(path) if path.exists() else None
            if actual != expected_hash:
                raise OSError('Another process changed the journal. Both copies are preserved.')
            try:
                os.replace(pending, path)
                return hashlib.sha256(payload).hexdigest()
            except PermissionError:
                if attempt == 6:
                    raise
                time.sleep(min(0.15 * 2 ** attempt, 0.8))
    except OSError as exc:
        raise OSError(str(exc) + '\nRecovery copy: ' + str(pending)
                      + '\nKeep this window open and use Save / retry.') from exc


class ReviewStore:
    def __init__(self, folder, project, journal_path=None):
        self.folder = Path(folder).resolve()
        self.project = Path(project).resolve()
        queue_path = self.folder / 'review_queue.json'
        self.queue = read_json(queue_path)
        if self.queue.get('schema') != 'cemetery-appendix-tk-review-1.0':
            raise ValueError('Unexpected review queue schema.')
        self.queue_hash = digest(queue_path)
        source = self.project / self.queue['source_snapshot']
        if not source.is_file():
            raise ValueError('Install the OCR cleanup first. Missing file: ' + str(source))
        queue_projection = self.queue['source_projection_sha256']
        expected_projection = SNAPSHOT_PROJECTION_COMPATIBILITY.get(queue_projection, queue_projection)
        if snapshot_projection(read_json(source)) != expected_projection:
            raise ValueError('remaining_working_006 record contents differ from this queue after excluding prior journal file hashes. No records were changed. Send runs/remaining_working_006/working_records.json for a refreshed comparison.')
        self.observed_source_sha256 = digest(source)
        self.comparisons = read_json(self.folder / 'split_screen_001/page_comparisons.json')
        if (self.comparisons.get('schema') != 'cemetery-appendix-split-screen-1.0'
                or self.comparisons.get('queue_sha256') != self.queue_hash):
            raise ValueError('Split-screen page inventory belongs to a different queue.')
        if set(self.comparisons['records']) != {r['candidate_id'] for r in self.queue['records']}:
            raise ValueError('Split-screen entry inventory differs from the review queue.')
        for entry in self.comparisons['records'].values():
            if not entry['pages'] or not 0 <= entry['default_page'] < len(entry['pages']):
                raise ValueError('Missing corresponding Book I lot pages.')
            for page in entry['pages']:
                for kind in ('crop', 'full'):
                    path = self.folder / page[kind]
                    if not path.is_file() or digest(path) != page[kind + '_sha256']:
                        raise ValueError('Missing or changed Book I page image: ' + str(path))
        self.records = self.queue['records']
        self.by_id = {r['candidate_id']: r for r in self.records}
        self.items = {}
        for record in self.records:
            image = self.folder / record['scan']
            if not image.is_file() or digest(image) != record['scan_sha256']:
                raise ValueError('Missing or changed scan image: ' + str(image))
            if record.get('full_page_scan'):
                full_image = self.folder / record['full_page_scan']
                if not full_image.is_file() or digest(full_image) != record['full_page_scan_sha256']:
                    raise ValueError('Missing or changed full-page image: ' + str(full_image))
            if record.get('reference_scan'):
                ref = self.folder / record['reference_scan']
                if not ref.is_file() or digest(ref) != record['reference_scan_sha256']:
                    raise ValueError('Missing or changed main-book excerpt: ' + str(ref))
            for item in record['items']:
                key = self.key(record['candidate_id'], item['field'])
                if key in self.items:
                    raise ValueError('Duplicate review field: ' + key)
                self.items[key] = item
        if len(self.by_id) != self.queue['record_count'] or len(self.items) != self.queue['field_count']:
            raise ValueError('Review inventory differs.')
        self.path = Path(journal_path).resolve() if journal_path else self.folder / 'appendix_review_decisions.json'
        self.journal = dict(schema=SCHEMA, queue_sha256=self.queue_hash,
                            source_snapshot=self.queue['source_snapshot'],
                            source_snapshot_sha256=self.queue['source_snapshot_sha256'],
                            observed_source_snapshot_sha256=self.observed_source_sha256,
                            created_at=stamp(), updated_at=stamp(), decisions={}, history=[], position={})
        self.saved_hash = None
        if self.path.exists():
            self.journal = read_json(self.path)
            if (self.journal.get('schema') != SCHEMA
                    or self.journal.get('queue_sha256') != self.queue_hash
                    or self.journal.get('source_snapshot_sha256') != self.queue['source_snapshot_sha256']):
                raise ValueError('Existing journal belongs to another queue or snapshot; it will not be overwritten.')
            for key, decision in self.journal['decisions'].items():
                self.validate_saved(key, decision)
            self.saved_hash = digest(self.path)
        self.pending = None
        self.session_backup = not self.path.exists()
        self.recovery_path = None

    @staticmethod
    def key(cid, field):
        return cid + ':' + field

    def validate_saved(self, key, decision):
        item = self.items.get(key)
        if not item:
            raise ValueError('Unknown field in journal: ' + key)
        cid = decision.get('candidate_id')
        if (cid not in self.by_id or self.key(cid, decision.get('field', '')) != key
                or decision.get('source_evidence_sha256') != self.by_id[cid]['source_evidence_sha256']
                or decision.get('snapshot_value') != item['current_value']
                or decision.get('action') not in ACTIONS):
            raise ValueError('Journal evidence does not match: ' + key)
        if item['kind'] == 'context' and decision['action'] not in {'confirm', 'defer'}:
            raise ValueError('Interpretation rows allow confirm or defer only.')
        if decision['action'] in {'confirm', 'defer'} and decision.get('value') != item['current_value']:
            raise ValueError('Confirmation/defer value differs from snapshot: ' + key)
        if decision['action'] == 'printed_blank' and decision.get('value') is not None:
            raise ValueError('Printed-blank decision must contain null.')

    def make_decision(self, cid, field, action, value=None, note='', entered_text=None):
        key = self.key(cid, field)
        item = self.items[key]
        if action not in ACTIONS:
            raise ValueError('Unknown action.')
        if item['kind'] == 'context' and action not in {'confirm', 'defer'}:
            raise ValueError('Confirm this interpretation, or defer it with a note describing the change needed.')
        if action in {'confirm', 'defer'}:
            value = item['current_value']
        elif action == 'printed_blank':
            value = None
        elif value is None or not str(value).strip():
            raise ValueError('Use Printed blank for a blank field; use Defer for uncertainty.')
        decision = dict(candidate_id=cid, field=field, action=action, value=value,
                        snapshot_value=item['current_value'], previous_value=item['previous_value'],
                        review_note=note.strip(), entered_text=entered_text,
                        source_evidence_sha256=self.by_id[cid]['source_evidence_sha256'],
                        source_pdf_sha256=self.by_id[cid]['source_pdf_sha256'],
                        book=self.by_id[cid]['book'], pdf_page=self.by_id[cid]['pdf_page'], reviewed_at=stamp())
        self.validate_saved(key, decision)
        return key, decision

    def commit(self, decisions=(), position=None):
        if self.pending is not None:
            raise OSError('A previous save is still pending. Use Save / retry first.')
        draft = copy.deepcopy(self.journal)
        for key, decision in decisions:
            self.validate_saved(key, decision)
            draft['history'].append(dict(key=key, previous_decision=draft['decisions'].get(key),
                                         new_decision=decision, changed_at=stamp()))
            draft['decisions'][key] = decision
        if position is not None:
            draft['position'] = position
        draft['updated_at'] = stamp()
        self.pending = draft
        self.retry()

    def retry(self):
        if self.pending is None:
            return
        try:
            if self.path.exists() and not self.session_backup:
                if digest(self.path) != self.saved_hash:
                    raise OSError('The journal changed outside this window. A conflicting copy will not be overwritten.')
                backups = self.path.parent / 'backups'
                backups.mkdir(exist_ok=True)
                backup = backups / ('review_decisions_before_session_' + str(time.time_ns()) + '.json')
                shutil.copyfile(self.path, backup)
                self.session_backup = True
            new_hash = atomic_save(self.path, self.pending, self.saved_hash)
        except OSError as exc:
            if self.recovery_path is None:
                recovery = self.path.parent / ('ocr_review_recovery_' + str(time.time_ns()) + '.json')
                try:
                    with recovery.open('x', encoding='utf-8') as stream:
                        json.dump(self.pending, stream, indent=2, ensure_ascii=False)
                        stream.flush()
                        os.fsync(stream.fileno())
                    self.recovery_path = recovery
                except OSError:
                    pass
            suffix = '\nSeparate recovery journal: ' + str(self.recovery_path) if self.recovery_path else ''
            raise OSError(str(exc) + suffix) from exc
        self.journal = self.pending
        self.pending = None
        self.saved_hash = new_hash
        self.recovery_path = None

    def counts(self):
        decisions = self.journal['decisions']
        accepted = sum(d['action'] in ACCEPTED for d in decisions.values())
        deferred = sum(d['action'] == 'defer' for d in decisions.values())
        return dict(total=len(self.items), accepted=accepted, deferred=deferred,
                    untouched=len(self.items) - len(decisions), saved=len(decisions))


def display(value):
    if value is None:
        return '(blank / unassigned)'
    if value == '':
        return '(empty text)'
    return str(value)


def correction_value(field, text):
    text = text.strip()
    if field in {'Birthday', 'Death Day', 'Burial'}:
        text = ''.join(text.split())
        if not __import__('re').fullmatch(r'\d{4}(?:-\d{2}(?:-\d{2})?)?', text):
            raise ValueError('Use YYYY-MM-DD, YYYY-MM, or YYYY. Defer unclear printed dates.')
    if not text:
        raise ValueError('Enter a value, or cancel and use Printed blank / Defer.')
    if field == 'Site':
        if not text.isdigit():
            raise ValueError('Use a single site number. For grouped/uncertain sites, use Defer with a note.')
        return str(int(text))
    if field == 'Lot':
        try:
            lot = Decimal(text)
        except InvalidOperation:
            raise ValueError('Use a single numeric lot, including .5 for a half lot. For multiple lots, use Defer.')
        if not lot.is_finite() or lot < 0 or lot * 2 != (lot * 2).to_integral_value():
            raise ValueError('Lot must be a nonnegative whole or half lot. Defer unresolved lot sets.')
        return format(lot.normalize(), 'f')
    if field == '# Age' and text.isdigit():
        return int(text)
    return text



class ScanPane:
    """One independent source viewer: page selection, crop/full, zoom and scroll."""
    def __init__(self, reviewer, parent, title):
        self.owner = reviewer
        tk, ttk = reviewer.tk, reviewer.ttk
        self.frame = ttk.Frame(parent)
        self.frame.columnconfigure(0, weight=1)
        self.frame.rowconfigure(3, weight=1)
        self.title = tk.StringVar(value=title)
        self.status = tk.StringVar()
        self.selection = tk.StringVar()
        self.sources, self.index, self.full = [], 0, False
        self.fit, self.zoom, self.loaded = True, 1.0, False
        self.photo, self.job = None, None
        heading = ttk.Label(self.frame, textvariable=self.title, font=('Segoe UI', 10, 'bold'), wraplength=500)
        heading.grid(row=0, column=0, columnspan=2, sticky='ew', padx=4, pady=3)
        heading.bind('<Configure>', lambda e: heading.configure(wraplength=max(100, e.width-8)))
        bar = ttk.Frame(self.frame)
        bar.grid(row=1, column=0, columnspan=2, sticky='ew', padx=2, pady=2)
        for label, command in [('−', lambda: self.change_zoom(.8)), ('+', lambda: self.change_zoom(1.25)),
                               ('Fit width', self.fit_width), ('100%', self.actual_size), ('Full / crop', self.toggle_full)]:
            ttk.Button(bar, text=label, command=command, width=9 if len(label)>2 else 3).pack(side='left', padx=1)
        nav = ttk.Frame(self.frame)
        nav.grid(row=2, column=0, columnspan=2, sticky='ew', padx=2, pady=2)
        nav.columnconfigure(1, weight=1)
        self.previous = ttk.Button(nav, text='◀', width=3, command=lambda: self.move_page(-1))
        self.previous.grid(row=0, column=0)
        self.combo = ttk.Combobox(nav, textvariable=self.selection, state='readonly', width=15)
        self.combo.grid(row=0, column=1, sticky='ew', padx=2)
        self.combo.bind('<<ComboboxSelected>>', self.select_page)
        self.next = ttk.Button(nav, text='▶', width=3, command=lambda: self.move_page(1))
        self.next.grid(row=0, column=2)
        self.canvas = tk.Canvas(self.frame, background='#dededb', highlightthickness=0, width=150, height=200)
        ys = ttk.Scrollbar(self.frame, orient='vertical', command=self.canvas.yview)
        xs = ttk.Scrollbar(self.frame, orient='horizontal', command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.canvas.grid(row=3, column=0, sticky='nsew')
        ys.grid(row=3, column=1, sticky='ns')
        xs.grid(row=4, column=0, sticky='ew')
        label = ttk.Label(self.frame, textvariable=self.status, wraplength=500)
        label.grid(row=5, column=0, columnspan=2, sticky='ew', padx=3, pady=2)
        label.bind('<Configure>', lambda e: label.configure(wraplength=max(100, e.width-8)))
        self.canvas.bind('<Configure>', self.resize)
        self.canvas.bind('<MouseWheel>', self.wheel)
        self.canvas.bind('<Shift-MouseWheel>', self.horizontal_wheel)
        self.canvas.bind('<Button-4>', lambda e: self.canvas.yview_scroll(-3, 'units'))
        self.canvas.bind('<Button-5>', lambda e: self.canvas.yview_scroll(3, 'units'))

    def set_sources(self, sources, default=0):
        self.sources = sources
        self.index = default
        self.full = False
        self.combo.configure(values=[p['label'] for p in sources])
        self.combo.current(self.index)
        self.render()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)

    def select_page(self, event=None):
        self.index = self.combo.current()
        self.render()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)

    def move_page(self, delta):
        self.index = max(0, min(len(self.sources)-1, self.index+delta))
        self.combo.current(self.index)
        self.select_page()

    def resize(self, event=None):
        if not self.fit:
            return
        if self.job:
            self.owner.root.after_cancel(self.job)
        self.job = self.owner.root.after(100, self.render)

    def wheel(self, event):
        self.canvas.yview_scroll(-int(event.delta/120) or (-1 if event.delta>0 else 1), 'units')
        return 'break'

    def horizontal_wheel(self, event):
        self.canvas.xview_scroll(-int(event.delta/120) or (-1 if event.delta>0 else 1), 'units')
        return 'break'

    def render(self):
        self.job = None
        if not self.sources:
            return
        self.canvas.delete('all')
        self.loaded = False
        source = self.sources[self.index]
        self.title.set(source['label'])
        self.previous.configure(state='normal' if self.index else 'disabled')
        self.next.configure(state='normal' if self.index+1 < len(self.sources) else 'disabled')
        kind = 'full' if self.full else 'crop'
        try:
            path = self.owner.store.folder / source[kind]
            if digest(path) != source[kind + '_sha256']:
                raise ValueError('Source image fingerprint differs: ' + str(path))
            try:
                from PIL import Image, ImageTk
                with Image.open(path) as im:
                    scale = min(4.0, max(.1, (max(100, self.canvas.winfo_width()-16)/im.width) if self.fit else self.zoom))
                    self.photo = ImageTk.PhotoImage(im.resize((max(1,round(im.width*scale)),max(1,round(im.height*scale))), Image.Resampling.LANCZOS))
            except ImportError:
                base = self.owner.tk.PhotoImage(file=str(path))
                scale = min(4.0, max(.1, (max(100,self.canvas.winfo_width()-16)/base.width()) if self.fit else self.zoom))
                fraction = Fraction(scale).limit_denominator(16)
                self.photo = base.zoom(fraction.numerator).subsample(fraction.denominator)
            self.canvas.create_image(8,8,image=self.photo,anchor='nw')
            self.canvas.configure(scrollregion=(0,0,self.photo.width()+16,self.photo.height()+16))
            self.loaded = True
            self.status.set(('Full page' if self.full else 'Lot / entry crop')+f' · {round(scale*100)}% · Page {self.index+1}/{len(self.sources)}')
        except Exception as exc:
            self.canvas.create_text(12,12,text=str(exc),anchor='nw',width=max(100,self.canvas.winfo_width()-24),fill='#8b251c')
            self.status.set('Image unavailable; review is blocked until both scans load.')
        self.owner.update_scan_state()

    def change_zoom(self, factor):
        # Start from the currently displayed fit scale, so the first + never jumps.
        if self.fit and self.photo:
            path = self.owner.store.folder / self.sources[self.index]['full' if self.full else 'crop']
            try:
                from PIL import Image
                with Image.open(path) as im:self.zoom = self.photo.width()/im.width
            except ImportError:
                base = self.owner.tk.PhotoImage(file=str(path))
                self.zoom = self.photo.width()/base.width()
        self.fit = False
        self.zoom = min(4.0,max(.1,self.zoom*factor))
        self.render()

    def fit_width(self):
        self.fit = True
        self.render()

    def actual_size(self):
        self.fit = False
        self.zoom = 1.0
        self.render()

    def toggle_full(self):
        self.full = not self.full
        self.render()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)


class Reviewer:
    def __init__(self, root, store):
        import tkinter as tk
        from tkinter import ttk, messagebox
        from tkinter.scrolledtext import ScrolledText
        self.tk, self.ttk, self.messagebox, self.ScrolledText = tk, ttk, messagebox, ScrolledText
        self.root, self.store = root, store
        self.index = 0
        self.field = None
        self.updating = False
        self.zoom = 1.0
        self.fit = False
        self.full = False
        self.reference = False
        self.photo = None
        self.pdf_cache = {}
        self.render_job = None
        self.image_loaded = False
        self.editor_open = False
        self.note = tk.StringVar()
        self.search = tk.StringVar()
        self.filter = tk.StringVar(value='Needs review')
        self.progress = tk.StringVar()
        self.heading = tk.StringVar()
        self.save_status = tk.StringVar(value='Every decision saves immediately. Records and GIS are not edited.')
        self.scan_status = tk.StringVar()
        self.auto = tk.BooleanVar(value=True)
        root.title('Union Cemetery - Appendix review (split screen 001)')
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f'{min(1800, sw-60)}x{min(1000, sh-90)}')
        root.minsize(950, 650)
        # Reserve header/footer rows first. Only the center content is allowed to
        # absorb extra space or shrink, including under Windows DPI scaling.
        root.columnconfigure(0, weight=1)
        root.rowconfigure(2, weight=1, minsize=0)
        ttk.Label(root, textvariable=self.progress, font=('Segoe UI', 11, 'bold')).grid(row=0, column=0, sticky='ew', padx=10, pady=(8, 2))
        help_label = ttk.Label(root, text='Left: later appendix. Right: corresponding Book I lot. Each scan has its own zoom, scroll and full-page view. A shared lot does not establish a person match.', wraplength=1350)
        help_label.grid(row=1, column=0, sticky='ew', padx=10)
        help_label.bind('<Configure>', lambda e: help_label.configure(wraplength=max(350, e.width-12)))
        main = ttk.PanedWindow(root, orient='horizontal')
        main.grid(row=2, column=0, sticky='nsew', padx=8, pady=6)
        left = ttk.Frame(main, width=260)
        left.columnconfigure(0, weight=1)
        left.rowconfigure(3, weight=1)
        ttk.Label(left, text='Find name, record ID, or lot').grid(row=0, column=0, sticky='w')
        search = ttk.Entry(left, textvariable=self.search)
        search.grid(row=1, column=0, sticky='ew', pady=3)
        search.bind('<Return>', lambda e: self.filter_records())
        filt = ttk.Combobox(left, textvariable=self.filter, state='readonly', values=[
            'Needs review', 'All records', 'Deferred', 'Recovered', 'Changed values', 'Date findings', 'Source context'])
        filt.grid(row=2, column=0, sticky='ew', pady=3)
        filt.bind('<<ComboboxSelected>>', lambda e: self.filter_records())
        self.list = ttk.Treeview(left, show='tree', selectmode='browse')
        self.list.grid(row=3, column=0, sticky='nsew')
        scroll = ttk.Scrollbar(left, orient='vertical', command=self.list.yview)
        scroll.grid(row=3, column=1, sticky='ns')
        self.list.configure(yscrollcommand=scroll.set)
        self.list.bind('<<TreeviewSelect>>', self.pick_record)
        self.list.tag_configure('complete', foreground='#267044')
        self.list.tag_configure('deferred', foreground='#985600')
        ttk.Button(left, text='Apply search / filter', command=self.filter_records).grid(row=4, column=0, sticky='ew', pady=4)
        main.add(left, weight=1)
        right = ttk.Frame(main)
        right.columnconfigure(0, weight=1)
        right.rowconfigure(2, weight=1)
        self.heading_label = ttk.Label(right, textvariable=self.heading, wraplength=1100, font=('Segoe UI', 11, 'bold'))
        self.heading_label.grid(row=0, column=0, sticky='ew')
        self.heading_label.bind('<Configure>', lambda e: self.heading_label.configure(wraplength=max(350, e.width-12)))
        toolbar = ttk.Frame(right)
        toolbar.grid(row=1, column=0, sticky='ew', pady=4)
        ttk.Button(toolbar, text='Source context / differences', command=self.show_context).pack(side='left', padx=2)
        ttk.Label(right, textvariable=self.scan_status).grid(row=3, column=0, sticky='w', pady=2)
        split = ttk.PanedWindow(right, orient='vertical')
        split.grid(row=2, column=0, sticky='nsew')
        scans = ttk.PanedWindow(split, orient='horizontal')
        self.left_scan = ScanPane(self, scans, 'Later appendix — Book II')
        self.right_scan = ScanPane(self, scans, 'Earlier lot — Book I')
        scans.add(self.left_scan.frame, weight=1)
        scans.add(self.right_scan.frame, weight=1)
        self.canvas = self.left_scan.canvas
        split.add(scans, weight=5)
        lower = ttk.Frame(split)
        lower.columnconfigure(0, weight=1)
        lower.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(lower, columns=('field', 'previous', 'current', 'decision'),
                                 show='headings', height=8, selectmode='browse')
        for name, title, width in [('field', 'Field', 140), ('previous', 'Working snapshot 006', 220),
                                   ('current', 'Proposal to review', 260), ('decision', 'Your saved decision', 210)]:
            self.tree.heading(name, text=title)
            self.tree.column(name, width=width, minwidth=80, stretch=name != 'field')
        self.tree.grid(row=0, column=0, sticky='nsew')
        ys2 = ttk.Scrollbar(lower, orient='vertical', command=self.tree.yview)
        ys2.grid(row=0, column=1, sticky='ns')
        xs2 = ttk.Scrollbar(lower, orient='horizontal', command=self.tree.xview)
        xs2.grid(row=1, column=0, sticky='ew')
        self.tree.configure(yscrollcommand=ys2.set, xscrollcommand=xs2.set)
        self.tree.tag_configure('confirmed', foreground='#267044')
        self.tree.tag_configure('changed', foreground='#145ca3')
        self.tree.tag_configure('deferred', foreground='#985600')
        self.tree.bind('<<TreeviewSelect>>', self.pick_field)
        lower.rowconfigure(0, weight=2, minsize=80)
        lower.rowconfigure(2, weight=1, minsize=55)
        self.detail = ScrolledText(lower, height=4, wrap='word', font=('Segoe UI', 10))
        self.detail.grid(row=2, column=0, columnspan=2, sticky='nsew', pady=3)
        split.add(lower, weight=2)
        main.add(right, weight=4)
        # Keep the entire action area in a non-expanding root grid row.
        footer = ttk.Frame(root)
        footer.grid(row=3, column=0, sticky='ew', padx=0, pady=0)
        self.footer = footer
        ttk.Label(footer, text='Review note (saved with your next decision)').pack(anchor='w', padx=10)
        ttk.Entry(footer, textvariable=self.note).pack(fill='x', padx=10, pady=3)
        actions = ttk.Frame(footer)
        actions.pack(fill='x', padx=8, pady=3)
        self.confirm_button = ttk.Button(actions, text='Accept selected proposal', command=lambda: self.decide('confirm'))
        self.confirm_button.pack(side='left', expand=True, fill='x', padx=2)
        self.correct_button = ttk.Button(actions, text='Enter correction', command=self.correct)
        self.correct_button.pack(side='left', expand=True, fill='x', padx=2)
        self.blank_button = ttk.Button(actions, text='Printed blank', command=lambda: self.decide('printed_blank'))
        self.blank_button.pack(side='left', expand=True, fill='x', padx=2)
        ttk.Button(actions, text='Defer / uncertain', command=lambda: self.decide('defer')).pack(side='left', expand=True, fill='x', padx=2)
        ttk.Button(actions, text='Accept remaining proposals in entry', command=self.confirm_remaining).pack(side='left', expand=True, fill='x', padx=2)
        nav = ttk.Frame(footer)
        nav.pack(fill='x', padx=8, pady=3)
        for label, func in [('Previous entry', lambda: self.move(-1)), ('Next entry', lambda: self.move(1)),
                            ('Next unreviewed', self.next_pending), ('Previous batch', lambda: self.batch(-1)),
                            ('Next batch', lambda: self.batch(1)), ('Save / retry', self.retry)]:
            ttk.Button(nav, text=label, command=func).pack(side='left', padx=2)
        ttk.Checkbutton(nav, text='Advance after saving', variable=self.auto).pack(side='right')
        status_label = ttk.Label(footer, textvariable=self.save_status, wraplength=1350)
        status_label.pack(fill='x', padx=10, pady=(2, 7))
        status_label.bind('<Configure>', lambda e: status_label.configure(wraplength=max(350, e.width-12)))
        root.bind('<Control-s>', lambda e: self.retry())
        root.bind('<Control-Return>', lambda e: self.decide('confirm'))
        root.bind('<Next>', lambda e: self.move(1))
        root.bind('<Prior>', lambda e: self.move(-1))
        root.protocol('WM_DELETE_WINDOW', self.close)
        pos = store.journal.get('position', {})
        cid = pos.get('candidate_id')
        if cid in store.by_id:
            self.index = next(n for n, r in enumerate(store.records) if r['candidate_id'] == cid)
        self.load_record(pos.get('field'))

    def record(self):
        return self.store.records[self.index]

    def item(self):
        return self.store.items[self.store.key(self.record()['candidate_id'], self.field)]

    def position(self):
        return dict(candidate_id=self.record()['candidate_id'], field=self.field)

    def guard(self, changing=False):
        if self.store.pending is not None:
            self.messagebox.showerror('Save pending', 'Use Save / retry before navigating or recording another decision.')
            return False
        if changing and self.note.get().strip():
            return self.messagebox.askyesno('Unrecorded review note', 'This note has not been attached to a decision. Discard the note and move on?')
        return True

    def update_progress(self):
        c = self.store.counts()
        self.progress.set(f"Accepted {c['accepted']} / {c['total']} fields | Deferred {c['deferred']} | Not reviewed {c['untouched']} | {len(self.store.records)} entries")

    def record_state(self, record):
        ds = [self.store.journal['decisions'].get(self.store.key(record['candidate_id'], i['field'])) for i in record['items']]
        if all(d and d['action'] in ACCEPTED for d in ds):
            return 'complete'
        if any(d and d['action'] == 'defer' for d in ds):
            return 'deferred'
        return 'pending'

    def refresh_sidebar(self, keep=True):
        cid = self.record()['candidate_id']
        self.updating = True
        self.list.delete(*self.list.get_children())
        query = self.search.get().strip().lower()
        for r in self.store.records:
            state = self.record_state(r)
            mode = self.filter.get()
            include = (mode == 'All records' or mode == 'Needs review' and state != 'complete'
                       or mode == 'Deferred' and state == 'deferred' or mode in r['categories'])
            haystack = f"{r['candidate_id']} {r['name']} {r['lot']} {r['section']}".lower()
            if (include and query in haystack) or (keep and r['candidate_id'] == cid):
                self.list.insert('', 'end', iid=r['candidate_id'], text=r['candidate_id'] + '  ' + r['name'], tags=(state,))
        if self.list.exists(cid):
            self.list.selection_set(cid)
            self.list.see(cid)
        self.updating = False

    def filter_records(self):
        if not self.guard(changing=True):
            return
        self.note.set('')
        self.refresh_sidebar(keep=False)
        children = self.list.get_children()
        if children and not self.list.exists(self.record()['candidate_id']):
            self.index = next(i for i, r in enumerate(self.store.records) if r['candidate_id'] == children[0])
            self.load_record()

    def pick_record(self, event=None):
        if self.updating:
            return
        selected = self.list.selection()
        if not selected or selected[0] == self.record()['candidate_id']:
            return
        if not self.guard(changing=True):
            self.refresh_sidebar()
            return
        self.index = next(i for i, r in enumerate(self.store.records) if r['candidate_id'] == selected[0])
        self.load_record()

    def load_record(self, field=None):
        r = self.record()
        self.note.set('')
        self.full = False
        self.reference = False
        self.image_loaded = False
        # Keep a deliberate zoom setting between records; no automatic repeated shrinking.
        batch = self.index // self.store.queue['batch_size'] + 1
        batches = (len(self.store.records) + 24) // 25
        self.heading.set(f"Batch {batch}/{batches} | Entry {self.index+1}/{len(self.store.records)} | {r['candidate_id']} | {r['name']}\nBook {r['book']}, PDF page {r['pdf_page']} | Book plat {r['section']} | Lot {display(r['lot'])} {r['division'] or ''}")
        self.updating = True
        self.tree.delete(*self.tree.get_children())
        for item in r['items']:
            key = self.store.key(r['candidate_id'], item['field'])
            decision = self.store.journal['decisions'].get(key)
            old = display(item['previous_value']) if item['previous_exists'] else '(new recovered entry)'
            saved = '' if not decision else decision['action'] + (' -> ' + display(decision['value']) if decision['action'] == 'correct' else '')
            tag = 'pending' if not decision else 'deferred' if decision['action'] == 'defer' else 'changed' if decision['action'] == 'correct' else 'confirmed'
            self.tree.insert('', 'end', iid=item['field'], values=(LABELS.get(item['field'], item['field']),
                old.replace('\n', ' | '), display(item['current_value']).replace('\n', ' | '), saved.replace('\n', ' | ')), tags=(tag,))
        if field not in {i['field'] for i in r['items']}:
            field = next((i['field'] for i in r['items'] if self.store.key(r['candidate_id'], i['field']) not in self.store.journal['decisions']), r['items'][0]['field'])
        self.field = field
        self.tree.selection_set(field)
        self.tree.see(field)
        self.updating = False
        self.refresh_sidebar()
        self.update_progress()
        self.show_details()
        self.render_scan()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)

    def pick_field(self, event=None):
        if self.updating:
            return
        selected = self.tree.selection()
        if selected and selected[0] != self.field:
            if not self.guard(changing=True):
                self.updating = True
                self.tree.selection_set(self.field)
                self.updating = False
                return
            self.note.set('')
            self.field = selected[0]
            self.show_details()

    def show_details(self):
        item = self.item()
        key = self.store.key(self.record()['candidate_id'], self.field)
        decision = self.store.journal['decisions'].get(key)
        old = display(item['previous_value']) if item['previous_exists'] else '(not present before recovery)'
        text = LABELS.get(self.field, self.field) + '\n\nWorking snapshot 006:\n' + old
        text += '\n\nProposed value / relationship:\n' + display(item['current_value'])
        text += '\n\nWhy this is in the queue:\n' + '\n'.join(item['reasons'])
        if decision:
            text += '\n\nSaved decision: ' + decision['action'] + '\nSaved value: ' + display(decision['value'])
            text += '\nReview note: ' + decision.get('review_note', '')
        if item['kind'] == 'context':
            text += '\n\nAccept the proposed relationship or defer with a note. All main-book assertions remain preserved until a checked reconciliation.'
        self.detail.configure(state='normal')
        self.detail.delete('1.0', 'end')
        self.detail.insert('1.0', text)
        self.detail.configure(state='disabled')
        state = 'disabled' if item['kind'] == 'context' else 'normal'
        self.correct_button.configure(state=state)
        self.blank_button.configure(state=state)

    def update_scan_state(self):
        self.image_loaded = (hasattr(self, 'left_scan') and hasattr(self, 'right_scan')
                             and self.left_scan.loaded and self.right_scan.loaded)
        self.scan_status.set('Compare the appendix on the left with the earlier lot on the right.' if self.image_loaded
                             else 'Both source scans must load before a decision can be saved.')

    def render_scan(self):
        r = self.record()
        left = dict(label=f"Later appendix · Book II · PDF {r['pdf_page']} · Lot {r['lot']} {r['division'] or ''}",
                    crop=r['scan'], crop_sha256=r['scan_sha256'],
                    full=r['full_page_scan'], full_sha256=r['full_page_scan_sha256'])
        self.left_scan.set_sources([left])
        comparison = self.store.comparisons['records'][r['candidate_id']]
        self.right_scan.set_sources(comparison['pages'], comparison['default_page'])
        self.update_scan_state()

    def show_context(self):
        r = self.record()
        window = self.tk.Toplevel(self.root)
        window.title(r['candidate_id'] + ' - source context')
        window.geometry('850x650')
        area = self.ScrolledText(window, wrap='word', font=('Segoe UI', 11))
        area.pack(fill='both', expand=True, padx=10, pady=10)
        text = r['context'] + '\n\nMain-book differences:\n' + '\n'.join(r['findings'])
        text += '\n\nAll current working values:\n' + '\n'.join(f'{f}: {display(v)}' for f, v in r['all_current_values'].items())
        text += '\n\nPreserved OCR source text (may itself contain OCR errors):\n' + r['working_source_text']
        area.insert('1.0', text)
        area.configure(state='disabled')
        self.ttk.Button(window, text='Close', command=window.destroy).pack(pady=(0, 8))

    def save_decisions(self, decisions):
        try:
            self.store.commit(decisions, self.position())
        except (OSError, ValueError) as exc:
            self.save_status.set('SAVE PENDING - keep this window open and use Save / retry.')
            self.messagebox.showerror('Decision not yet saved', str(exc))
            return False
        self.save_status.set('Saved to ' + str(self.store.path))
        self.note.set('')
        self.update_progress()
        return True

    def decide(self, action, value=None, entered_text=None):
        if not self.guard() or not self.field:
            return
        if not self.image_loaded:
            self.messagebox.showerror('Scan unavailable', 'Load the source image before recording a decision.')
            return
        cid, field = self.record()['candidate_id'], self.field
        existing = self.store.journal['decisions'].get(self.store.key(cid, field))
        if action == 'confirm' and existing and existing['action'] == 'correct' and existing['value'] != self.item()['current_value']:
            if not self.messagebox.askyesno('Replace earlier correction?', 'Accept selected restores this field to the displayed proposal. Replace your saved correction?'):
                return
        try:
            decision = self.store.make_decision(cid, field, action, value, self.note.get(), entered_text)
        except ValueError as exc:
            self.messagebox.showerror('Cannot record decision', str(exc))
            return
        if self.save_decisions([decision]):
            self.load_record(field)
            if self.auto.get():
                self.advance_after_save()

    def correct(self):
        if not self.guard() or self.item()['kind'] != 'value':
            return
        field = self.field
        window = self.tk.Toplevel(self.root)
        self.editor_open = True
        window.title('Correct ' + field)
        window.transient(self.root)
        window.columnconfigure(0, weight=1)
        window.rowconfigure(1, weight=1)
        hint = 'Enter exactly what is printed. Dates: YYYY-MM-DD, YYYY-MM, or YYYY. Do not repair source errors by plausibility.' if field in {'Birthday','Death Day','Burial'} else 'Enter the printed value. Use Defer for uncertainty or interpretation changes.'
        self.ttk.Label(window, text=hint, wraplength=620).grid(row=0, column=0, sticky='ew', padx=12, pady=8)
        editor = self.ScrolledText(window, wrap='word', font=('Segoe UI', 12), undo=True, height=6 if field == 'notes' else 3)
        editor.grid(row=1, column=0, sticky='nsew', padx=12, pady=5)
        decision = self.store.journal['decisions'].get(self.store.key(self.record()['candidate_id'], field))
        initial = decision['value'] if decision and decision['action']=='correct' else self.item()['current_value']
        editor.insert('1.0', '' if initial is None else str(initial))
        editor.tag_add('sel', '1.0', 'end-1c')
        buttons = self.ttk.Frame(window)
        buttons.grid(row=2, column=0, sticky='ew', padx=12, pady=10)
        self.ttk.Label(buttons, text='Ctrl+Enter saves; Esc cancels.').pack(side='left')
        def save(event=None):
            entered = editor.get('1.0', 'end-1c')
            try:
                value = correction_value(field, entered)
            except ValueError as exc:
                self.messagebox.showerror('Check correction', str(exc), parent=window)
                return 'break'
            window.destroy()
            self.decide('correct', value, entered)
            return 'break'
        self.ttk.Button(buttons, text='Cancel', command=window.destroy).pack(side='right', padx=5)
        self.ttk.Button(buttons, text='Save correction', command=save).pack(side='right', padx=5)
        window.bind('<Control-Return>', save)
        if field != 'notes':
            editor.bind('<Return>', save)
        window.bind('<Escape>', lambda e: window.destroy())
        window.geometry('700x300' if field == 'notes' else '700x245')
        window.minsize(480, 210)
        window.grab_set()
        editor.focus_set()
        try:
            self.root.wait_window(window)
        finally:
            self.editor_open = False

    def confirm_remaining(self):
        if not self.guard() or not self.image_loaded:
            return
        r = self.record()
        pending = [i for i in r['items'] if self.store.key(r['candidate_id'], i['field']) not in self.store.journal['decisions']]
        if not pending:
            self.messagebox.showinfo('Nothing untouched', 'This entry has no untouched fields. Existing corrections and deferrals are preserved.')
            return
        if not self.messagebox.askyesno('Confirm remaining fields', f"Accept the {len(pending)} untouched proposals in this entry after comparing the scans? Saved corrections and deferrals will be kept."):
            return
        decisions = [self.store.make_decision(r['candidate_id'], i['field'], 'confirm', note=self.note.get()) for i in pending]
        if self.save_decisions(decisions):
            self.load_record()
            if self.auto.get():
                self.advance_after_save()

    def advance_after_save(self):
        r = self.record()
        missing = [i['field'] for i in r['items'] if self.store.key(r['candidate_id'], i['field']) not in self.store.journal['decisions']]
        if missing:
            self.field = missing[0]
            self.tree.selection_set(self.field)
            self.tree.see(self.field)
            self.show_details()
            return
        self.next_pending(automatic=True)

    def next_pending(self, automatic=False):
        if not self.guard(changing=True):
            return
        order = list(range(self.index+1, len(self.store.records))) + list(range(0, self.index+1))
        for index in order:
            r = self.store.records[index]
            missing = [i['field'] for i in r['items'] if self.store.key(r['candidate_id'], i['field']) not in self.store.journal['decisions']]
            if missing:
                self.index = index
                self.load_record(missing[0])
                return
        if not automatic:
            for index in order:
                r = self.store.records[index]
                deferred = [i['field'] for i in r['items'] if self.store.journal['decisions'].get(self.store.key(r['candidate_id'], i['field']), {}).get('action') == 'defer']
                if deferred:
                    self.index = index
                    self.load_record(deferred[0])
                    return
        counts = self.store.counts()
        self.messagebox.showinfo('All fields assessed', f"No untouched fields remain. Deferred: {counts['deferred']}.\nYour journal is saved at:\n{self.store.path}\nSend that JSON back for the checked merge; the working records are unchanged.")

    def move(self, delta):
        if self.guard(changing=True):
            self.index = max(0, min(len(self.store.records)-1, self.index+delta))
            self.load_record()

    def batch(self, delta):
        if self.guard(changing=True):
            target = max(0, min((len(self.store.records)-1)//25, self.index//25+delta))
            self.index = target*25
            self.load_record()

    def retry(self):
        if self.store.pending is None and self.note.get().strip():
            self.messagebox.showinfo('Attach this note to a decision', 'Use Confirm, Enter correction, Printed blank, or Defer to save the note with the selected field. The note has been kept.')
            return
        try:
            if self.store.pending is not None:
                self.store.retry()
            else:
                self.store.commit(position=self.position())
        except (OSError, ValueError) as exc:
            self.messagebox.showerror('Save still pending', str(exc))
            return
        self.save_status.set('Saved to ' + str(self.store.path))
        self.note.set('')
        self.load_record(self.field)

    def close(self):
        if self.editor_open:
            self.messagebox.showinfo('Correction editor is open', 'Save or cancel the open correction before closing the reviewer.')
            return
        if not self.guard(changing=True):
            return
        try:
            self.store.commit(position=self.position())
        except (OSError, ValueError) as exc:
            self.messagebox.showerror('Close stopped - save not complete', str(exc))
            return
        for doc in self.pdf_cache.values():
            doc.close()
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    folder = Path(__file__).resolve().parent
    parser.add_argument('--project-root', type=Path, default=folder.parents[1])
    parser.add_argument('--journal', type=Path)
    parser.add_argument('--check', action='store_true', help='Validate the snapshot and bundled scans without opening a window.')
    args = parser.parse_args()
    try:
        store = ReviewStore(folder, args.project_root, args.journal)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, 'Review stopped: ' + str(exc) + '\n')
    if args.check:
        print(json.dumps(dict(records=len(store.records), fields=len(store.items), batches=(len(store.records)+24)//25,
                              snapshot_verified=True, scan_images_verified=True,
                              snapshot_check_version='appendix-journal-metadata-fix-001',
                              split_screen_entries=len(store.comparisons['records']), main_book_pages_verified=True, **store.counts()), indent=2))
        return
    try:
        import tkinter as tk
        root = tk.Tk()
    except Exception as exc:
        parser.exit(1, 'Could not open Tkinter: ' + str(exc) + '\nUse your desktop Python installation with Tcl/Tk enabled.\n')
    Reviewer(root, store)
    root.mainloop()


if __name__ == '__main__':
    main()
