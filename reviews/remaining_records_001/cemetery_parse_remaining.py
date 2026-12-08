"""Parse the verified remaining OCR ZIP into separate, unverified candidates.
Usage: python cemetery_parse_remaining.py remaining_ocr_review.zip NEW_OUTPUT_DIR
Only Python's standard library is needed. No workbook or GIS data is changed.
"""
import argparse, collections, csv, datetime, hashlib, io, json, re, zipfile
from pathlib import Path
VERSION = 'remaining-records-1.0'
BOOKS = {'I':'3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de',
         'II':'37ab08c0fe6e213b9a241f5ca351966ddf4266787e77b4f049c75e5811a04640'}
SECTIONS = {'B':('I',193,288),'C':('II',7,119),'D':('II',120,170),
            'E':('II',171,225),'NEW':('II',226,232),'APPENDIX':('II',233,235)}
FIELDS = ['Plat','Lot','Site','Last Name','First Name/Initial','Middle Name/Initial',
          'Birthday','Death Day','Cause of Death','Place of Death','Burial','# Age',
          'Unit of time','double check','notes']
LABELS = re.compile(r'(?<![A-Za-z])(Birth|Buth|Death|Burial|Cause|Died|Place|Age|TS|IB|CR)(?:\s*[:;]|(?<=Age)(?=\s+[0-9Il|]))',re.I)
SITE_START = re.compile(r'^Site(?=\s|[0-9OIlQ!?$&\]’S§])',re.I)
LOT_START = re.compile(r'^[;:.,]?\s*(?:Lot|Let)(?=\s|[:!.;])\s*[:!.;]?\s*',re.I)
DATE_FIELDS = {'birth':'Birthday','buth':'Birthday','death':'Death Day','burial':'Burial'}

def save(path,obj):
    path.write_text(json.dumps(obj,indent=2,ensure_ascii=False),encoding='utf-8')

def write_csv(path,rows,fields):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore')
        writer.writeheader();writer.writerows(rows)

def name_norm(value):
    return re.sub('[^a-z0-9]','',str(value).lower())

def parse_date(value,label):
    m=re.match(r'([0-9IlOo]+(?:/[0-9IlOo]+){0,2})(?![A-Za-z0-9/])',value.strip())
    raw=m[1] if m else None
    if raw is None:return dict(raw=value,value=None,precision=None,status='no_numeric_date',label=label)
    repaired=raw.translate(str.maketrans({'I':'1','l':'1','O':'0','o':'0'}))
    if not re.fullmatch(r'\d{4}(?:/\d{2}){0,2}',repaired):
        return dict(raw=raw,value=None,precision=None,status='unparsed_date',label=label)
    parts=list(map(int,repaired.split('/')));precision=['year','month','day'][len(parts)-1]
    try:datetime.date(parts[0],parts[1] if len(parts)>1 else 1,parts[2] if len(parts)>2 else 1)
    except ValueError:return dict(raw=raw,value=None,precision=precision,status='invalid_calendar_date',label=label)
    normalized='-'.join([f'{parts[0]:04}']+[f'{p:02}' for p in parts[1:]])
    return dict(raw=raw,value=normalized,precision=precision,label=label,
                status='repaired_candidate' if repaired!=raw or label.lower()=='buth' else 'literal_candidate')

