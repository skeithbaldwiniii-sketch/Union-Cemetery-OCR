r"""Integrate the 20 reviewed appendix entries into new Plat A and remaining snapshots.

Run from the cemetery project root:
  .\.venv\Scripts\python.exe .\cemetery_integrate_plat_a_appendix.py
Creates runs/plat_a_appendix_001, remaining_working_008, remaining_map_crosswalk_007.
Does not edit original workbooks, prior snapshots or GIS layers.
"""
import argparse
import collections
import copy
import csv
import datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile

VERSION='plat-a-appendix-integration-1.0'
EXPECTED={'a_data': '7e689ca58862cb0fe3a7b2055c9f46fc8680635f7b88acc0889b0b33a944b9f8', 'a_registry': '2254d357b8b922e7eaf9b8a9e7a8fe2a8b3dba9063f9d679613cc59710d7dcf9', 'handoff': 'ccbc572d4c3dbbd613b66023bd4c1d4fef57aa9404840e6e12f2bb4888bbf3f9', 'remaining_projection': '0faf01230e29bedc90a4af7b62c20ae778f6865fa165729909d7c047b30702c3', 'crosswalk': {'approved_crosswalk.json': 'd205b6efeffb7fdcf0c6bc00ce6fc0df5f2db32ad8248be3725a62de3b0a281e', 'pending_map_entries.csv': 'e20f96f82e689fec769fd89da12cd124be2a47098a5ec5ed88001e211f92f5ef', 'map_link_candidates.csv': '3a1fe4cc86f70cc9a9d88098b30b7c6b8d49809808feb1952f03758d972dbab9'}}
NEW_NAMES={
    'APPENDIX-P233-001':('Della','J.','Mercer'),
    'APPENDIX-P233-002':('Gertrude','E.','Johnson'),
    'APPENDIX-P233-003':('Edgar','L.','Carter'),
    'APPENDIX-P233-007':('Helen','G.','Passapae'),
    'APPENDIX-P233-013':('Jane',None,'Herndon'),
}


def load(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def save(p,d):Path(p).write_text(json.dumps(d,indent=2,ensure_ascii=False),encoding='utf-8')
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1048576),b''):h.update(b)
    return h.hexdigest()
