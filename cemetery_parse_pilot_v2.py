"""Parse the fresh OCR pilot and compare candidates with a reviewed working snapshot.
Usage: python cemetery_parse_pilot_v2.py PILOT_DIR WORKING_DIR CURRENT_MATCH_DIR NEW_OUTPUT_DIR
Standard library only. Writes separate candidates/reports; never applies links or edits inputs.
"""
import argparse, collections, csv, datetime, difflib, hashlib, json, re, zipfile
from pathlib import Path


def load(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def identifier(value):
    if value is None:return ''
    if isinstance(value,(int,float)) and int(value)==value:return str(int(value))
    return str(value).strip()
def name_norm(value):
    text=re.split(r'\b(?:Dath|Deathi|Dealh|ASe|Agc|Age|Birth|Burial|Bunal|Death|Bwial|Died|Ded|Cause|TS|IB)\s*[:;]',str(value or ''),maxsplit=1,flags=re.I)[0]
    text=re.sub(r'^(?:(?:Dr|Mrs|Mr|Miss|Rev|Capt|Col)\.?\s+)+','',text,flags=re.I)
    return re.sub('[^a-z0-9]','',text.lower())
def compare_text(value):return re.sub(r'\s+',' ',str(value or '')).strip().lower()
def write_csv(path,rows,columns):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=columns);writer.writeheader();writer.writerows(rows)
def save(path,value):path.write_text(json.dumps(value,indent=2,ensure_ascii=False),encoding='utf-8')


LABELS=re.compile(r'\b(Birth|Buth|Death|Burial|Cause|Died|Age|TS|IB|CR)(?:\s*[:;]|(?<=Age)(?=\s+[0-9Il|]))',re.I)
SITE_START=re.compile(r'^Site(?=\s|[0-9OIl!])',re.I)
LOT_START=re.compile(r'^Lot(?=\s|[:!.])\s*[:!.]?\s*',re.I)
DATE_FIELDS={'birth':'Birthday','buth':'Birthday','death':'Death Day','burial':'Burial'}


def tsv_lines(path,dpi):
    grouped={}
    with path.open(encoding='utf-8-sig',newline='') as f:
        for row in csv.DictReader(f,delimiter='\t'):
            if row['level']!='5' or not row['text'].strip():continue
            key=tuple(row[k] for k in ['page_num','block_num','par_num','line_num'])
            x,y,w,h=[int(row[k])*72/dpi for k in ['left','top','width','height']]
            grouped.setdefault(key,[]).append(dict(text=row['text'],bbox=[x,y,x+w,y+h],confidence=float(row['conf'])))
    lines=[]
    for words in grouped.values():
        lines.append(dict(text=' '.join(w['text'] for w in words),words=words,
                          bbox=[min(w['bbox'][0] for w in words),min(w['bbox'][1] for w in words),max(w['bbox'][2] for w in words),max(w['bbox'][3] for w in words)]))
    return lines