def finish_record(record,lot_keys):
    first=record['lines'][0]['text'];tail=SITE_START.sub('',first,count=1).lstrip()
    match=re.match(r'([0-9OIlQ!?$&|\]’S§]+)(?:\.)?(?=\s|$)\s*',tail)
    raw_site=match[1] if match else None;site=None;site_status='missing_site_token'
    if raw_site and raw_site.isdigit():site=str(int(raw_site));site_status='literal_candidate'
    elif raw_site=='|':site='1';site_status='repaired_candidate'
    elif raw_site and re.fullmatch(r'[0-9OIl]+',raw_site):
        site=str(int(raw_site.translate(str.maketrans({'O':'0','I':'1','l':'1'}))));site_status='repaired_candidate'
    elif raw_site:site_status='unparsed_site_token'
    name_part=tail[match.end():] if match else tail
    name_end=LABELS.search(name_part)
    end=name_end.start() if name_end else len(name_part)
    no_stone=re.search(r'\bNo stone\b',name_part,re.I)
    if no_stone:end=min(end,no_stone.start())
    name=name_part[:end].strip(' .|')
    flags=[]
    if site_status!='literal_candidate':flags.append('site:'+site_status)
    if not record['lot']:flags.append('lot:page_top_context_not_loaded')
    elif lot_keys is not None and record['lot'] not in lot_keys:flags.append('lot:not_present_in_working_snapshot')
    if any(w['confidence']<60 for line in record['lines'] for w in line['words']):flags.append('low_confidence_tokens_present')
    if re.search(r'[§!\[\]{}0-9]',name):flags.append('name:suspicious_characters')
    assertions=[];notes=[]
    for number,line in enumerate(record['lines'],1):
        labels=list(LABELS.finditer(line['text']));note_context=False
        for i,label in enumerate(labels):
            key=label[1].lower();stop=labels[i+1].start() if i+1<len(labels) else len(line['text'])
            value=line['text'][label.end():stop].strip()
            value=re.split(r'\bNo stone\b|\bStone down\b',value,flags=re.I)[0].strip()
            if key in ['ts','ib','cr']:
                note_context=True;notes.append(line['text'][label.start():])
            assertions.append(dict(label=label[1],raw_value=value,line=number,pdf_page=line.get('pdf_page',record['pdf_page']),bbox=line['bbox'],scope='note' if note_context else 'primary'))
    fields={}
    for field in ['Birthday','Death Day','Burial']:
        items=[]
        for a in assertions:
            if DATE_FIELDS.get(a['label'].lower())==field:
                item=parse_date(a['raw_value'],a['label']);item.update(line=a['line'],pdf_page=a['pdf_page'],scope=a['scope']);items.append(item)
        primary_dates=[a for a in items if a['scope']=='primary']
        values={a['value'] for a in primary_dates if a['value']};bad=any(a['value'] is None for a in primary_dates)
        if any(a['scope']=='note' for a in items):flags.append(field+':note_date_assertions_present')
        value=next(iter(values)) if len(values)==1 and not bad else None
        fields[field]=dict(value=value,status='missing_primary_label' if not primary_dates else 'conflicting_or_unparsed' if value is None else 'repaired_candidate' if any(a['status']=='repaired_candidate' for a in items) else 'literal_candidate',assertions=items)
        if items and (value is None or fields[field]['status']=='repaired_candidate'):flags.append(field+':'+fields[field]['status'])
    birth,death,burial=[fields[f]['value'] for f in ['Birthday','Death Day','Burial']]
    if birth and death and len(birth)==len(death)==10 and birth>death:flags.append('dates:birth_after_death')
    if death and burial and len(death)==len(burial)==10:
        interval=(datetime.date.fromisoformat(burial)-datetime.date.fromisoformat(death)).days
        if interval<0:flags.append('dates:burial_before_death')
        elif interval>365:flags.append('dates:burial_more_than_one_year_after_death')
    for field,label in [('Cause of Death',('cause',)),('Place of Death',('died','place'))]:
        items=[a for a in assertions if a['label'].lower() in label and a['scope']=='primary'];values={a['raw_value'] for a in items}
        fields[field]=dict(value=next(iter(values)) if len(values)==1 else None,status='candidate_text' if len(values)==1 else 'missing_or_multiple',assertions=items)
    age_assertions=[]
    for a in assertions:
        if a['label'].lower()!='age':continue
        fixed=re.sub(r'^([Il|])(?=\s)', '1',a['raw_value'])
        m=re.match(r'(\d+)\s*(years?|months?|days?|hours?|minutes?)\b',fixed,re.I)
        age_assertions.append(dict(raw=a['raw_value'],age=int(m[1]) if m else None,unit=m[2].lower().rstrip('s')+'s' if m else None,scope=a['scope'],line=a['line'],pdf_page=a['pdf_page'],numeric_character_repair=fixed!=a['raw_value'],remainder=fixed[m.end():].strip() if m else fixed))
    primary={(a['age'],a['unit']) for a in age_assertions if a['scope']=='primary' and a['age'] is not None}
    all_ages={(a['age'],a['unit']) for a in age_assertions if a['age'] is not None}
    if any(a['numeric_character_repair'] for a in age_assertions):flags.append('age:numeric_character_repair')
    if len(all_ages)>1:flags.append('age:source_assertions_disagree')
    if any(a['remainder'] or a['age'] is None for a in age_assertions):flags.append('age:unparsed_or_composite')
    age,unit=next(iter(primary)) if len(primary)==1 else (None,None)
    for field,value in [('# Age',age),('Unit of time',unit)]:fields[field]=dict(value=value,status=('repaired_candidate' if any(a['numeric_character_repair'] and a['scope']=='primary' for a in age_assertions) else 'candidate') if value is not None else 'missing_or_multiple',assertions=age_assertions)
    fields['notes']=dict(value='\n'.join(dict.fromkeys(notes)) or None,status='partial_labeled_notes_only')
    for field in ['Last Name','First Name/Initial','Middle Name/Initial']:fields[field]=dict(value=None,status='not_implemented_full_name_preserved')
    fields['double check']=dict(value=None,status='internal_workflow_not_extracted')
    fields['Plat']=dict(value=record.get('plat'),status='configured_book_section' if record.get('plat') else 'appendix_plat_requires_linkage')
    fields['Lot']=dict(value=record['lot'],status='unverified_heading_candidate' if record['lot'] else 'page_top_context_not_loaded')
    fields['Site']=dict(value=site,status=site_status,raw=raw_site)
    record.update(site=site,site_raw=raw_site,name_raw=name,fields=fields,assertions=assertions,review_flags=flags,
                  raw_text='\n'.join(line['text'] for line in record['lines']),bbox=[min(l['bbox'][0] for l in record['lines']),min(l['bbox'][1] for l in record['lines']),max(l['bbox'][2] for l in record['lines']),max(l['bbox'][3] for l in record['lines'])])
    if raw_site is not None and re.match(r'^[0-9OIl]+\s+[0-9OIl]+(?=\s|$)',tail):
        record['site']=None;record['fields']['Site']['value']=None;record['fields']['Site']['status']='ambiguous_separated_site_tokens';record['review_flags'].append('site:ambiguous_separated_site_tokens')
    record['anchor_y']=record['lines'][0]['words'][0]['bbox'][1]
    del record['lines']
    return record

