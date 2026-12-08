"""Build separate working JSON/SQLite data from reviewed decisions. Never edits XLSX/PDF.
Usage: python cemetery_consolidate.py WORKBOOK V4_RUN RECONCILIATION FIRST_JSON ADDITIONAL_JSON NEW_OUTPUT
"""
import argparse,collections,datetime,hashlib,json,re,sqlite3
from pathlib import Path
import openpyxl


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def generated_hash_matches(p,want):
    b=p.read_bytes().replace(b'\r\n',b'\n')
    return want in [hashlib.sha256(b).hexdigest(),hashlib.sha256(b.replace(b'\n',b'\r\n')).hexdigest()]
def date_value(value):
    if value is None or value=='':return {'value':None,'precision':None,'status':'blank'}
    if isinstance(value,(datetime.datetime,datetime.date)):return {'value':value.strftime('%Y-%m-%d'),'precision':'day','status':'valid'}
    text=str(value).strip()
    if isinstance(value,(int,float)) and int(value)==value:text=str(int(value))
    parts=None;precision=None
    for pattern,order,kind in [(r'(\d{4})-(\d{1,2})-(\d{1,2})',(1,2,3),'day'),(r'(\d{1,2})/(\d{1,2})/(\d{4})',(3,1,2),'day'),(r'(\d{4})/(\d{1,2})/(\d{1,2})',(1,2,3),'day'),(r'(\d{4})-(\d{1,2})',(1,2),'month'),(r'(\d{1,2})/(\d{4})',(2,1),'month'),(r'(\d{4})',(1,),'year')]:
        m=re.fullmatch(pattern,text)
        if m:parts=[int(m[i]) for i in order];precision=kind;break
    if parts is None:return {'value':None,'precision':None,'status':'unrecognized_format'}
    try:datetime.date(parts[0],parts[1] if len(parts)>1 else 1,parts[2] if len(parts)>2 else 1)
    except ValueError:return {'value':None,'precision':precision,'status':'invalid_calendar_date'}
    return {'value':'-'.join([f'{parts[0]:04}']+[f'{x:02}' for x in parts[1:]]),'precision':precision,'status':'valid'}
def serial(v):return v.isoformat() if isinstance(v,(datetime.datetime,datetime.date)) else v


def latest(export):
    entries={e['item_id']:e for e in export['history']}
    rebuilt={k:{f:e[f] for f in ['action','value','note','created_utc']} for k,e in entries.items()}
    if rebuilt!=export['latest']:raise ValueError('Decision history and latest values disagree.')
    return entries