def lot_heading(text,page,index):
    rest=LOT_START.sub('',text,count=1)
    m=re.match(r'(\d+)(?:\s*([1Il]/2|½)|(?P<decimal>\.5))?\s*([NSEW]?)(?=\s|[.,]|$)',rest,re.I)
    lot=str(int(m[1]))+('.5' if m[2] or m['decimal'] else '') if m else None
    division=m[4].upper() if m else ''
    return dict(pdf_page=page,heading_index=index,raw_text=text,lot_candidate=lot,lot_division=division)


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
    match=re.match(r'([0-9OIl!]+)(?:\.)?(?=\s|$)\s*',tail)
    raw_site=match[1] if match else None;site=None;site_status='missing_site_token'
    if raw_site and raw_site.isdigit():site=str(int(raw_site));site_status='literal_candidate'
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
    elif record['lot'] not in lot_keys:flags.append('lot:not_present_in_working_snapshot')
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
            assertions.append(dict(label=label[1],raw_value=value,line=number,bbox=line['bbox'],scope='note' if note_context else 'primary'))
    fields={}
    for field in ['Birthday','Death Day','Burial']:
        items=[]
        for a in assertions:
            if DATE_FIELDS.get(a['label'].lower())==field:
                item=parse_date(a['raw_value'],a['label']);item.update(line=a['line'],scope=a['scope']);items.append(item)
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
    for field,label in [('Cause of Death','cause'),('Place of Death','died')]:
        items=[a for a in assertions if a['label'].lower()==label and a['scope']=='primary'];values={a['raw_value'] for a in items}
        fields[field]=dict(value=next(iter(values)) if len(values)==1 else None,status='candidate_text' if len(values)==1 else 'missing_or_multiple',assertions=items)
    age_assertions=[]
    for a in assertions:
        if a['label'].lower()!='age':continue
        fixed=re.sub(r'^([Il|])(?=\s)', '1',a['raw_value'])
        m=re.match(r'(\d+)\s*(years?|months?|days?|hours?|minutes?)\b',fixed,re.I)
        age_assertions.append(dict(raw=a['raw_value'],age=int(m[1]) if m else None,unit=m[2].lower().rstrip('s')+'s' if m else None,scope=a['scope'],line=a['line'],numeric_character_repair=fixed!=a['raw_value'],remainder=fixed[m.end():].strip() if m else fixed))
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
    fields['Plat']=dict(value='A',status='configured_book_section')
    fields['Lot']=dict(value=record['lot'],status='unverified_heading_candidate' if record['lot'] else 'page_top_context_not_loaded')
    fields['Site']=dict(value=site,status=site_status,raw=raw_site)
    record.update(site=site,site_raw=raw_site,name_raw=name,fields=fields,assertions=assertions,review_flags=flags,
                  raw_text='\n'.join(line['text'] for line in record['lines']),bbox=[min(l['bbox'][0] for l in record['lines']),min(l['bbox'][1] for l in record['lines']),max(l['bbox'][2] for l in record['lines']),max(l['bbox'][3] for l in record['lines'])])
    record['anchor_y']=record['lines'][0]['words'][0]['bbox'][1]
    del record['lines']
    return record


def parse_page(lines,page,lot_keys):
    records=[];headings=[];current=None;heading=None
    for line in lines:
        text=line['text']
        if LOT_START.match(text):
            if current:records.append(finish_record(current,lot_keys));current=None
            heading=lot_heading(text,page,len(headings)+1);headings.append(heading)
        elif SITE_START.match(text):
            if current:records.append(finish_record(current,lot_keys))
            current=dict(candidate_id=f'T-P{page:03}-{len(records)+1:03}',pdf_page=page,page_entry_index=len(records)+1,plat='A',
                         lot=heading['lot_candidate'] if heading else None,lot_division=heading['lot_division'] if heading else '',
                         heading_index=heading['heading_index'] if heading else None,lines=[line])
        elif current and not (re.fullmatch(r'\d+',text.strip()) and text.strip()==str(page-8)):
            current['lines'].append(line)
    if current:records.append(finish_record(current,lot_keys))
    return records,headings