def source_segments(lines):
    segments=[]
    for page in dict.fromkeys(line['pdf_page'] for line in lines):
        page_lines=[l for l in lines if l['pdf_page']==page]
        segments.append(dict(pdf_page=page,bbox=[min(l['bbox'][0] for l in page_lines),min(l['bbox'][1] for l in page_lines),max(l['bbox'][2] for l in page_lines),max(l['bbox'][3] for l in page_lines)],raw_text='\n'.join(l.get('raw_ocr_line',l['text']) for l in page_lines)))
    return segments

def is_group_line(text):
    if re.match(r'^Sites(?=\s|[0-9])',text,re.I) or re.match(r'^(?:All|Alf)\s+sites\b.*Unknown',text,re.I):return True
    if SITE_START.match(text):
        tail=SITE_START.sub('',text,count=1).strip()
        m=re.match(r'([0-9OIl!+_, &.\-]+(?:rest\s+)?)Unknown\b',tail,re.I)
        if m and re.search(r'[,+&\-]',m[1]):return True
    return False


def tsv_lines(data,dpi,page):
    grouped={}
    for row in csv.DictReader(io.StringIO(data.decode('utf-8-sig')),delimiter='\t',quoting=csv.QUOTE_NONE):
        if row['level']!='5' or not row['text'].strip():continue
        key=tuple(row[k] for k in ['page_num','block_num','par_num','line_num'])
        x,y,w,h=[int(row[k])*72/dpi for k in ['left','top','width','height']]
        confidence=float(row['conf'])
        if min(x,y,w,h)<0:raise ValueError('Invalid word coordinates')
        grouped.setdefault(key,[]).append(dict(text=row['text'],bbox=[x,y,x+w,y+h],confidence=confidence))
    result=[]
    for words in grouped.values():
        result.append(dict(text=' '.join(w['text'] for w in words),words=words,pdf_page=page,
            bbox=[min(w['bbox'][0] for w in words),min(w['bbox'][1] for w in words),
                  max(w['bbox'][2] for w in words),max(w['bbox'][3] for w in words)]))
    return result


