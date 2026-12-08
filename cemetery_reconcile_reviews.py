"""Reconcile existing review decisions with a later run. No source/decision writes.
Usage: python cemetery_reconcile_reviews.py OLD_RUN NEW_RUN DECISIONS_JSON NEW_OUTPUT_DIR
Produces review mapping, new date queue and audit summary only. Does not apply corrections.
"""
import argparse,csv,hashlib,json,collections
from pathlib import Path


def read_json(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write_csv(path,rows,headers):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=headers);w.writeheader();w.writerows(rows)
def verify_hash(path,expected):
    b=path.read_bytes();lf=b.replace(b'\r\n',b'\n')
    # Generated JSON differs between Windows and Linux only by newline translation.
    return expected in {hashlib.sha256(x).hexdigest() for x in [b,lf,lf.replace(b'\n',b'\r\n')]}
def source_hashes(summary):return sorted(summary['source_sha256'].values())
def anchor(rec):return (int(rec['pdf_page']),round(float(rec['bbox'][1]),2),str(rec['lot']),str(rec['site']))


def reconcile(old_run,new_run,decisions,out):
    if out.exists() and any(out.iterdir()):raise ValueError('Choose an empty or new output directory.')
    old_summary=read_json(old_run/'summary.json');new_summary=read_json(new_run/'summary.json');export=read_json(decisions)
    if source_hashes(old_summary)!=source_hashes(new_summary):raise ValueError('The runs use different source files. Reconcile versions before transferring reviews.')
    if old_summary.get('parser_version')!='2.0-lot-divisions':raise ValueError('This transfer expects the reviewed version 2 run as OLD_RUN.')
    provenance=export['provenance']
    for filename,key in [('parsed_records.json','records_sha256'),('date_comparison.csv','comparisons_sha256')]:
        if not verify_hash(old_run/filename,provenance[key]):raise ValueError(f'Decisions do not belong to OLD_RUN: {filename}.')
    if sorted([provenance['pdf_sha256'],provenance['workbook_sha256']])!=source_hashes(old_summary):raise ValueError('Decision source checksums do not match OLD_RUN.')
    latest={}
    for event in export['history']:
        latest[event['item_id']]=dict(action=event['action'],value=event['value'],note=event['note'],created_utc=event['created_utc'])
    if latest!=export['latest']:raise ValueError('Export latest decisions do not agree with their history.')
    old_records={r['candidate_id']:r for r in read_json(old_run/'parsed_records.json')}
    new_records=read_json(new_run/'parsed_records.json');new_by_anchor=collections.defaultdict(list)
    for r in new_records:new_by_anchor[anchor(r)].append(r)
    new_links={x['candidate_id']:x for x in read_csv(new_run/'record_links.csv')}
    history_latest={e['item_id']:e for e in export['history']};mapped=[];covered={};exceptions=[]
    def find(old_id):
        old=old_records[old_id];matches=new_by_anchor[anchor(old)]
        if len(matches)!=1:raise ValueError('Source anchor is missing or ambiguous for '+old_id)
        return old,matches[0]
    for item_id,choice in latest.items():
        e=history_latest[item_id];it=e['item'];scope=it['scope'];entry={'original_item_id':item_id,'choice':choice,'original_item':it,'new_candidate_ids':[],'status':'unmapped','source_text_changed':False,'note_flag':''}
        if 'actual possible dates' in choice['note'].lower():entry['note_flag']='Retained value differs from printed source according to reviewer note; historical verification remains open.'
        try:
            if it['kind']=='Date comparison':
                old,new=find(scope['candidate_id']);link=new_links[new['candidate_id']]
                if link['excel_row']!=str(scope['excel_row']):raise ValueError('Workbook link changed or is no longer accepted.')
                entry['new_candidate_ids']=[new['candidate_id']];entry['source_text_changed']=old['raw_text']!=new['raw_text'];entry['new_extracted_value']=new.get(it['field'],'')
                if choice['action'] in ['accept_proposed','keep_current','custom']:
                    entry['status']='mapped_review_preserved'
                    if entry['source_text_changed']:entry['status']='mapped_but_source_text_changed';exceptions.append({'item_id':item_id,'reason':'Record text/boundary changed; retain old decision but inspect changed evidence before applying it.'})
                    else:covered[(new['candidate_id'],it['field'])]=entry
                else:entry['status']='pending_or_deferred'
            elif it['kind']=='OCR lot heading':
                for old_id in scope['candidate_ids']:
                    old,new=find(old_id);entry['new_candidate_ids'].append(new['candidate_id']);entry['source_text_changed']|=old['raw_text']!=new['raw_text']
                entry['status']='mapped_heading_scope_not_applied'
            elif it['kind']=='Workbook lot group':
                entry['status']='workbook_rows_preserved_not_applied'
            else:raise ValueError('Unsupported review kind.')
        except (KeyError,ValueError) as error:
            entry['status']='needs_reconciliation';entry['error']=str(error);exceptions.append({'item_id':item_id,'reason':str(error)})
        mapped.append(entry)
    queue=[];resolved_reviewed=collections.Counter()
    for row in read_csv(new_run/'date_comparison.csv'):
        key=(row['candidate_id'],row['field']);review=covered.get(key)
        if review:
            resolved_reviewed['matches_reviewed_value' if row['ocr_value']==review['choice']['value'] else 'different_from_reviewed_value']+=1
            continue
        if row['result'] not in ['different','workbook_blank','invalid_ocr_date']:continue
        prior=next((x for x in mapped if x['new_candidate_ids']==[row['candidate_id']] and x['original_item']['field']==row['field']),None)
        queue.append({**row,'review_reason':'changed_evidence' if prior else 'new_or_unreviewed_comparison','prior_review_item':prior['original_item_id'] if prior else ''})
    summary={'old_parser':old_summary['parser_version'],'new_parser':new_summary.get('parser_version'),
        'saved_decisions':len(latest),'decision_mapping_counts':dict(collections.Counter(x['status'] for x in mapped)),
        'previously_reviewed_unchanged_date_fields':len(covered),'reviewed_field_comparison':dict(resolved_reviewed),
        'new_date_queue_items':len(queue),'queue_reason_counts':dict(collections.Counter(x['review_reason'] for x in queue)),
        'note_flags':sum(bool(x['note_flag']) for x in mapped),'exceptions':exceptions,
        'applied_to_workbook':False,'applied_to_parser':False,'validation_complete':False,
        'remaining_scope':'Missing/unparsed date comparisons and unmatched records are outside this new date-conflict queue; completing it will not validate Plat A.'}
    out.mkdir(parents=True,exist_ok=True)
    (out/'mapped_reviews.json').write_text(json.dumps({'source_provenance':provenance,'new_run_source_hashes':new_summary['source_sha256'],'decisions':mapped},indent=2),encoding='utf-8')
    (out/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    headers=list(read_csv(new_run/'date_comparison.csv')[0])+['review_reason','prior_review_item']
    write_csv(out/'new_date_queue.csv',queue,headers)
    write_csv(out/'reconciliation_exceptions.csv',exceptions,['item_id','reason'])
    return summary


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('old_run',type=Path);p.add_argument('new_run',type=Path);p.add_argument('decisions',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
    try:print(json.dumps(reconcile(a.old_run,a.new_run,a.decisions,a.output),indent=2))
    except (OSError,ValueError,KeyError) as e:p.exit(1,f'Reconciliation stopped: {e}\n')
if __name__=='__main__':main()