def compare_records(records,data,ocr,old_links):
    people=data['people'];by_location=collections.defaultdict(list);old_by_page=collections.defaultdict(list)
    for p in people:
        s=p['selected'];by_location[tuple(identifier(s[k]) for k in ['Plat','Lot','Site'])].append(p)
    for o in ocr:old_by_page[o['original_extraction']['pdf_page']].append(o)
    link_map={r['candidate_id']:int(r['excel_row']) for r in old_links if r['excel_row']}
    row_owner={row:cid for cid,row in link_map.items()};proposals=[];comparisons=[]
    for r in records:
        nearby=sorted(old_by_page[r['pdf_page']],key=lambda o:abs(o['original_extraction']['bbox'][1]-r['anchor_y']))
        aligned=None
        if nearby:
            distance=abs(nearby[0]['original_extraction']['bbox'][1]-r['anchor_y'])
            second=abs(nearby[1]['original_extraction']['bbox'][1]-r['anchor_y']) if len(nearby)>1 else 999
            if distance<=4 and second-distance>=3:aligned=nearby[0]['original_extraction']['candidate_id']
        previous_row=link_map.get(aligned);candidates=by_location[('A',identifier(r['lot']),identifier(r['site']))] if r['lot'] and r['site'] is not None else []
        def score(p):return difflib.SequenceMatcher(None,name_norm(r['name_raw']),name_norm(' '.join(str(p['selected'].get(k) or '') for k in ['First Name/Initial','Middle Name/Initial','Last Name']))).ratio()
        ranked=sorted(candidates,key=score,reverse=True);best=ranked[0] if ranked else None
        value=score(best) if best else None;margin=value-score(ranked[1]) if len(ranked)>1 else None
        eligible=bool(best and value>=.82 and (margin is None or margin>=.10))
        reason='no_same_location_candidate' if not candidates else 'name_below_threshold' if value<.82 else 'name_ambiguous' if not eligible else 'same_as_existing_provisional_link' if best['excel_row']==previous_row else 'new_provisional_suggestion'
        if eligible and best['excel_row'] in row_owner and row_owner[best['excel_row']]!=aligned:eligible=False;reason='row_reserved_to_another_existing_candidate'
        if eligible and previous_row is not None and best['excel_row']!=previous_row:eligible=False;reason='would_change_existing_link_review_required'
        if r['lot'] is None:reason='page_top_context_not_loaded'
        elif r['site'] is None:reason='site_unparsed_or_missing'
        suggestion=best['excel_row'] if eligible else None
        proposals.append(dict(candidate_id=r['candidate_id'],pdf_page=r['pdf_page'],lot=r['lot'],site=r['site'],name_raw=r['name_raw'],aligned_old_candidate=aligned or '',existing_excel_row=previous_row or '',suggested_excel_row=suggestion or '',top_excel_row=best['excel_row'] if best else '',name_similarity=round(value,4) if value is not None else '',margin=round(margin,4) if margin is not None else '',status=reason,review_flags='; '.join(r['review_flags'])))
        if suggestion is None:continue
        for field in ['Birthday','Death Day','Burial','Cause of Death','Place of Death','# Age','Unit of time']:
            candidate=r['fields'][field]['value'];working=best['normalized_dates'][field]['value'] if field in ['Birthday','Death Day','Burial'] else best['selected'][field]
            state='both_blank' if working in [None,''] and candidate in [None,''] else 'agree' if compare_text(working)==compare_text(candidate) else 'fresh_missing_or_unparsed' if candidate is None else 'working_blank' if working in [None,''] else 'different'
            if field in ['Birthday','Death Day','Burial'] and best['normalized_dates'][field]['status'] not in ['valid','blank']:state='working_value_invalid'
            review=best['reviews'].get(field)
            comparisons.append(dict(candidate_id=r['candidate_id'],pdf_page=r['pdf_page'],excel_row=suggestion,field=field,working_selected=best['selected'][field],working_normalized=working,fresh_candidate=candidate,comparison=state,existing_review_decision=review['decision_id'] if review else '',fresh_extraction_status=r['fields'][field]['status']))
    # Suggestions are not assignments. Surface any competing proposals explicitly.
    counts=collections.Counter(p['suggested_excel_row'] for p in proposals if p['suggested_excel_row'])
    for p in proposals:
        if p['suggested_excel_row'] and counts[p['suggested_excel_row']]>1:p['status']='competing_pilot_suggestions_review_required'
    return proposals,comparisons


