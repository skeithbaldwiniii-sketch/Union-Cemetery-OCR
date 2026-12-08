"""Apply scan-checked lot heading repairs into new working and map snapshots."""
import argparse, collections, csv, hashlib, json, shutil
from pathlib import Path
REPAIRS = [{'candidate_id': 'B-P237-013', 'book': 'I', 'plat': 'B', 'old_lot': '55', 'new_lot': '555', 'old_division': 'S', 'new_division': 'E', 'source_evidence_sha256': '2b3c9bd1363b5fb88f5f2b0793edbc1d333b82e419ac2ab135a39e58d0c3371a', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [237], 'evidence': 'Printed heading 555 E; Manly Rusk Heirs.'}, {'candidate_id': 'B-P237-014', 'book': 'I', 'plat': 'B', 'old_lot': '55', 'new_lot': '555', 'old_division': 'S', 'new_division': 'E', 'source_evidence_sha256': 'e8a4c76564873aa3f6a9cdc2b5c34cb6de62664af2410cccf44953bbc9d1fa79', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [237], 'evidence': 'Printed heading 555 E; Manly Rusk Heirs.'}, {'candidate_id': 'B-P237-015', 'book': 'I', 'plat': 'B', 'old_lot': '55', 'new_lot': '555', 'old_division': 'S', 'new_division': 'E', 'source_evidence_sha256': 'd54d62e302973cd983ecdcdbfb3315cc516856520d0459b641c43f82634e2f1f', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [237], 'evidence': 'Printed heading 555 E; Manly Rusk Heirs.'}, {'candidate_id': 'B-P237-016', 'book': 'I', 'plat': 'B', 'old_lot': '55', 'new_lot': '555', 'old_division': 'S', 'new_division': 'E', 'source_evidence_sha256': 'cdc8747cb7d5347f0d4417d52a2c250663de77dec778a56884b2a1bebc5e78c4', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [237], 'evidence': 'Printed heading 555 E; Manly Rusk Heirs.'}, {'candidate_id': 'B-P237-017', 'book': 'I', 'plat': 'B', 'old_lot': '55', 'new_lot': '555', 'old_division': 'S', 'new_division': 'E', 'source_evidence_sha256': '9b2b17061122d05d1e71d6aaf99fb4b5f6411b10f64a3c61ed31776149b161e9', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [237], 'evidence': 'Printed heading 555 E; Manly Rusk Heirs.'}, {'candidate_id': 'B-P237-018', 'book': 'I', 'plat': 'B', 'old_lot': '55', 'new_lot': '555', 'old_division': 'S', 'new_division': 'E', 'source_evidence_sha256': '82db85e3dbad7b47f90fe67e6beddc31dea488ee2d2734d4841fcd5c4138d1f9', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [237], 'evidence': 'Printed heading 555 E; Manly Rusk Heirs.'}, {'candidate_id': 'B-P238-018', 'book': 'I', 'plat': 'B', 'old_lot': '357', 'new_lot': '557', 'old_division': '', 'new_division': '', 'source_evidence_sha256': '105d2b93cbd736a8e984a1e134d06a44e4b4cb6221ec0df8264e54893bddefd2', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [238, 239], 'evidence': 'Printed heading 557 on page 238; continuation on page 239 ends before heading 558.'}, {'candidate_id': 'B-P238-019', 'book': 'I', 'plat': 'B', 'old_lot': '357', 'new_lot': '557', 'old_division': '', 'new_division': '', 'source_evidence_sha256': '0f3c0c5f6dc7699ecc93aeeac1d48ae5e45264966ffd3484c0cacb0ed3f0f686', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [238, 239], 'evidence': 'Printed heading 557 on page 238; continuation on page 239 ends before heading 558.'}, {'candidate_id': 'B-P238-020', 'book': 'I', 'plat': 'B', 'old_lot': '357', 'new_lot': '557', 'old_division': '', 'new_division': '', 'source_evidence_sha256': 'f516eaaf2b709500fba4ac8b7cafc82f67be958260202ef325d23284a35578da', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [238, 239], 'evidence': 'Printed heading 557 on page 238; continuation on page 239 ends before heading 558.'}, {'candidate_id': 'B-P239-001', 'book': 'I', 'plat': 'B', 'old_lot': '357', 'new_lot': '557', 'old_division': '', 'new_division': '', 'source_evidence_sha256': 'ae0ca8e04bf3d0b8a0ffee7d349cfe0eccc5bce58eeeb2e5559defdc6193e1af', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [238, 239], 'evidence': 'Printed heading 557 on page 238; continuation on page 239 ends before heading 558.'}, {'candidate_id': 'B-P239-002', 'book': 'I', 'plat': 'B', 'old_lot': '357', 'new_lot': '557', 'old_division': None, 'new_division': None, 'source_evidence_sha256': 'bfb84ac3cee1d37a7879b369600fb55bd55ac6eb8e42e34202c46ea637ede5b4', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [238, 239], 'evidence': 'Printed heading 557 on page 238; continuation on page 239 ends before heading 558.'}, {'candidate_id': 'B-P239-003', 'book': 'I', 'plat': 'B', 'old_lot': '357', 'new_lot': '557', 'old_division': '', 'new_division': '', 'source_evidence_sha256': '4433d7a6094eb15a3ae7491b949a308bf54288c6dcee379653f0bef6cf465e0a', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [238, 239], 'evidence': 'Printed heading 557 on page 238; continuation on page 239 ends before heading 558.'}, {'candidate_id': 'B-P247-013', 'book': 'I', 'plat': 'B', 'old_lot': '375', 'new_lot': '575', 'old_division': 'W', 'new_division': 'W', 'source_evidence_sha256': '2fea8eabff9836a5188c0ef6f89b55f1adbf2ebc9f9ad0d4be9d0da5e8d3b222', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [247], 'evidence': 'Printed heading 575 W; E.J. Warren.'}, {'candidate_id': 'B-P247-014', 'book': 'I', 'plat': 'B', 'old_lot': '375', 'new_lot': '575', 'old_division': 'W', 'new_division': 'W', 'source_evidence_sha256': '275b8b2af35e14456ad543c43e035f991f31ec435e407c76425fe3aa1f21189f', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [247], 'evidence': 'Printed heading 575 W; E.J. Warren.'}, {'candidate_id': 'B-P247-015', 'book': 'I', 'plat': 'B', 'old_lot': '375', 'new_lot': '575', 'old_division': 'W', 'new_division': 'W', 'source_evidence_sha256': '80fd687b568c299be36bde2296f80201d1c0607afb4378acea358b404e597fba', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [247], 'evidence': 'Printed heading 575 W; E.J. Warren.'}, {'candidate_id': 'B-P247-016', 'book': 'I', 'plat': 'B', 'old_lot': '375', 'new_lot': '575', 'old_division': 'W', 'new_division': 'W', 'source_evidence_sha256': '944e4707d748b6ba24491ca67f52b5fc643c2d1d20d03b0fa3cf8f25f2103317', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [247], 'evidence': 'Printed heading 575 W; E.J. Warren.'}, {'candidate_id': 'B-P247-017', 'book': 'I', 'plat': 'B', 'old_lot': '375', 'new_lot': '575', 'old_division': 'W', 'new_division': 'W', 'source_evidence_sha256': 'ccd2b53ed2b8e23e3283cd2d135540f1467332c2c19d3b886f14d69087a322b7', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [247], 'evidence': 'Printed heading 575 W; E.J. Warren.'}, {'candidate_id': 'B-P279-014', 'book': 'I', 'plat': 'B', 'old_lot': '6414', 'new_lot': '641', 'old_division': '', 'new_division': '', 'source_evidence_sha256': '0f9f1e485a32ce2e1c7c83965bb5c130be651a7c5b35a14eaa4f05cd9a7451cd', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [279], 'evidence': 'Printed heading 641; Estate of J.B. McCabe.'}, {'candidate_id': 'B-P279-015', 'book': 'I', 'plat': 'B', 'old_lot': '6414', 'new_lot': '641', 'old_division': '', 'new_division': '', 'source_evidence_sha256': '5788db5d9f834024a1c845b6c7e717a39f89b6e18ea307d5d8dbc83befe03bce', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [279], 'evidence': 'Printed heading 641; Estate of J.B. McCabe.'}, {'candidate_id': 'B-P279-016', 'book': 'I', 'plat': 'B', 'old_lot': '6414', 'new_lot': '641', 'old_division': '', 'new_division': '', 'source_evidence_sha256': '1bf810d940b4e40f6faac3d550e32d04359d333880c0587b1a4802f91c9bc69c', 'source_pdf_sha256': '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de', 'visually_checked_pdf_pages': [279], 'evidence': 'Printed heading 641; Estate of J.B. McCabe.'}, {'candidate_id': 'E-P173-003', 'book': 'II', 'plat': 'E', 'old_lot': '11483', 'new_lot': '1148', 'old_division': 'W', 'new_division': 'W', 'source_evidence_sha256': 'f339d390346071bca1e6d4c342f5e3a8c4f7feb07066693d446c8e67ab975ad1', 'source_pdf_sha256': '37ab08c0fe6e213b9a241f5ca351966ddf4266787e77b4f049c75e5811a04640', 'visually_checked_pdf_pages': [173], 'evidence': 'Printed heading 1148 W; Miscellaneous.'}, {'candidate_id': 'C-P060-003', 'book': 'II', 'plat': 'C', 'old_lot': None, 'new_lot': '784', 'old_division': '', 'new_division': '', 'source_evidence_sha256': '250702c739f31bc8a346c2778b5a62e9cdcb49924523d57c85b99107b06cf1d4', 'source_pdf_sha256': '37ab08c0fe6e213b9a241f5ca351966ddf4266787e77b4f049c75e5811a04640', 'visually_checked_pdf_pages': [59, 60], 'evidence': 'Printed heading 784 on page 59; continued on page 60 before heading 785 E.'}]
MAP_SHA = '678789506dae31ccb4c14d1b4df151b605d35d7ba3bb4747d34fdb2eb08d98cf'
def load(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,data): p.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
def read_csv(p):
    with p.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f); return list(reader), reader.fieldnames