def canonical(d):return hashlib.sha256(json.dumps(d,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def projection(d):
    # Redundant journal file hashes can change when an earlier GUI saves its cursor.
    # All decisions, values, source-evidence hashes and other metadata remain checked.
    if isinstance(d,dict):return {k:projection(v) for k,v in d.items() if k!='journal_sha256'}
    if isinstance(d,list):return [projection(v) for v in d]
    return d
def norm(s):return re.sub(r'[^a-z0-9]','',str(s or '').lower())
def person_name(p):return p.get('full_name') or ' '.join(str(p['selected'].get(f) or '') for f in ('First Name/Initial','Middle Name/Initial','Last Name')).strip()
def readcsv(p):
    with Path(p).open(encoding='utf-8-sig',newline='') as f:
        r=csv.DictReader(f);return list(r),list(r.fieldnames)
def writecsv(p,rows,fields):
    with Path(p).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(rows)
def inventory(p):return {str(x.relative_to(p)):sha(x) for x in sorted(p.rglob('*')) if x.is_file()}


def integrate(data,main_registry,handoff):
    data=copy.deepcopy(data)
    original=copy.deepcopy(data)
    people=data['people']
    if len(people)!=3456 or len(main_registry)!=3325:
        raise ValueError('Unexpected current Plat A inventory.')
    byrow={(p['sheet'],p['excel_row']):p for p in people}
    bysource=collections.defaultdict(list)
    for a in main_registry:bysource[a['source_candidate_id']].append(a)
    if len(byrow)!=3456 or len({p['record_id'] for p in people})!=3456:
        raise ValueError('Duplicate workbook row or record IDs.')
    if len(handoff)!=20 or {x['appendix_id'] for x in handoff if not x['target_id']}!=set(NEW_NAMES):
        raise ValueError('Appendix handoff inventory differs.')
    old_names={norm(person_name(p)) for p in people}
    changes=[];conflicts=[];associations=[];new_ids=[];receipts=[]
    def select(p,f,value,source,reason):
        old=p['selected'].get(f)
        if old==value:return
        changes.append(dict(record_id=p['record_id'],appendix_id=source['appendix_id'],field=f,
            previous_value=old,value=value,reason=reason))
        p['selected'][f]=value
        p.setdefault('appendix_field_reviews',{})[f]=dict(value=value,appendix_id=source['appendix_id'],
            basis=reason,source_evidence_sha256=source['appendix_source_evidence_sha256'])
        if f in ('Birthday','Death Day','Burial'):
            if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):
                raise ValueError('New appendix date is not an explicit day: '+str(value))
            datetime.date.fromisoformat(value)
            p.setdefault('normalized_dates',{})[f]=dict(value=value,precision='day',status='valid',
                source='reviewed_appendix',appendix_id=source['appendix_id'])
    for x in handoff:
        cid=x['appendix_id'];v=x['appendix_values']
        if x['plat']!='A' or v['Plat']!='A':raise ValueError('Unexpected appendix plat.')
        if x['target_id']:
            candidates=bysource[x['target_id']]
            if len(candidates)!=1:raise ValueError('Main-book source does not identify a unique workbook record: '+x['target_id'])
            a=candidates[0];p=byrow[(a['sheet'],a['excel_row'])]
            if str(p['selected']['Plat'])!='A' or float(p['selected']['Lot'])!=float(v['Lot']) or str(p['selected']['Site'])!=str(v['Site']):
                raise ValueError('Reviewed person link differs from current workbook location: '+cid)
            prior_name=person_name(p)
            if norm(prior_name)!=norm(v['Full name']):
                if cid!='APPENDIX-P233-006':raise ValueError('Unexamined name difference: '+cid)
                p.setdefault('appendix_name_aliases',[]).append(dict(value=prior_name,basis='Prior Book I / workbook name',appendix_id=cid))
                select(p,'Last Name','Petrykanyn',x,'confirmed_appendix_name')
                select(p,'Middle Name/Initial',None,x,'confirmed_appendix_name')
            p['full_name']=v['Full name']
            for f in ('Birthday','Death Day','Burial','Place of Death','Cause of Death','# Age','Unit of time','notes'):
                value=v.get(f);old=p['selected'].get(f)
                if value in (None,''):continue
                if old in (None,''):
                    select(p,f,value,x,'fill_missing_from_later_source')
                elif old!=value:
                    conflicts.append(dict(record_id=p['record_id'],appendix_id=cid,field=f,
                        existing_working_value=old,appendix_value=value,
                        disposition='both_source_assertions_retained; prior_working_value_preserved'))
            division=v.get('Lot division') or a.get('lot_division') or None
            if division and not p['selected'].get('Lot division'):
                select(p,'Lot division',division,x,'confirmed_source_division')
            elif division and p['selected'].get('Lot division')!=division:
                raise ValueError('Unexpected lot division disagreement: '+cid)
            classification='existing_person_supplement'
        else:
            if norm(v['Full name']) in old_names:
                raise ValueError('An additional entry already has a matching named working record: '+cid)
            first,middle,last=NEW_NAMES[cid]
            record_id='appendix-A-'+cid.removeprefix('APPENDIX-')
            if any(p['record_id']==record_id for p in people):raise ValueError('Appendix person ID already exists.')
            selected={k:None for k in original['people'][0]['selected']}
            selected.update({k:value for k,value in v.items() if k not in ('Full name',)})
            selected.update({'Plat':'A','Lot':float(v['Lot']) if '.' in str(v['Lot']) else int(v['Lot']),
                'Site':int(v['Site']),'Last Name':last,'First Name/Initial':first,'Middle Name/Initial':middle})
            p=dict(record_id=record_id,excel_row=None,sheet=None,original={},original_types={},selected=selected,
                reviews={},record_status='targeted_appendix_reviewed',whole_record_validated=False,
                full_name=v['Full name'],normalized_dates={},source_origin='Book II appendix; no original workbook row',
                gis_lot_key='A-'+str(v['Lot']),gis_join_applied=False)
            for f in ('Birthday','Death Day','Burial'):
                value=selected.get(f)
                if value:
                    datetime.date.fromisoformat(value)
                    p['normalized_dates'][f]=dict(value=value,precision='day',status='valid',source='reviewed_appendix',appendix_id=cid)
            people.append(p);old_names.add(norm(v['Full name']));new_ids.append(record_id)
            classification='additional_appendix_burial'
        p.setdefault('appendix_source_assertions',[]).append(copy.deepcopy(x))
        association=dict(appendix_id=cid,record_id=p['record_id'],main_book_source_id=x['target_id'],
            excel_row=p['excel_row'],sheet=p['sheet'],classification=classification,
            source_book='II',pdf_page=x['appendix_pdf_page'],source_evidence_sha256=x['appendix_source_evidence_sha256'],
            identity_basis='completed appendix review and explicit chat clarifications',gis_join_applied=False,
            whole_record_validated=False)
        associations.append(association)
        receipt=copy.deepcopy(x)
        receipt.update(plat_a_registry_applied=True,plat_a_working_snapshot='runs/plat_a_appendix_001',
            plat_a_record_id=p['record_id'],integration='applied_to_new_plat_a_working_snapshot; original_workbook_unchanged')
        receipts.append(receipt)
    if len(people)!=3461 or len(new_ids)!=5 or len(associations)!=20:
        raise ValueError('Unexpected integrated record inventory.')
    # Prior review decisions, originals, associations and unrelated selections must not change.
    current={p['record_id']:p for p in people};allowed={'selected','normalized_dates'}
    modified={x['record_id'] for x in changes}
    targets={x['record_id'] for x in associations if x['main_book_source_id']}
    for old in original['people']:
        now=current[old['record_id']]
        for key,value in old.items():
            if key not in allowed and now.get(key)!=value:raise ValueError('Prior record evidence/review changed: '+old['record_id']+':'+key)
        if old['record_id'] not in targets and now!=old:raise ValueError('Unrelated record changed.')
    for key,value in original.items():
        if key not in ('people','summary') and data[key]!=value:raise ValueError('Prior review history changed: '+key)
    data['appendix_associations']=associations
    data['appendix_source_conflicts']=conflicts
    data['appendix_integration_version']=VERSION
    return data,changes,conflicts,associations,receipts,new_ids


def run(project,check_only=False):
    project=Path(project).resolve()
    abase=project/'runs/reviewed_fields_014';rbase=project/'runs/remaining_working_007';mbase=project/'runs/remaining_map_crosswalk_006'
    aout=project/'runs/plat_a_appendix_001';rout=project/'runs/remaining_working_008';mout=project/'runs/remaining_map_crosswalk_007'
    if any(p.exists() for p in (aout,rout,mout)):
        raise ValueError('A destination snapshot already exists. Existing snapshots will not be overwritten.')
    inputs={abase/'working/working_data.json':EXPECTED['a_data'],abase/'working/association_registry.json':EXPECTED['a_registry'],
            rbase/'plat_a_appendix_handoff.json':EXPECTED['handoff']}
    for p,fingerprint in inputs.items():
        if sha(p)!=fingerprint:raise ValueError('Current input differs from the supplied context: '+str(p))
    for name,fingerprint in EXPECTED['crosswalk'].items():
        if sha(mbase/name)!=fingerprint:raise ValueError('Map decision input differs: '+name)
    remaining=load(rbase/'working_records.json')
    if canonical(projection(remaining))!=EXPECTED['remaining_projection']:
        raise ValueError('Remaining working 007 record contents differ from the completed appendix merge.')
    # Refuse an unexamined later field checkpoint rather than using an older one.
    for p in (project/'runs').glob('reviewed_fields_*'):
        match=re.fullmatch(r'reviewed_fields_(\d+)',p.name)
        if match and int(match[1])>14 and (p/'working/working_data.json').is_file():
            raise ValueError('A later Plat A field snapshot exists: '+str(p)+'. Request an updated integration.')
    frozen={p:inventory(p) for p in (abase,rbase,mbase)}
    def unchanged():
        for p,manifest in frozen.items():
            if inventory(p)!=manifest:raise ValueError('An input snapshot changed during integration: '+str(p))
    data=load(abase/'working/working_data.json');main_registry=load(abase/'working/association_registry.json');handoff=load(rbase/'plat_a_appendix_handoff.json')
    data,changes,conflicts,associations,receipts,new_ids=integrate(data,main_registry,handoff)
    receipt_by={x['appendix_id']:x for x in receipts}
    reconciliation=load(rbase/'appendix_reconciliation.json')
    for i,x in enumerate(reconciliation):
        if x['plat']=='A':reconciliation[i]=copy.deepcopy(receipt_by[x['appendix_id']])
    if len(reconciliation)!=50 or sum(bool(x.get('plat_a_registry_applied')) for x in reconciliation)!=20:
        raise ValueError('Integrated appendix receipt inventory differs.')
    for r in remaining:
        if r['candidate_id'] in receipt_by:
            r['appendix_review']=copy.deepcopy(receipt_by[r['candidate_id']])
            if not receipt_by[r['candidate_id']]['target_id']:
                r['working_entry_type']='appendix_plat_a_integrated_source_entry'
    result=dict(integration_version=VERSION,plat_a_snapshot='runs/plat_a_appendix_001',
        remaining_working_snapshot='runs/remaining_working_008',map_crosswalk_snapshot='runs/remaining_map_crosswalk_007',
        plat_a_appendix_entries_integrated=20,existing_people_supplemented=15,additional_people=5,
        original_workbook_rows_preserved=3456,plat_a_working_people=3461,main_book_associations_preserved=3325,
        supplemental_appendix_associations=20,working_field_value_changes=len(changes),
        missing_fields_filled=sum(x['reason']=='fill_missing_from_later_source' for x in changes),
        nonblank_source_conflicts_retained=len(conflicts),
        jane_herndon_added_separately=True,helen_passapae_added_separately=True,
        earlier_unknown_and_charles_passapae_records_preserved=True,original_files_modified=False,
        approved_crosswalk_entries_preserved=114,existing_pending_map_entries_preserved=40,
        new_plat_b_burials_awaiting_map_review=8,new_plat_a_burials_awaiting_map_review=5,
        gis_joins_changed=0,whole_records_validated=0,targeted_appendix_integration_complete=True,validation_complete=False)
    if check_only:
        unchanged();return dict(result,check_only=True)
    stage=Path(tempfile.mkdtemp(prefix='plat_a_appendix_stage_',dir=project/'runs'));published=[]
    try:
        astage,rstage,mstage=stage/'plat_a',stage/'remaining',stage/'crosswalk'
        shutil.copytree(abase,astage);shutil.copytree(rbase,rstage);shutil.copytree(mbase,mstage)
        # Copied earlier reports are retained as history, not presented as current diagnostics.
        history=astage/'prior_snapshot_diagnostics/appendix_integration_001';history.mkdir(parents=True)
        for p in list(astage.iterdir()):
            if p.name not in ('working','prior_snapshot_diagnostics'):p.rename(history/p.name)
        old_working=history/'working';old_working.mkdir()
        for p in list((astage/'working').iterdir()):
            if p.name not in ('working_data.json','association_registry.json','working_ocr.json','fresh_source_entries.json'):
                p.rename(old_working/p.name)
        data['prior_summary_before_appendix']=copy.deepcopy(data['summary'])
        data['summary']=dict(result,working_people=3461,workbook_rows=3456,source_workbook_rows=3456,
            source_workbook_sha256=data['prior_summary_before_appendix']['source_workbook_sha256'],
            original_workbook_modified=False,legacy_diagnostics_recomputed=False)
        save(astage/'working/working_data.json',data)
        save(astage/'working/appendix_association_registry.json',associations)
        save(astage/'working/appendix_value_changes.json',changes)
        save(astage/'working/appendix_source_conflicts.json',conflicts)
        save(astage/'working/input_appendix_handoff.json',handoff)
        save(astage/'working/appendix_integration_receipts.json',receipts)
        save(astage/'summary.json',result)
        fields=list(dict.fromkeys(['record_id','excel_row','sheet','source_origin','Full name']+
                                 [f for p in data['people'] for f in p['selected']]))
        rows=[]
        for p in data['people']:
            row={k:p.get(k) for k in ('record_id','excel_row','sheet','source_origin')}
            row.update(p['selected']);row['Full name']=person_name(p);rows.append(row)
        writecsv(astage/'working/plat_a_working_people.csv',rows,fields)
        writecsv(astage/'working/appendix_additional_people.csv',[r for r in rows if r['record_id'] in new_ids],fields)
        # Main-book association objects remain in their original 1-source-per-row registry.
        if sha(astage/'working/association_registry.json')!=EXPECTED['a_registry']:
            raise ValueError('Prior main-book registry changed.')
        save(rstage/'working_records.json',remaining)
        allrows,allcols=readcsv(rbase/'working_records.csv')
        for f in ('plat_a_registry_applied','plat_a_record_id'):
            if f not in allcols:allcols.append(f)
        remaining_by={r['candidate_id']:r for r in remaining}
        for row in allrows:
            cid=row['candidate_id']
            if cid in receipt_by:
                row['plat_a_registry_applied']=True
                row['plat_a_record_id']=receipt_by[cid]['plat_a_record_id']
                row['working_entry_type']=remaining_by[cid]['working_entry_type']
        writecsv(rstage/'working_records.csv',allrows,allcols)
        save(rstage/'appendix_reconciliation.json',reconciliation)
        save(rstage/'plat_a_appendix_handoff.json',receipts)
        save(rstage/'plat_a_appendix_integration_receipt.json',result)
        old_remaining=rstage/'prior_snapshot_diagnostics/plat_a_appendix_integration_001';old_remaining.mkdir(parents=True)
        for filename in ('appendix_human_review_report.md','Plat_A_Context_For_Appendix_001.zip'):
            if (rstage/filename).is_file():(rstage/filename).rename(old_remaining/filename)
        # Update CSV views that previously described the pending handoff.
        for filename,entries in [('appendix_reconciliation.csv',reconciliation),('plat_a_appendix_handoff.csv',receipts)]:
            rows,cols=readcsv(rbase/filename);byid={x['appendix_id']:x for x in entries}
            for column in ('plat_a_registry_applied','plat_a_record_id','plat_a_working_snapshot'):
                if column not in cols:cols.append(column)
            for row in rows:
                x=byid[row['appendix_id']]
                if x['plat']=='A':
                    for f in ('integration','plat_a_registry_applied','plat_a_record_id','plat_a_working_snapshot'):row[f]=x[f]
            writecsv(rstage/filename,rows,cols)
        oldsummary=load(rbase/'summary.json');oldsummary.update(plat_a_appendix_integration=result,
            plat_a_appendix_handoff_pending=False,whole_records_validated=0,validation_complete=False)
        save(rstage/'summary.json',oldsummary)
        ms=load(mbase/'summary.json');ms.update(working_snapshot='runs/remaining_working_008',
            plat_a_working_snapshot='runs/plat_a_appendix_001',new_plat_a_appendix_people_unmapped=5,
            gis_joins_changed=0,validation_complete=False)
        ms.setdefault('input_sha256',{})['working_records']=sha(rstage/'working_records.json')
        save(mstage/'summary.json',ms)
        save(mstage/'plat_a_appendix_people_not_yet_mapped.json',[a for a in associations if not a['main_book_source_id']])
        save(rstage/'plat_a_appendix_integration_summary.json',result)
        report=['# Plat A appendix integration','',
            'Base: reviewed_fields_014, verified through the supplied context and 14-step field-review lineage.',
            '15 existing people receive appendix evidence and missing fields. Five additional people have stable appendix record IDs and no invented Excel row numbers. All 3456 original workbook rows and all prior review history remain intact.',
            'Patricia Petrykanyn uses the confirmed appendix name; the earlier Patricia Petry Kanym spelling remains an alias and source assertion. Mable Kane retains her earlier recorded birthday because the appendix does not print one.',
            'Leona M. Stevens is printed 1940-07-06 in Book I and 1910-07-06 in the appendix. Both assertions are retained; the prior working date is unchanged. This is a source conflict, not an unreviewed OCR reading.',
            'Jane Herndon is a new entry. The Unknown rows at sites 10 and 12 remain untouched. Helen G. Passapae is added without overwriting Charles Odell Passapae at the same site.',
            'The original 3325 main-book associations are kept byte-for-byte. Twenty appendix associations are stored separately so later-source supplements do not violate the legacy main-book registry assumptions.',
            'Use working/working_data.json or working/plat_a_working_people.csv in plat_a_appendix_001 for current Plat A people. New people have no source-workbook row and must not be assigned artificial worksheet row numbers. Earlier copied reports are in prior_snapshot_diagnostics and are not recomputed claims about the updated data.',
            'The remaining leg now records all 20 handoffs as applied. Its burial export continues to exclude Plat A appendix assertions because those people now live in the Plat A snapshot, preventing double counting. All B/C/D/E working values and source evidence remain unchanged from 007.',
            'No original workbook, prior snapshot or GIS layer is modified. All 114 crosswalk approvals and 40 existing external exceptions are preserved; the 8 new B and 5 new A burial entries have no new GIS assignment. Whole-record and spatial validation remain incomplete.',
            '', '```json',json.dumps(result,indent=2),'```','']
        (astage/'README.md').write_text('\n'.join(report),encoding='utf-8')
        (rstage/'plat_a_appendix_integration_report.md').write_text('\n'.join(report),encoding='utf-8')
        for filename in ('approved_crosswalk.json','pending_map_entries.csv','map_link_candidates.csv'):
            if sha(mstage/filename)!=sha(mbase/filename):raise ValueError('Existing crosswalk content changed.')
        if sha(rstage/'burial_related_working_records.csv')!=sha(rbase/'burial_related_working_records.csv'):
            raise ValueError('Remaining-leg burial export changed.')
        unchanged()
        if any(p.exists() for p in (aout,rout,mout)):raise ValueError('A destination appeared while staging; it will not be overwritten.')
        for src,dst in ((astage,aout),(rstage,rout),(mstage,mout)):
            src.rename(dst);published.append(str(dst))
    except Exception as exc:
        if published:raise RuntimeError('Stopped after publishing '+', '.join(published)+'. Preserve these snapshots. '+str(exc)) from exc
        raise
    finally:shutil.rmtree(stage,ignore_errors=True)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--project-root',type=Path,default=Path.cwd())
    p.add_argument('--check',action='store_true')
    a=p.parse_args()
    try:print(json.dumps(run(a.project_root,a.check),indent=2))
    except (OSError,ValueError,KeyError,RuntimeError) as exc:p.exit(1,'Plat A integration stopped: '+str(exc)+'\n')


if __name__=='__main__':main()