SOURCE_REFERENCE = json.loads('{"reference_version":"1.0-selected-visual-checks","source_pdf_sha256":"3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de","review_bundle_sha256":"4e7db7cfbc0871dfc88c4adc7f7fda63cc1491a6e3fa5324a00115ad2d40613c","review_method":"Assistant visual inspection of scans, with enlarged crop for George N. Dulin site number; comparison with uploaded fresh text.","scope":"Selected source assertions and visible entry starts only; not complete record or whole-book validation.","selection":"Difficult pages and diagnostic examples; not held out or randomly sampled.","whole_records_validated":0,"workbook_changes_authorized_by_this_reference":false,"accuracy_measured":false,"visible_entry_starts":[{"pdf_page":54,"counted_in_scan":21,"fresh_site_starting_lines":21,"note":"Includes SiteO and a Site line with no printed number."},{"pdf_page":106,"counted_in_scan":16,"fresh_site_starting_lines":16},{"pdf_page":150,"counted_in_scan":20,"fresh_site_starting_lines":20}],"checks":[{"pdf_page":54,"printed_page":46,"location":"heading 1","field":"Lot heading","expected_from_scan":"127 N","fresh_ocr_observed":"127N","result":"matches_source_ignoring_spacing_and_terminal_punctuation","note":""},{"pdf_page":54,"printed_page":46,"location":"heading 2","field":"Lot heading","expected_from_scan":"127 S","fresh_ocr_observed":"1278S","result":"differs_from_source","note":""},{"pdf_page":106,"printed_page":98,"location":"heading 1","field":"Lot heading","expected_from_scan":"257","fresh_ocr_observed":"257.","result":"matches_source_ignoring_spacing_and_terminal_punctuation","note":""},{"pdf_page":106,"printed_page":98,"location":"heading 2","field":"Lot heading","expected_from_scan":"258 E","fresh_ocr_observed":"258E","result":"matches_source_ignoring_spacing_and_terminal_punctuation","note":""},{"pdf_page":106,"printed_page":98,"location":"heading 3","field":"Lot heading","expected_from_scan":"258 W","fresh_ocr_observed":"258 W","result":"matches_source_ignoring_spacing_and_terminal_punctuation","note":""},{"pdf_page":106,"printed_page":98,"location":"heading 4","field":"Lot heading","expected_from_scan":"259","fresh_ocr_observed":"259","result":"matches_source_ignoring_spacing_and_terminal_punctuation","note":""},{"pdf_page":150,"printed_page":142,"location":"heading 1","field":"Lot heading","expected_from_scan":"369","fresh_ocr_observed":"369","result":"matches_source_ignoring_spacing_and_terminal_punctuation","note":""},{"pdf_page":150,"printed_page":142,"location":"heading 2","field":"Lot heading","expected_from_scan":"370","fresh_ocr_observed":"370","result":"matches_source_ignoring_spacing_and_terminal_punctuation","note":""},{"pdf_page":54,"printed_page":46,"location":"entry 16; lot 127 N, site 10","field":"Full name","expected_from_scan":"O. S. Richardson","fresh_ocr_observed":"O. 8. Richardson","result":"differs_from_source","note":"Existing OCR preserves the S correctly; fresh OCR is not universally better."},{"pdf_page":54,"printed_page":46,"location":"entry 11; Child of Haislip","field":"Site","expected_from_scan":"0","fresh_ocr_observed":"O","result":"requires_numeric_character_interpretation","note":"Retain SiteO verbatim; any O-to-0 interpretation must be explicit and reviewable."},{"pdf_page":54,"printed_page":46,"location":"entry 12; Child of Shiner","field":"Site","expected_from_scan":null,"fresh_ocr_observed":null,"result":"source_number_not_printed","note":"Blank source site must remain unknown. Do not assign 0 or carry a previous site forward."},{"pdf_page":54,"printed_page":46,"location":"entry 18; Mary F. Holder","field":"Cause of Death","expected_from_scan":"Worms","fresh_ocr_observed":"Wonns","result":"differs_from_source","note":""},{"pdf_page":54,"printed_page":46,"location":"entry 1; J. Manning Lewis","field":"Death Day","expected_from_scan":"1905/02/11","fresh_ocr_observed":"1905/02/11","result":"matches_source","note":""},{"pdf_page":54,"printed_page":46,"location":"entry 1; J. Manning Lewis","field":"Burial","expected_from_scan":"1906/02/13","fresh_ocr_observed":"1906/02/13","result":"matches_source","note":"The unusual death/burial interval appears in print. Flag for historical follow-up; do not silently change the year."},{"pdf_page":106,"printed_page":98,"location":"entry 1; Francis Whiting Powell","field":"Age assertions","expected_from_scan":{"age_label":"26 years","TS_text":"Age 25 years"},"fresh_ocr_observed":{"age_label":"26 years","TS_text":"Age 25 years"},"result":"matches_conflicting_source_assertions","note":"Keep both assertions and their source context. Do not silently choose one age."},{"pdf_page":150,"printed_page":142,"location":"entry 9; James W. Dulin","field":"Birthday","expected_from_scan":"1850/12/17","fresh_ocr_observed":"1850/12/17","result":"matches_source","note":""},{"pdf_page":150,"printed_page":142,"location":"entry 11; Helen Alice Dulin","field":"Birthday","expected_from_scan":"1876/11/28","fresh_ocr_observed":"1876/11/28","result":"matches_source","note":""},{"pdf_page":150,"printed_page":142,"location":"entry 14; Maria Elizabeth Dulin","field":"Death Day","expected_from_scan":"1924/04/11","fresh_ocr_observed":"1924/04/11","result":"matches_source","note":""},{"pdf_page":150,"printed_page":142,"location":"entry 15; George N. Dulin","field":"Site","expected_from_scan":"11","fresh_ocr_observed":"1!","result":"differs_from_source","note":"The second 1 is visible in an enlarged scan crop; do not parse this automatically as site 1."},{"pdf_page":150,"printed_page":142,"location":"entry 18; Richard S. Burke","field":"Full name","expected_from_scan":"Richard S. Burke","fresh_ocr_observed":"Richard \\u00a7. Burke","result":"differs_from_source","note":""},{"pdf_page":150,"printed_page":142,"location":"entry 18; Richard S. Burke","field":"Birthday","expected_from_scan":"1807/12/01","fresh_ocr_observed":"1807/12/01","result":"date_digits_match_but_field_label_damaged","note":"Fresh label is Buth, not Birth. A parser that recognizes only Birth could omit the date."}],"next_stage":"Parse fresh text into separate candidate records, check selected assertions against this reference, and compare against the current reviewed working snapshot. Preserve existing links and all saved decisions; investigate disagreements before applying any changes."}')