def write_csv(p,rows,fields):
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields); writer.writeheader(); writer.writerows(rows)

def run(base,links,reference,working_out,map_out):
    if working_out.resolve()==map_out.resolve() or working_out.exists() or map_out.exists():
        raise ValueError('Output paths must be distinct new directories.')
    previous=load(links/'summary.json')
    if sha(base/'working_records.json')!=previous['input_sha256']['working_records']:
        raise ValueError('Source working snapshot differs from the crosswalk input.')
    if sha(reference)!=MAP_SHA: raise ValueError('Expected map reference 002.')
    records=load(base/'working_records.json'); byid={r['candidate_id']:r for r in records}
    if len(records)!=5634 or len(byid)!=5634: raise ValueError('Source inventory differs.')
    targets=read_csv(reference)[0]; target_index=collections.defaultdict(list)
    for t in targets: target_index[t['owner_plat'],t['owner_lot']].append(t)
    rows,fields=read_csv(links/'map_link_candidates.csv'); rowbyid={r['candidate_id']:r for r in rows}
    if len(rows)!=5584 or len(rowbyid)!=5584: raise ValueError('Map candidate inventory differs.')
    applied=[]
    for repair in REPAIRS:
        r=byid[repair['candidate_id']]; v=r['working_values']; row=rowbyid[r['candidate_id']]
        if (r['section']!=repair['plat'] or r['source_evidence_sha256']!=repair['source_evidence_sha256']
            or r['source_pdf_sha256']!=repair['source_pdf_sha256'] or v['Lot']!=repair['old_lot']
            or v['Lot division']!=repair['old_division'] or row['association_status']!='pending_map_review'):
            raise ValueError('Repair guard differs for '+r['candidate_id'])
        matches=target_index[repair['plat'],repair['new_lot']]
        if len(matches)!=1: raise ValueError('Corrected location lacks a unique map match.')
        target=matches[0]
        change=dict(repair,previous_lot_status=r['working_field_status'].get('Lot'),
                    previous_division_status=r['working_field_status'].get('Lot division'))
        v['Lot']=repair['new_lot']; r['working_field_status']['Lot']='source_checked_heading_repair'
        if repair['old_division']!=repair['new_division']:
            v['Lot division']=repair['new_division']
            r['working_field_status']['Lot division']='source_checked_heading_repair'
        r.setdefault('source_checked_heading_repairs',[]).append(change)
        row.update(book_lot=v['Lot'],lot_division=v['Lot division'],map_status='unique_same_book_plat_and_lot',
                   map_objectid_suggestion=target['map_objectid'],same_plat_map_objectids=target['map_objectid'],
                   other_plat_hints='',owner_plat=target['owner_plat'],owner_lot=target['owner_lot'],
                   map_objectid=target['map_objectid'],association_status='provisional_same_plat_lot_match',
                   approval_basis='Source heading visually checked; polygon match remains an attribute-based suggestion.')
        applied.append(change)
    counts=collections.Counter(r['association_status'] for r in rows)
    if counts!=collections.Counter(provisional_same_plat_lot_match=5440,user_confirmed_book_E_owner_B=112,pending_map_review=32):
        raise ValueError('Unexpected resulting map counts.')
    csv_rows,csv_fields=read_csv(base/'working_records.csv'); csv_byid={r['candidate_id']:r for r in csv_rows}
    if set(csv_byid)!=set(byid): raise ValueError('Working CSV inventory differs.')
    for x in REPAIRS:
        csv_byid[x['candidate_id']]['Lot']=x['new_lot']
        csv_byid[x['candidate_id']]['Lot division']=x['new_division']
    working_out.parent.mkdir(parents=True,exist_ok=True)
    shutil.copytree(base,working_out)
    dump(working_out/'working_records.json',records)
    write_csv(working_out/'working_records.csv',csv_rows,csv_fields)
    dump(working_out/'lot_heading_repairs.json',applied)
    snapshot=load(base/'summary.json')
    snapshot.update(lot_heading_repair_version='remaining-lot-headings-1.0',
                    lot_heading_repair_base=str(base),lot_number_repairs=22,lot_division_repairs=6,
                    prior_working_records_sha256=sha(base/'working_records.json'))
    snapshot['assistant_value_changes']=snapshot.get('assistant_value_changes',0)+28
    dump(working_out/'summary.json',snapshot)
    map_out.parent.mkdir(parents=True,exist_ok=True)
    shutil.copytree(links,map_out)
    write_csv(map_out/'map_link_candidates.csv',rows,fields)
    pending=[r for r in rows if r['association_status']=='pending_map_review']
    write_csv(map_out/'pending_map_entries.csv',pending,fields)
    updated=dict(previous)
    updated.update(lot_heading_repair_version='remaining-lot-headings-1.0',
                   working_snapshot=str(working_out),provisional_same_plat_lot_matches=5440,
                   entries_with_map_link_candidate=5552,pending_map_entries=32,pending_lot_cases=9,
                   working_values_changed=28,working_lot_values_changed=22,working_division_values_changed=6,
                   working_records_changed=22,original_files_modified=False,
                   note='22 lot values and six E divisions restored from visually checked headings. Prior reviews and raw source records retained. 112 approved E/B links preserved; other map matches remain provisional. E1313 remains pending.')
    updated['input_sha256']=dict(working_records=sha(working_out/'working_records.json'),map_reference=sha(reference),
                                prior_map_summary=sha(links/'summary.json'),prior_working_records=sha(base/'working_records.json'))
    dump(map_out/'summary.json',updated)
    return {k:updated[k] for k in ['working_snapshot','working_records_changed','working_lot_values_changed',
        'working_division_values_changed','user_confirmed_crosswalk_entries','provisional_same_plat_lot_matches',
        'pending_map_entries','pending_lot_cases','original_files_modified','gis_joins_changed','validation_complete']}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base',type=Path,default=Path('runs/remaining_working_002'))
    p.add_argument('--links',type=Path,default=Path('runs/remaining_map_crosswalk_001'))
    p.add_argument('--map-reference',type=Path,default=Path('reviews/remaining_quality_gis_audit_002/map_reference.csv'))
    p.add_argument('--working-output',type=Path,default=Path('runs/remaining_working_003'))
    p.add_argument('--map-output',type=Path,default=Path('runs/remaining_map_crosswalk_002'))
    a=p.parse_args()
    try: print(json.dumps(run(a.base,a.links,a.map_reference,a.working_output,a.map_output),indent=2))
    except (OSError,ValueError,KeyError) as e: p.exit(1,'Repair stopped: '+str(e)+'\n')
if __name__=='__main__': main()
