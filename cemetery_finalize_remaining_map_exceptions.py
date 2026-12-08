"""Save approved C957/D957 links and preserve the ambiguous Lee lot heading."""
import argparse, collections, csv, hashlib, json, shutil
from pathlib import Path
MAP_SHA='678789506dae31ccb4c14d1b4df151b605d35d7ba3bb4747d34fdb2eb08d98cf'
EXPECTED={
'C-P118-009':'6051479f3801cda9ed41a4151fc746610b3325fe3d02aab86680b6e05ef9773e',
'C-P118-010':'83069ed4d07d6f49b40b7fc265815feeb57685bb67c820dc32dc42b8ea6b75fd',
'E-P220-013':'e5f98ea6c213684fefc0fbf2044cdd73c7137e81535d13d9c93b6e5a6a33894c',
'E-P220-014':'7fa5700913dc9595281de4dec7da4aa120ea0ae39ce6c7626d7460987f160588'}
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,data):p.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
def readcsv(p):
    with p.open(encoding='utf-8-sig',newline='') as f:
        r=csv.DictReader(f);return list(r),r.fieldnames

def writecsv(p,rows,fields):
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)

def run(base,links,reference,out,linkout):
    if out.exists() or linkout.exists() or out.resolve()==linkout.resolve():
        raise ValueError('Choose two distinct, new output directories.')
    prior=load(links/'summary.json')
    if sha(base/'working_records.json')!=prior['input_sha256']['working_records']:
        raise ValueError('Working snapshot differs from the map snapshot.')
    if sha(reference)!=MAP_SHA:raise ValueError('Map reference differs from export 5.')
    records=load(base/'working_records.json');byid={r['candidate_id']:r for r in records}
    rows,fields=readcsv(links/'map_link_candidates.csv');rowbyid={r['candidate_id']:r for r in rows}
    if len(records)!=5634 or len(byid)!=5634 or len(rows)!=5584 or len(rowbyid)!=5584:
        raise ValueError('Source entry inventory differs.')
    maps,_=readcsv(reference);targets=[r for r in maps if r['map_objectid']=='6101']
    if len(targets)!=1 or targets[0]['owner_plat']!='D' or targets[0]['owner_lot']!='957':
        raise ValueError('Expected D957 target OBJECTID 6101.')
    if collections.Counter(r['association_status'] for r in rows)!=collections.Counter(
        provisional_same_plat_lot_match=5440,user_confirmed_book_E_owner_B=112,pending_map_review=32):
        raise ValueError('Prior map statuses differ.')
    approved=load(links/'approved_crosswalk.json')
    if len(approved)!=112:raise ValueError('Prior approved crosswalk count differs.')
    for cid,evidence in EXPECTED.items():
        source=byid[cid];row=rowbyid[cid]
        if source['source_evidence_sha256']!=evidence or row['association_status']!='pending_map_review':
            raise ValueError('Expected source evidence differs for '+cid)
        expected_lot='957' if cid.startswith('C-') else '1372'
        if source['working_values']['Lot']!=expected_lot or row['book_lot']!=expected_lot:
            raise ValueError('Expected prior lot differs for '+cid)
    fields=fields+['book_lot_as_printed']
    for row in rows:row['book_lot_as_printed']=row['book_lot']
    basis='User confirmed on 2026-12-05: book C957 corresponds to owner D957, OBJECTID 6101. Preserve both plat labels.'
    for cid in ('C-P118-009','C-P118-010'):
        row=rowbyid[cid]
        row.update(owner_plat='D',owner_lot='957',map_objectid='6101',
            association_status='user_confirmed_book_C_owner_D',approval_basis=basis)
        approved.append(dict(candidate_id=cid,book_plat='C',book_lot='957',lot_division=row['lot_division'],
            owner_plat='D',owner_lot='957',map_objectid=6101,association_status=row['association_status'],
            approval_basis=basis,source_evidence_sha256=EXPECTED[cid]))
    changes=[]
    for cid in ('E-P220-013','E-P220-014'):
        source=byid[cid];row=rowbyid[cid]
        change=dict(candidate_id=cid,field='Lot',previous_value='1372',new_value=None,
            previous_status=source['working_field_status'].get('Lot'),printed_lot_text='1372 or 1373',
            possible_lots=['1372','1373'],source_book='II',pdf_page=220,
            source_evidence_sha256=EXPECTED[cid],reason='Printed heading explicitly gives alternatives; neither is established.')
        source['working_values']['Lot']=None
        source['working_field_status']['Lot']='source_checked_ambiguous_heading'
        source['working_location_uncertainty']=dict(printed_lot_text='1372 or 1373',possible_lots=['1372','1373'],
            map_assignment=None,source_book='II',pdf_page=220)
        row.update(book_lot='',book_lot_as_printed='1372 or 1373',map_status='unresolved_book_lot',
            owner_plat='',owner_lot='',map_objectid='',map_objectid_suggestion='',same_plat_map_objectids='',
            other_plat_hints='',approval_basis='Book II PDF page 220 explicitly says Lot 1372 or 1373; location unresolved.')
        changes.append(change)
    pending=[r for r in rows if r['association_status']=='pending_map_review']
    counts=collections.Counter(r['association_status'] for r in rows)
    if counts!=collections.Counter(provisional_same_plat_lot_match=5440,user_confirmed_book_E_owner_B=112,
        user_confirmed_book_C_owner_D=2,pending_map_review=30):raise ValueError('Result counts differ.')
    if len({(r['book_plat'],r['book_lot_as_printed']) for r in pending})!=8:
        raise ValueError('Expected eight pending lot cases.')
    csvrows,csvfields=readcsv(base/'working_records.csv')
    if {r['candidate_id'] for r in csvrows}!=set(byid):raise ValueError('Working CSV inventory differs.')
    for r in csvrows:
        if r['candidate_id'] in ('E-P220-013','E-P220-014'):r['Lot']=''
    out.parent.mkdir(parents=True,exist_ok=True);shutil.copytree(base,out)
    save(out/'working_records.json',records);writecsv(out/'working_records.csv',csvrows,csvfields)
    save(out/'ambiguous_lot_observations.json',changes)
    worksummary=load(base/'summary.json')
    worksummary.update(map_exception_resolution_version='remaining-map-exceptions-1.0',
        ambiguous_source_locations_preserved=2,prior_working_records_sha256=sha(base/'working_records.json'))
    worksummary['assistant_value_changes']=worksummary.get('assistant_value_changes',0)+2
    save(out/'summary.json',worksummary)
    linkout.parent.mkdir(parents=True,exist_ok=True);shutil.copytree(links,linkout)
    writecsv(linkout/'map_link_candidates.csv',rows,fields)
    writecsv(linkout/'pending_map_entries.csv',pending,fields)
    save(linkout/'approved_crosswalk.json',approved)
    summary=dict(prior)
    summary.update(map_exception_resolution_version='remaining-map-exceptions-1.0',working_snapshot=str(out),
        user_confirmed_crosswalk_entries=114,user_confirmed_crosswalk_lots=27,
        user_confirmed_C_D_crosswalk_entries=2,entries_with_map_link_candidate=5554,
        pending_map_entries=30,pending_lot_cases=8,ambiguous_source_locations_preserved=2,
        working_values_changed=2,original_files_modified=False,
        note='C957/D957 links recorded for two Marcum entries. Two Lee entries retain the printed alternatives 1372 or 1373; numeric working lot is null and no polygon is assigned. Earlier approvals preserved. Other map matches remain provisional; no GIS changes.')
    # Earlier repair counts describe the prior step, retained under explicit history.
    summary['prior_working_repairs']={k:summary.pop(k) for k in ('working_lot_values_changed','working_division_values_changed','working_records_changed') if k in summary}
    summary['input_sha256']=dict(working_records=sha(out/'working_records.json'),map_reference=sha(reference),
        prior_working_records=sha(base/'working_records.json'),prior_map_summary=sha(links/'summary.json'))
    save(linkout/'summary.json',summary)
    return {k:summary[k] for k in ['working_snapshot','user_confirmed_crosswalk_entries',
        'user_confirmed_crosswalk_lots','provisional_same_plat_lot_matches','pending_map_entries',
        'pending_lot_cases','ambiguous_source_locations_preserved','original_files_modified',
        'gis_joins_changed','validation_complete']}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base',type=Path,default=Path('runs/remaining_working_003'))
    p.add_argument('--links',type=Path,default=Path('runs/remaining_map_crosswalk_002'))
    p.add_argument('--map-reference',type=Path,default=Path('reviews/remaining_quality_gis_audit_002/map_reference.csv'))
    p.add_argument('--working-output',type=Path,default=Path('runs/remaining_working_004'))
    p.add_argument('--map-output',type=Path,default=Path('runs/remaining_map_crosswalk_003'))
    a=p.parse_args()
    try:print(json.dumps(run(a.base,a.links,a.map_reference,a.working_output,a.map_output),indent=2))
    except (OSError,ValueError,KeyError) as e:p.exit(1,'Resolution stopped: '+str(e)+'\n')
if __name__=='__main__':main()