def evaluate_reference(records,headings):
    results=[];by_entry={(r['pdf_page'],r['page_entry_index']):r for r in records};by_heading={(h['pdf_page'],h['heading_index']):h for h in headings}
    for check in SOURCE_REFERENCE['checks']:
        page=check['pdf_page'];location=check['location'];field=check['field'];expected=check['expected_from_scan']
        number=int(re.search(r'(?:entry|heading) (\d+)',location)[1]);r=by_entry.get((page,number));got=None
        if field=='Lot heading':
            h=by_heading.get((page,number));got=(h['lot_candidate'] or '')+h['lot_division'] if h else None;want=re.sub(r'\s+','',expected)
        elif r:
            if field=='Full name':got=r['name_raw'];want=expected
            elif field=='Age assertions':
                primary=[a['raw'] for a in r['fields']['# Age']['assertions'] if a['scope']=='primary'];notes=[a['raw'] for a in r['fields']['# Age']['assertions'] if a['scope']=='note']
                got={'age_label':primary[0] if primary else None,'TS_text':'Age '+notes[0] if notes else None};want=expected
            else:got=r['fields'][field]['value'];want=expected.replace('/','-') if field in ['Birthday','Death Day','Burial'] and expected else expected
        else:want=expected
        equivalent=compare_text(got)==compare_text(want) if not isinstance(want,dict) else got==want
        results.append(dict(pdf_page=page,location=location,field=field,expected=want,observed=got,result='matches_checked_assertion' if equivalent else 'different_or_unresolved',note=check['note']))
    return results