def build(workbook,run,reconciliation,first_path,additional_path,out):
    if out.exists() and any(out.iterdir()):raise ValueError('Choose a new or empty output directory.')
    first=load(first_path);additional=load(additional_path);first_entries=latest(first);additional_entries=latest(additional)
    mapping=load(reconciliation/'mapped_reviews.json');summary=load(run/'summary.json');records=load(run/'parsed_records.json');by_id={r['candidate_id']:r for r in records}
    if summary.get('parser_version')!='4.0-date-candidates':raise ValueError('Select your version 4 run.')
    if sha(workbook)!=first['provenance']['workbook_sha256'] or sha(workbook)!=additional['provenance']['workbook_sha256']:raise ValueError('Workbook differs from reviewed source.')
    for filename,key in [('parsed_records.json','records_sha256'),('date_comparison.csv','comparisons_sha256')]:
        if not generated_hash_matches(run/filename,additional['provenance'][key]):raise ValueError('Additional review does not match '+filename)
    # Different local source filenames are permitted only when all original source digests match.
    if sorted(mapping['new_run_source_hashes'].values())!=sorted(summary['source_sha256'].values()):raise ValueError('Reconciliation source mismatch.')
    expected_pdf=[v for k,v in summary['source_sha256'].items() if k.lower().endswith('.pdf')]
    if expected_pdf!=[first['provenance']['pdf_sha256']] or expected_pdf!=[additional['provenance']['pdf_sha256']]:raise ValueError('PDF provenance mismatch.')
    if mapping['source_provenance']!=first['provenance']:raise ValueError('Mapping belongs to a different first review export.')
    mapped={e['original_item_id']:e for e in mapping['decisions']}
    if set(mapped)!=set(first_entries):raise ValueError('First review and mapping have different item sets.')
    for k,e in mapped.items():
        if e['choice']!=first['latest'][k]:raise ValueError('First review changed after reconciliation: '+k)
    wb=openpyxl.load_workbook(workbook,read_only=True,data_only=True)
    try:sheet=wb.active.title;values=list(wb.active.values)
    finally:wb.close()
    headers=values[0];people={};plat=lot=None
    for row,vals in enumerate(values[1:],2):
        original=dict(zip(headers,vals))
        if original['Plat'] is not None:plat=original['Plat']
        if original['Lot'] is not None:lot=original['Lot']
        people[row]={'record_id':f'workbook-{row:05}','excel_row':row,'sheet':sheet,'original':{k:serial(v) for k,v in original.items()},'selected':{k:serial(v) for k,v in original.items()},'original_types':{k:type(v).__name__ for k,v in original.items()},'reviews':{},'record_status':'unreviewed'}
        people[row]['selected'].update(Plat=plat,Lot=lot)
        for field in ['Birthday','Death Day','Burial']:
            if isinstance(original[field],(datetime.datetime,datetime.date)):people[row]['selected'][field]=date_value(original[field])['value']
    date_reviews={};groups=[];review_history=[]
    for k,event in first_entries.items():
        e=mapped[k];it=event['item'];choice=e['choice'];review_history.append({'batch':'first','event':event,'mapping_status':e['status']})
        if choice['action'] not in ['accept_proposed','keep_current','custom']:raise ValueError('First batch contains an unfinished decision.')
        if e['status']=='needs_reconciliation':raise ValueError('Resolve mapping before consolidation: '+k)
        if it['kind']=='Date comparison':
            ids=e['new_candidate_ids']
            if len(ids)!=1 or ids[0] not in by_id:raise ValueError('Unresolved mapped record: '+k)
            date_reviews[(it['scope']['excel_row'],it['field'])]={'event':event,'candidate_id':ids[0],'batch':'first','mapping_status':e['status']}
        else:groups.append((event,e))
    additional_keys=set()
    for k,event in additional_entries.items():
        it=event['item'];scope=it['scope'];cid=scope['candidate_id'];field=it['field'];key=(scope['excel_row'],field)
        if event['action'] not in ['accept_proposed','keep_current','custom']:raise ValueError('Additional batch contains an unfinished decision.')
        if scope['sheet']!=sheet or cid not in by_id or it['page']!=by_id[cid]['pdf_page']:raise ValueError('Additional decision has mismatched source: '+k)
        if key in additional_keys:raise ValueError('Multiple additional decisions target the same cell.')
        additional_keys.add(key)
        if key in date_reviews and (date_reviews[key]['mapping_status']!='mapped_but_source_text_changed' or date_reviews[key]['candidate_id']!=cid):raise ValueError('Unexpected overlapping decision: '+k)
        date_reviews[key]={'event':event,'candidate_id':cid,'batch':'additional','mapping_status':'current_source'};review_history.append({'batch':'additional','event':event})
    changes=[];flags=[]
    for (row,field),rev in date_reviews.items():
        person=people[row];e=rev['event'];it=e['item'];cid=rev['candidate_id']
        if field not in ['Birthday','Death Day','Burial'] or it['scope']['sheet']!=sheet:raise ValueError('Unsupported date review target.')
        old=person['selected'][field];person['selected'][field]=e['value'];norm=date_value(e['value']);notes=e['note'].lower()
        status='reviewed_selection'
        if 'logic' in notes or 'possible dates' in notes:status='source_disagreement_retained'
        if norm['status'] not in ['valid','blank']:status='reviewed_invalid_or_unparsed_date'
        if row==2561 and field=='Burial' and e['value']=='9/31/1926':status='invalid_date_in_printed_source'
        person['reviews'][field]={'decision_id':e['item_id'],'batch':rev['batch'],'action':e['action'],'note':e['note'],'reviewed_at':e['created_utc'],'selected_raw':e['value'],'normalized':norm,'status':status,'candidate_id':cid,'pdf_page':by_id[cid]['pdf_page'],'bbox':by_id[cid]['bbox'],'ocr_assertions':by_id[cid]['date_diagnostics'][field]['assertions']}
        if status!='reviewed_selection':flags.append({'excel_row':row,'field':field,'status':status,'selected_raw':e['value'],'note':e['note']})
        if old!=e['value']:changes.append({'target':'working_person','excel_row':row,'field':field,'before':old,'after':e['value'],'normalized_before':date_value(old),'normalized_after':norm,'decision_id':e['item_id']})
    working_ocr={r['candidate_id']:{'original_extraction':r,'working_lot':r['lot'],'working_gis_lot_key':r['gis_lot_key'],'lot_review':None} for r in records}
    for event,m in groups:
        it=event['item'];scope=it['scope']
        if event['action']=='keep_current':continue
        if it['kind']=='Workbook lot group':
            value=float(event['value'])
            for row in scope['excel_rows']:
                p=people[row];old=p['selected']['Lot'];p['selected']['Lot']=value;p['reviews']['Lot']={'decision_id':event['item_id'],'selected_raw':event['value'],'note':event['note'],'pdf_page':it['page'],'status':'reviewed_source_lot_selection'}
                changes.append({'target':'working_person','excel_row':row,'field':'Lot','before':old,'after':value,'decision_id':event['item_id']})
        elif it['kind']=='OCR lot heading':
            for cid in m['new_candidate_ids']:
                o=working_ocr[cid];old=o['working_lot'];o['working_lot']=event['value'];o['working_gis_lot_key']='A-'+event['value'];o['lot_review']={'decision_id':event['item_id'],'note':event['note'],'pdf_page':it['page']}
                changes.append({'target':'working_ocr','candidate_id':cid,'field':'lot','before':old,'after':event['value'],'decision_id':event['item_id']})
        else:raise ValueError('Unsupported group correction.')
    for p in people.values():
        p['normalized_dates']={f:date_value(p['selected'][f]) for f in ['Birthday','Death Day','Burial']}
        p['record_status']='partially_reviewed' if p['reviews'] else 'unreviewed'
        p['gis_lot_key']=str(p['selected']['Plat'])+'-'+str(p['selected']['Lot']).removesuffix('.0')
    info={'workbook_rows':len(people),'unique_review_items':len(date_reviews)+len(groups),
          'reviewed_date_fields':len(date_reviews),'people_with_reviewed_fields':sum(bool(p['reviews']) for p in people.values()),'working_person_changes':sum(c['target']=='working_person' for c in changes),'date_value_changes':sum(c['target']=='working_person' and c['field']!='Lot' and c['normalized_before']!=c['normalized_after'] for c in changes),'date_format_only_changes':sum(c['target']=='working_person' and c['field']!='Lot' and c['normalized_before']==c['normalized_after'] for c in changes),'working_ocr_heading_targets':sum(c['target']=='working_ocr' for c in changes),'flagged_reviewed_fields':len(flags),'original_workbook_modified':False,'whole_records_validated':0,'reconciliation_rerun_required':True,'source_workbook_sha256':sha(workbook)}
    out.mkdir(parents=True,exist_ok=True)
    payload={'summary':info,'people':list(people.values()),'review_history':review_history,'changes':changes,'flags':flags}
    (out/'working_data.json').write_text(json.dumps(payload,indent=2),encoding='utf-8')
    (out/'working_ocr.json').write_text(json.dumps(list(working_ocr.values()),indent=2),encoding='utf-8')
    (out/'summary.json').write_text(json.dumps(info,indent=2),encoding='utf-8')
    db=sqlite3.connect(out/'working_data.sqlite')
    with db:
        db.execute('CREATE TABLE people(record_id TEXT PRIMARY KEY,excel_row INTEGER UNIQUE,record_status TEXT,data_json TEXT)')
        db.executemany('INSERT INTO people VALUES(?,?,?,?)',[(p['record_id'],p['excel_row'],p['record_status'],json.dumps(p)) for p in people.values()])
        for table,data in [('review_history',review_history),('changes',changes),('flags',flags),('ocr_records',list(working_ocr.values()))]:
            db.execute(f'CREATE TABLE {table}(sequence INTEGER PRIMARY KEY,data_json TEXT)');db.executemany(f'INSERT INTO {table}(data_json) VALUES(?)',[(json.dumps(x),) for x in data])
    assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok';db.close()
    return info


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['workbook','run','reconciliation','first','additional','output']:p.add_argument(name,type=Path)
    a=p.parse_args()
    try:print(json.dumps(build(a.workbook,a.run,a.reconciliation,a.first,a.additional,a.output),indent=2))
    except (OSError,ValueError,KeyError,sqlite3.Error) as e:p.exit(1,f'Consolidation stopped: {e}\n')
if __name__=='__main__':main()
