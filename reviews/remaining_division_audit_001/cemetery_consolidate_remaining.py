"""Consolidate evidence-bound cemetery field decisions into a new working snapshot.
Run from the project root. Defaults use reviews/remaining_records_001 and write
runs/remaining_working_001. Originals and review journals are never changed.
"""
import argparse,collections,csv,hashlib,json,shutil
from pathlib import Path

FIELDS=['Plat','Lot','Site','Last Name','First Name/Initial','Middle Name/Initial',
        'Birthday','Death Day','Cause of Death','Place of Death','Burial','# Age',
        'Unit of time','double check','notes','Full name','Lot division']
ACTIONS={'confirm','correct','printed_blank','defer'}

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def load(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def save(path,obj):path.write_text(json.dumps(obj,indent=2,ensure_ascii=False),encoding='utf-8')
def csv_write(path,rows,fields):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(rows)
def original_value(record,field):
    if field=='Lot':return record['lot']
    if field=='Site':return record['site']
    if field=='Full name':return record['name_raw']
    if field=='Lot division':return record['lot_division']
    return record['fields'].get(field,{}).get('value')


def run(records_dir,decision_path,observation_path,out):
    if out.exists():raise ValueError('Output already exists; choose a new --output folder.')
    source_path=records_dir/'candidate_records.json'
    evidence=load(observation_path);journal=load(decision_path)
    if sha(source_path)!=evidence['candidate_records_sha256']:raise ValueError('Candidate snapshot does not match this audit.')
    if sha(decision_path)!=evidence['decision_file_sha256']:raise ValueError('Decision file differs from the completed file audited here. Preserve it and request a refreshed audit; do not replace it with an older file.')
    if journal.get('schema')!='remaining-field-review-1.0' or journal.get('candidate_records_sha256')!=sha(source_path):raise ValueError('Review journal does not match source records.')
    records=load(source_path);by={r['candidate_id']:r for r in records}
    if len(by)!=len(records):raise ValueError('Duplicate candidate IDs')
    for r in records:
        r['working_values']={f:original_value(r,f) for f in FIELDS}
        r['working_field_status']={f:'unreviewed_candidate' for f in FIELDS}
        r['audit_flags']=[]
    decisions=journal['decisions'];deferred=[];human_changes=0
    for key,d in decisions.items():
        cid=d['candidate_id'];field=d['field'];action=d['decision']
        if cid not in by or field not in FIELDS or key!=cid+':'+field or action not in ACTIONS:raise ValueError('Invalid review decision '+key)
        r=by[cid]
        if d['source_evidence_sha256']!=r['source_evidence_sha256'] or d['source_pdf_sha256']!=r['source_pdf_sha256']:raise ValueError('Changed source evidence '+key)
        if d['original_candidate']!=original_value(r,field):raise ValueError('Original candidate mismatch '+key)
        if action=='defer':
            deferred.append(d);r['working_field_status'][field]='human_deferred';r['audit_flags'].append('deferred:'+field);continue
        if action=='printed_blank' and d['value'] is not None:raise ValueError('Printed-blank decision has a non-null value')
        r['working_values'][field]=d['value'];r['working_field_status'][field]='human_'+action
        if d['value']!=original_value(r,field):human_changes+=1
    changes=[];conflicts=[];confirmed=0
    for observation in evidence['observations']:
        cid=observation['candidate_id'];field=observation['field'];r=by[cid];value=observation['source_value']
        if observation['source_evidence_sha256']!=r['source_evidence_sha256'] or observation['source_pdf_sha256']!=r['source_pdf_sha256']:raise ValueError('Audit evidence mismatch '+cid)
        current=r['working_values'][field]
        if current!=observation['expected_working_value']:raise ValueError('Audit value guard failed '+cid+':'+field)
        item=dict(candidate_id=cid,field=field,previous=current,source_value=value,
                  heading_id=observation.get('heading_id'),pdf_page=observation['pdf_page'],
                  name=r['working_values']['Full name'],reason=observation['reason'])
        if observation['policy']=='fill_blank_division':
            if current not in ('',None):
                if current==value:confirmed+=1;continue
                conflicts.append(item);r['audit_flags'].append('division:human_value_conflicts_with_scan');continue
        elif observation['policy']=='unreviewed_field':
            if cid+':'+field in decisions:raise ValueError('Audit attempted to replace a reviewed field '+cid+':'+field)
        else:raise ValueError('Unknown audit policy')
        r['working_values'][field]=value;r['working_field_status'][field]='assistant_source_checked'
        r.setdefault('source_checked_observations',[]).append(observation)
        if current!=value:changes.append(item)
        else:confirmed+=1
    # All original parser fields and source objects remain embedded unchanged.
    summary=dict(consolidator_version='remaining-working-1.0',candidate_entries=len(records),
        candidate_entries_excluding_appendix=sum(r['section']!='APPENDIX' for r in records),
        preserved_review_decisions=len(decisions),human_decisions_applied=len(decisions)-len(deferred),
        human_value_changes=human_changes,assistant_value_changes=len(changes),
        missing_lot_divisions_restored=sum(c['field']=='Lot division' for c in changes),
        source_checked_place_fields=sum(o['field']=='Place of Death' for o in evidence['observations'] if o['policy']=='unreviewed_field'),
        source_checked_full_names=sum(c['field']=='Full name' for c in changes),
        conflicting_nonblank_divisions_preserved=len(conflicts),deferred_fields=len(deferred),
        original_review_targets_still_unresolved=2,
        original_files_modified=False,gis_joins_changed=0,whole_records_validated=0,validation_complete=False,
        input_sha256=dict(candidate_records=sha(source_path),field_review_decisions=sha(decision_path),source_observations=sha(observation_path)),
        limitations=['This is a working snapshot, not a final validated cemetery database.',
          'Three human E divisions conflict with printed W and remain E pending resolution.',
          'The Capital Airlines group entry remains deferred; listed people are not yet separate records.',
          'Lot-division recovery covers 81 identified WOwner headings, not a visual audit of every heading in both books.',
          'The original candidate schema, names and group boundaries still have known limitations.'])
    # Exclusive folder creation prevents mixing this snapshot with earlier output.
    out.mkdir(parents=True,exist_ok=False)
    save(out/'working_records.json',records);save(out/'summary.json',summary)
    shutil.copyfile(decision_path,out/'input_field_review_decisions.json')
    shutil.copyfile(observation_path,out/'source_observations.json')
    save(out/'source_checked_changes.json',changes);save(out/'division_conflicts.json',conflicts);save(out/'deferred_fields.json',deferred)
    flat=[]
    for r in records:
        flat.append(dict(candidate_id=r['candidate_id'],book=r['book'],section=r['section'],
            **r['working_values'],pdf_pages=','.join(map(str,r['pdf_pages'])),
            entry_type=r['entry_type'],audit_flags='; '.join(r['audit_flags']),
            whole_record_validated=False))
    csv_write(out/'working_records.csv',flat,['candidate_id','book','section']+FIELDS+['pdf_pages','entry_type','audit_flags','whole_record_validated'])
    csv_write(out/'division_conflicts.csv',conflicts,['candidate_id','field','previous','source_value','heading_id','pdf_page','name','reason'])
    # Recheck immutable source files after output creation.
    if sha(source_path)!=summary['input_sha256']['candidate_records'] or sha(decision_path)!=summary['input_sha256']['field_review_decisions']:
        raise ValueError('An input changed during consolidation; preserve outputs for investigation and rerun in a new folder.')
    return summary


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--records',type=Path,default=Path('reviews/remaining_records_001/records'))
    p.add_argument('--decisions',type=Path,default=Path('reviews/remaining_records_001/field_review_decisions.json'))
    p.add_argument('--observations',type=Path,default=Path(__file__).resolve().parent/'source_observations.json')
    p.add_argument('--output',type=Path,default=Path('runs/remaining_working_001'))
    a=p.parse_args()
    try:print(json.dumps(run(a.records,a.decisions,a.observations,a.output),indent=2))
    except (OSError,ValueError,KeyError) as e:p.exit(1,'Consolidation stopped: '+str(e)+'\n')
if __name__=='__main__':main()