def run(pilot,working,matches,out):
    if out.exists() and any(out.iterdir()):raise ValueError('Choose a new or empty output directory.')
    if out.resolve() in [p.resolve() for p in [pilot,working,matches]]:raise ValueError('Output must differ from inputs.')
    pilot_summary=load(pilot/'summary.json');match_summary=load(matches/'summary.json')
    if load(pilot/'run_status.json')['status']!='complete':raise ValueError('The OCR pilot did not finish.')
    if pilot_summary['source_pdf_sha256']!=SOURCE_REFERENCE['source_pdf_sha256']:raise ValueError('Unexpected source PDF provenance.')
    if match_summary.get('comparison_rules_version')!='1.0-conservative-name-cleanup':raise ValueError('Unexpected existing comparison rules.')
    for name in ['working_data.json','working_ocr.json']:
        if digest(working/name)!=match_summary['input_sha256'][name]:raise ValueError('Working snapshot differs from matching inputs: '+name)
    data=load(working/'working_data.json');ocr=load(working/'working_ocr.json')
    with (matches/'record_links.csv').open(encoding='utf-8-sig',newline='') as f:old_links=list(csv.DictReader(f))
    lot_keys={identifier(p['selected']['Lot']) for p in data['people'] if p['selected']['Plat']=='A'}
    inputs=[pilot/'summary.json',pilot/'run_status.json',working/'working_data.json',working/'working_ocr.json',matches/'summary.json',matches/'record_links.csv']
    records=[];headings=[];counts=[]
    for page in pilot_summary['pdf_pages']:
        tsv=pilot/f'page_{page:03}_tesseract.tsv';txt=pilot/f'page_{page:03}_tesseract.txt';inputs.extend([tsv,txt])
        lines=tsv_lines(tsv,pilot_summary['render_dpi'])
        if compare_text(' '.join(l['text'] for l in lines))!=compare_text(txt.read_text(encoding='utf-8-sig')):raise ValueError('TSV/text word sequence differs on page '+str(page))
        rr,hh=parse_page(lines,page,lot_keys);records.extend(rr);headings.extend(hh)
        counts.append(dict(pdf_page=page,parsed_candidates=len(rr)))
    before={str(p):digest(p) for p in inputs}
    proposals,comparisons=compare_records(records,data,ocr,old_links)
    checked=evaluate_reference(records,headings)
    flags=[dict(candidate_id=r['candidate_id'],pdf_page=r['pdf_page'],name_raw=r['name_raw'],reasons=r['review_flags'],raw_text=r['raw_text']) for r in records if r['review_flags']]
    field_review=[c for c in comparisons if c['comparison'] not in ['agree','both_blank']]
    link_review=[p for p in proposals if p['status'] in ['new_provisional_suggestion','row_reserved_to_another_existing_candidate','would_change_existing_link_review_required','competing_pilot_suggestions_review_required']]
    summary=dict(parser_version='fresh-pilot-1.1-raw-age-preserved',page_counts=counts,candidate_records=len(records),lot_headings=len(headings),
                 candidate_suggestions=sum(bool(p['suggested_excel_row']) for p in proposals),
                 suggestion_status_counts=dict(collections.Counter(p['status'] for p in proposals)),
                 field_comparison_counts=dict(collections.Counter(c['comparison'] for c in comparisons)),
                 candidates_with_review_flags=len(flags),field_comparisons_needing_review=len(field_review),selected_source_checks=dict(collections.Counter(c['result'] for c in checked)),
                 existing_provisional_links=sum(bool(x['excel_row']) for x in old_links),
                 existing_reviewed_date_fields=sum(f in ['Birthday','Death Day','Burial'] for p in data['people'] for f in p['reviews']),
                 links_applied=0,original_files_modified=False,whole_records_validated=0,validation_complete=False,
                 source_pdf_sha256=pilot_summary['source_pdf_sha256'],input_sha256=before,
                 limitations=['Pilot pages were selected for problems; selected visual checks are not an unbiased accuracy estimate.',
                              'Page-top lot context remains unknown; preceding pages were not included.',
                              'Lot/site/name suggestions are algorithmic and unverified; no links or corrections are applied.',
                              'Names remain a single raw string; first/middle/last splitting is not implemented.',
                              'Notes extraction covers explicit TS/IB/CR lines only; all raw text is retained.',
                              'The double check column is an internal workflow field, not extracted source content.',
                              'Exact location and name matching cannot independently validate those same fields.'])
    for p in inputs:
        if digest(p)!=before[str(p)]:raise ValueError('An input changed during the run.')
    out.mkdir(parents=True,exist_ok=True)
    save(out/'candidate_records.json',records);save(out/'lot_headings.json',headings)
    save(out/'review_queue.json',{'extraction_issues':flags,'field_comparisons':field_review,'link_suggestions':link_review})
    save(out/'source_reference_checks.json',checked);save(out/'source_reference.json',SOURCE_REFERENCE)
    write_csv(out/'candidate_suggestions.csv',proposals,list(proposals[0]) if proposals else ['candidate_id','status'])
    write_csv(out/'field_comparison.csv',comparisons,list(comparisons[0]) if comparisons else ['candidate_id','field','comparison'])
    save(out/'summary.json',summary)
    with zipfile.ZipFile(out/'pilot_candidate_review.zip','w',compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p.is_file() and p.suffix!='.zip':z.write(p,p.name)
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['pilot','working','matches','output']:parser.add_argument(name,type=Path)
    a=parser.parse_args()
    try:print(json.dumps(run(a.pilot,a.working,a.matches,a.output),indent=2))
    except (OSError,ValueError,KeyError,IndexError) as error:parser.exit(1,f'Pilot parsing stopped: {error}\n')
if __name__=='__main__':main()