SOURCE_HEADING_OBSERVATIONS = {(215, 'Lot: $13 Owner: Henry Casey Purchased: 1899/10/14'): ('513', ''), (221, 'Lot: $25. Owner: Mrs. James Thomas Purchased: 1900/03/'): ('525', ''), (223, 'Lot: §28 Owner: E.B. White Purchased: 1897/06/01'): ('528', ''), (227, 'Lot: $35 W Owner: Elizabeth Milhollen Purchased: 1905/04/29'): ('535', 'W'), (250, 'Lot: S83 E Owner: W.C. Hern Purchased: 1931/02/28'): ('583', 'E'), (254, 'Lot: $92 E Owner: Charles T. Lawson Purchased: 1908/07/06'): ('592', 'E')}


def heading_candidate(line,section,index):
    text=line['text'];rest=LOT_START.sub('',text,count=1)
    pattern=r'(?P<base>[0-9IlO]+?)(?P<half>\s*[1Il]/2|\s*½|\.5)?\s*(?P<div>[NSEW]?)(?=\s|[.,]|$)'
    m=re.match(pattern,rest,re.I)
    lot=None;status='unparsed_heading'
    if m:
        base=m['base'].translate(str.maketrans({'I':'1','l':'1','O':'0'}))
        lot=str(int(base))+('.5' if m['half'] else '')
        status='literal_candidate' if base==m['base'] and not (m['half'] and re.search('[Il]',m['half'])) else 'repaired_candidate'
    observation=SOURCE_HEADING_OBSERVATIONS.get((line['pdf_page'],text)) if section=='B' else None
    division=m['div'].upper() if m else ''
    if observation:
        lot,division=observation;status='source_heading_checked'
    return dict(heading_id=f'{section}-H{line["pdf_page"]:03}-{index:03}',
        pdf_page=line['pdf_page'],raw_text=line.get('raw_ocr_line',text),bbox=line['bbox'],
        lot_candidate=lot,lot_division=division,status=status,
        source_observation=dict(reviewer='assistant',review_date='2026-11-17',
          source_pdf_sha256=BOOKS['I'],scope='Printed lot and division only; checked against scan') if observation else None)


def normalize_line(line):
    line=dict(line);text=line['text'];words=line['words']
    # Only recognize label spelling variants at the beginning of a source line.
    repaired=re.sub(r'^(?:Sile|Stte|Siie)(?=\s|\d)','Site',text,flags=re.I)
    if repaired!=text:
        line['raw_ocr_line']=text;line['text']=repaired;line['anchor_label_repaired']=True
    # Tesseract occasionally emits punctuation before a real Site/Lot label.
    for index,word in enumerate(words[:3]):
        if index and re.match(r'^(?:Site(?=\s|\d|$)|Lot[:;]?$)',word['text'],re.I) and all(re.fullmatch(r'[|;:.,!‘’"*†‡]',w['text']) for w in words[:index]):
            line['raw_ocr_line']=text;line['text']=' '.join(w['text'] for w in words[index:]);line['anchor_label_repaired']=True
            break
    return line


def parse_section(section,pages,book_hash):
    records=[];headings=[];unassigned=[];current=None;heading=None;counts=collections.Counter()
    def finish():
        nonlocal current
        if current is None:return
        lines=current['lines'];segments=source_segments(lines);group=current['entry_type']=='grouped_sites'
        if group:
            current['raw_text']='\n'.join(l.get('raw_ocr_line',l['text']) for l in lines)
            current.pop('lines');current.update(site=None,name_raw=None,fields={},assertions=[],review_flags=['grouped_sites_not_expanded'])
            current['bbox']=segments[0]['bbox']
        else:
            entry=finish_record(current,None)
            entry['raw_text']='\n'.join(l.get('raw_ocr_line',l['text']) for l in lines)
            entry['bbox']=segments[0]['bbox']
            if not entry['name_raw']:entry['review_flags'].append('name:empty')
            if entry['site'] is not None and int(entry['site'])>12:entry['review_flags'].append('site:outside_usual_0_to_12')
            if name_norm(entry['name_raw']) in ('unknown','unknowns'):entry['entry_type']='unidentified_placeholder'
            if re.search(r'\b(?:Infants?|Children|Child|Daughter|Son|Monument|Memorial)\b',entry['name_raw'],re.I):entry['review_flags'].append('entry:relationship_or_memorial_wording')
            if any(re.search(r'\bPlace\s*[:;]',l['text'],re.I) for l in lines):entry['review_flags'].append('place:source_label_requires_context_check')
            if any(re.search(r'(?<![A-Za-z])(?:TS|IB|CR)\s*(?:Birth|Death|Burial)',l['text'],re.I) for l in lines):entry['review_flags'].append('source:joined_label_assertions_unparsed')
            if re.search(r'\b(?:Birth|Death|Burial|Cause|Age|Place|Died)\b',entry['name_raw'],re.I):entry['review_flags'].append('name:possible_field_label_contamination')
            current=entry
        current.update(source_segments=segments,pdf_pages=[s['pdf_page'] for s in segments],
                       source_pdf_sha256=book_hash,validation_status='unverified_candidate')
        if len(segments)>1:current['review_flags'].append('record_spans_pdf_pages')
        if current.get('anchor_label_repaired'):current['review_flags'].append('boundary:site_label_repaired')
        if heading and heading['status'] in ('unparsed_heading','repaired_candidate'):current['review_flags'].append('lot:'+heading['status'])
        if heading and heading.get('source_observation'):
            current['lot_source_observation']=heading['source_observation']
            if not group:current['fields']['Lot']['status']='source_heading_checked'
        if current['lot'] is None:current['review_flags'].append('lot:unresolved_context')
        current['review_flags']=list(dict.fromkeys(current['review_flags']))
        current['source_evidence_sha256']=hashlib.sha256(json.dumps(dict(book_hash=book_hash,section=section,segments=segments),sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        records.append(current);current=None
    def start(line,group=False):
        nonlocal current
        finish();counts[line['pdf_page']]+=1
        current=dict(candidate_id=f'{section}-P{line["pdf_page"]:03}-{counts[line["pdf_page"]]:03}',
            section=section,book=SECTIONS[section][0],plat=section if section!='APPENDIX' else None,
            entry_type='grouped_sites' if group else 'single_site_source_entry',
            pdf_page=line['pdf_page'],page_entry_index=counts[line['pdf_page']],
            lot=heading['lot_candidate'] if heading else None,lot_division=heading['lot_division'] if heading else '',
            heading_id=heading['heading_id'] if heading else None,
            heading_pdf_page=heading['pdf_page'] if heading else None,
            lot_inherited_from_previous_page=bool(heading and heading['pdf_page']!=line['pdf_page']),
            anchor_label_repaired=bool(line.get('anchor_label_repaired')),lines=[line])
    for page,page_lines,height in pages:
        for original in page_lines:
            line=normalize_line(original);text=line['text']
            if line['bbox'][1]>height-48 and re.fullmatch(r'[0-9Il|]+',text.strip()):
                # Retain footer evidence in diagnostics, outside burial records.
                unassigned.append(dict(section=section,pdf_page=page,text=text,bbox=line['bbox'],reason='page_footer_candidate'));continue
            if re.fullmatch(r'(?:UNION CEMETERY|LEESBURG.*|PLAT\s+(?:B|C|D|E|NEW)|APPENDIX A|Corrections to PLATS A & B)',text.strip(),re.I):
                unassigned.append(dict(section=section,pdf_page=page,text=text,bbox=line['bbox'],reason='section_heading'));continue
            if LOT_START.match(text):
                finish();heading=heading_candidate(line,section,len(headings)+1);headings.append(heading)
                # Appendix records have Lot and Site on the same printed line.
                site_match=re.search(r'\bSite(?=\s|[0-9OIl])',text,re.I)
                if site_match:
                    body=dict(line,text=text[site_match.start():],raw_ocr_line=original['text'])
                    start(body)
                continue
            if is_group_line(text):start(line,True)
            elif SITE_START.match(text):start(line)
            elif current:current['lines'].append(line)
            else:unassigned.append(dict(section=section,pdf_page=page,text=text,bbox=line['bbox'],reason='outside_detected_entry'))
    finish()
    return records,headings,unassigned


def read_verified(archive,section):
    book,first,last=SECTIONS[section];prefix=section.lower()+'/'
    manifest=json.loads(archive.read(prefix+'run_manifest.json'));config=manifest['config']
    summary=json.loads(archive.read(prefix+'summary.json'));status=json.loads(archive.read(prefix+'run_status.json'))
    if config.get('source_pdf_sha256')!=BOOKS[book] or config.get('section')!=section or config.get('pdf_page_range')!=[first,last]:
        raise ValueError('Source identity/interval mismatch: '+section)
    if not summary.get('collection_complete') or status.get('status')!='complete':raise ValueError('Incomplete OCR section '+section)
    if set(status.get('completed_pdf_pages',[]))!=set(range(first,last+1)):raise ValueError('Incomplete page inventory: '+section)
    pages=[]
    for number in range(first,last+1):
        info=manifest['pages'][str(number)]
        if info.get('status')!='complete' or info.get('pdf_page')!=number:raise ValueError('Incomplete page '+str(number))
        names={f'page_{number:03}_tesseract.txt',f'page_{number:03}_tesseract.tsv'}
        if set(info['output_sha256'])!=names:raise ValueError('Unexpected page files')
        contents={}
        for name,wanted in info['output_sha256'].items():
            data=archive.read(prefix+name)
            if hashlib.sha256(data).hexdigest()!=wanted:raise ValueError('Hash mismatch: '+name)
            contents[Path(name).suffix]=data
        lines=tsv_lines(contents['.tsv'],config['render_dpi'],number)
        words=' '.join(w['text'] for l in lines for w in l['words'])
        if ' '.join(words.split())!=' '.join(contents['.txt'].decode('utf-8-sig').split()):raise ValueError('TXT/TSV mismatch')
        pages.append((number,lines,info['pdf_size_points'][1]))
    return pages


def priority(record):
    flags=record['review_flags']
    if any(f.startswith(('lot:','site:','boundary:','name:empty')) for f in flags):return 1
    if record['section']=='APPENDIX':return 2
    if any(f.startswith(('dates:','Birthday:','Death Day:','Burial:','source:')) for f in flags):return 3
    if record['entry_type']=='grouped_sites':return 4
    return 5


def run(zip_path,out):
    if out.exists() and any(out.iterdir()):raise ValueError('Choose a new/empty output directory')
    all_records=[];headings=[];orphans=[];sections={}
    with zipfile.ZipFile(zip_path) as archive:
        names=archive.namelist()
        if len(names)!=len(set(names)):raise ValueError('Duplicate ZIP member names')
        if sum(i.file_size for i in archive.infolist())>100_000_000:raise ValueError('Unexpectedly large OCR bundle')
        # Validate all source files before parsing or creating outputs.
        source_pages={k:read_verified(archive,k) for k in SECTIONS}
        for section,pages in source_pages.items():
            records,section_headings,unassigned=parse_section(section,pages,BOOKS[SECTIONS[section][0]])
            all_records+=records;headings+=section_headings;orphans+=unassigned
            sections[section]=dict(pages=len(pages),candidate_entries=len(records),
                grouped_entries=sum(r['entry_type']=='grouped_sites' for r in records),
                lot_headings=len(section_headings),unparsed_headings=sum(h['lot_candidate'] is None for h in section_headings),
                entries_without_lot=sum(r['lot'] is None for r in records),
                entries_without_site=sum(r['site'] is None for r in records),
                entries_spanning_pages=sum(len(r['pdf_pages'])>1 for r in records))
    # Same-site entries can be valid repeated burials; report, never deduplicate.
    locations=collections.defaultdict(list)
    for r in all_records:
        if r['plat'] and r['lot'] is not None and r['site'] is not None:locations[(r['plat'],r['lot'],r['lot_division'],r['site'])].append(r)
    for group in locations.values():
        if len(group)>1:
            for r in group:r['review_flags'].append('location:multiple_source_entries_at_site')
    ids=[r['candidate_id'] for r in all_records]
    if len(ids)!=len(set(ids)):raise ValueError('Candidate IDs are not unique')
    out.mkdir(parents=True,exist_ok=True)
    save(out/'candidate_records.json',all_records);save(out/'lot_headings.json',headings);save(out/'unassigned_lines.json',orphans)
    flat=[];queue=[]
    for r in all_records:
        row={f:r['fields'].get(f,{}).get('value') for f in FIELDS}
        row.update(candidate_id=r['candidate_id'],section=r['section'],book=r['book'],
                   name_raw=r['name_raw'],lot_division=r['lot_division'],entry_type=r['entry_type'],
                   pdf_page=r['pdf_page'],pdf_pages=','.join(map(str,r['pdf_pages'])),
                   source_pdf_sha256=r['source_pdf_sha256'],source_evidence_sha256=r['source_evidence_sha256'],
                   review_flags='; '.join(r['review_flags']),validation_status=r['validation_status'])
        flat.append(row)
        if r['review_flags'] or r['section']=='APPENDIX':
            queue.append(dict(candidate_id=r['candidate_id'],section=r['section'],pdf_page=r['pdf_page'],
                lot=r['lot'],site=r['site'],name_raw=r['name_raw'],priority=priority(r),
                review_flags='; '.join(r['review_flags']),source_evidence_sha256=r['source_evidence_sha256']))
    queue.sort(key=lambda r:(r['priority'],list(SECTIONS).index(r['section']),r['pdf_page'],r['candidate_id']))
    write_csv(out/'candidate_records.csv',flat,['candidate_id','section','book']+FIELDS+['name_raw','lot_division','entry_type','pdf_page','pdf_pages','source_pdf_sha256','source_evidence_sha256','review_flags','validation_status'])
    write_csv(out/'review_queue.csv',queue,['candidate_id','section','pdf_page','lot','site','name_raw','priority','review_flags','source_evidence_sha256'])
    # Appendix entries are amendments, not automatically additional burials.
    save(out/'appendix_candidates.json',[r for r in all_records if r['section']=='APPENDIX'])
    batches=[]
    for i in range(0,len(queue),25):
        batch=dict(batch=i//25+1,items=queue[i:i+25],decisions_applied=0)
        batches.append(batch)
    save(out/'review_batches.json',batches)
    summary=dict(parser_version=VERSION,pages_verified=325,sections=sections,
        source_checked_lot_headings=sum(h.get('source_observation') is not None for h in headings),
        candidate_entries_excluding_appendix=sum(r['section']!='APPENDIX' for r in all_records),
        appendix_amendment_candidates=sections['APPENDIX']['candidate_entries'],
        review_queue_entries=len(queue),review_batches_of_25=len(batches),
        priority_counts=dict(collections.Counter(str(r['priority']) for r in queue)),
        source_ocr_zip_sha256=hashlib.sha256(zip_path.read_bytes()).hexdigest(),
        original_files_modified=False,links_applied=0,whole_records_validated=0,validation_complete=False,
        limitations=['Entry counts are not counts of people or burials.',
          'Unrecognized starts may omit or merge entries; recall has not been measured.',
          'Name components are not split; name_raw is preserved.',
          'Place labels are candidate death-place fields pending source-context review.',
          'Unlabeled notes remain in raw_text; notes field covers labeled TS/IB/CR only.',
          'Grouped sites are retained without expansion; repeated sites are not deduplicated.',
          'Appendix entries have no asserted plat or person link and are not applied.',
          'No workbook comparison or GIS joins have been performed for these sections.'])
    save(out/'summary.json',summary)
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('ocr_zip',type=Path);parser.add_argument('output',type=Path)
    args=parser.parse_args()
    try:print(json.dumps(run(args.ocr_zip,args.output),indent=2))
    except (OSError,ValueError,KeyError,zipfile.BadZipFile) as error:parser.exit(1,'Parsing stopped: '+str(error)+'\n')

if __name__=='__main__':main()
