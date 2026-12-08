"""Record the user-approved book E / owner B map crosswalk; no GIS edits."""
import argparse
import collections
import csv
import hashlib
import json
from pathlib import Path

APPROVED = {
  "mapping": {
    "1362": 6666,
    "1363": 6667,
    "1366": 6664,
    "1367": 6665,
    "1370": 6678,
    "1371": 6679,
    "1374": 6676,
    "1375": 6677,
    "1378": 6694,
    "1379": 6695,
    "1382": 6692,
    "1383": 6693,
    "1386": 6698,
    "1387": 6699,
    "1390": 6696,
    "1391": 6697,
    "1394": 6710,
    "1395": 6711,
    "1399": 6709,
    "1402": 6722,
    "1403": 6723,
    "1406": 6720,
    "1407": 6721,
    "1410": 6844,
    "1411": 6843,
    "1414": 6841
  },
  "entries": {
    "E-P218-012": "1362",
    "E-P218-013": "1362",
    "E-P218-014": "1362",
    "E-P218-015": "1362",
    "E-P218-016": "1362",
    "E-P219-001": "1363",
    "E-P219-002": "1363",
    "E-P219-003": "1363",
    "E-P219-004": "1363",
    "E-P219-005": "1363",
    "E-P219-006": "1363",
    "E-P219-007": "1363",
    "E-P219-008": "1366",
    "E-P219-009": "1366",
    "E-P219-010": "1366",
    "E-P219-011": "1366",
    "E-P219-012": "1366",
    "E-P219-013": "1366",
    "E-P219-014": "1366",
    "E-P219-015": "1366",
    "E-P219-016": "1366",
    "E-P219-017": "1366",
    "E-P219-018": "1367",
    "E-P220-001": "1367",
    "E-P220-002": "1367",
    "E-P220-003": "1367",
    "E-P220-004": "1367",
    "E-P220-005": "1367",
    "E-P220-006": "1370",
    "E-P220-007": "1370",
    "E-P220-008": "1370",
    "E-P220-009": "1370",
    "E-P220-010": "1370",
    "E-P220-011": "1371",
    "E-P220-012": "1371",
    "E-P220-015": "1374",
    "E-P220-016": "1374",
    "E-P220-017": "1374",
    "E-P221-001": "1375",
    "E-P221-002": "1375",
    "E-P221-003": "1375",
    "E-P221-004": "1375",
    "E-P221-005": "1378",
    "E-P221-006": "1378",
    "E-P221-007": "1378",
    "E-P221-008": "1378",
    "E-P221-009": "1378",
    "E-P221-010": "1378",
    "E-P221-011": "1378",
    "E-P221-012": "1379",
    "E-P221-013": "1379",
    "E-P221-014": "1379",
    "E-P221-015": "1382",
    "E-P221-016": "1382",
    "E-P222-001": "1383",
    "E-P222-002": "1383",
    "E-P222-003": "1383",
    "E-P222-004": "1386",
    "E-P222-005": "1386",
    "E-P222-006": "1386",
    "E-P222-007": "1386",
    "E-P222-008": "1386",
    "E-P222-009": "1386",
    "E-P222-010": "1387",
    "E-P222-011": "1387",
    "E-P222-012": "1390",
    "E-P222-013": "1390",
    "E-P222-014": "1390",
    "E-P222-015": "1390",
    "E-P222-016": "1391",
    "E-P222-017": "1391",
    "E-P223-001": "1391",
    "E-P223-002": "1391",
    "E-P223-003": "1391",
    "E-P223-004": "1394",
    "E-P223-005": "1394",
    "E-P223-006": "1394",
    "E-P223-007": "1394",
    "E-P223-008": "1394",
    "E-P223-009": "1394",
    "E-P223-010": "1395",
    "E-P223-011": "1395",
    "E-P223-012": "1395",
    "E-P223-013": "1399",
    "E-P223-014": "1399",
    "E-P223-015": "1402",
    "E-P223-016": "1402",
    "E-P223-017": "1402",
    "E-P224-001": "1403",
    "E-P224-002": "1406",
    "E-P224-003": "1406",
    "E-P224-004": "1406",
    "E-P224-005": "1406",
    "E-P224-006": "1407",
    "E-P224-007": "1407",
    "E-P224-008": "1407",
    "E-P224-009": "1410",
    "E-P224-010": "1410",
    "E-P224-011": "1410",
    "E-P224-012": "1410",
    "E-P224-013": "1411",
    "E-P224-014": "1411",
    "E-P224-015": "1411",
    "E-P224-016": "1411",
    "E-P225-001": "1411",
    "E-P225-002": "1411",
    "E-P225-003": "1414",
    "E-P225-004": "1414",
    "E-P225-005": "1414",
    "E-P225-006": "1414",
    "E-P225-007": "1414",
    "E-P225-008": "1414"
  }
}
MAP_SHA256 = '678789506dae31ccb4c14d1b4df151b605d35d7ba3bb4747d34fdb2eb08d98cf'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as handle:
        return list(csv.DictReader(handle))


def write_csv(path, rows, fields):
    with path.open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def run(base, audit, reference, output):
    if output.exists():
        raise ValueError('Output already exists; choose a new --output folder.')
    summary = load(audit / 'summary.json')
    records_path = base / 'working_records.json'
    if sha(records_path) != summary['input_sha256']['working_records']:
        raise ValueError('Working snapshot differs from the audited snapshot.')
    if sha(reference) != MAP_SHA256 or summary['input_sha256']['map_reference'] != MAP_SHA256:
        raise ValueError('Expected the map reference from audit package 002.')
    records = load(records_path)
    by_id = {r['candidate_id']: r for r in records}
    if len(by_id) != len(records):
        raise ValueError('Duplicate source-entry IDs.')
    maps = read_csv(reference)
    map_by_id = {r['map_objectid']: r for r in maps}
    if len(map_by_id) != 6333 or len(maps) != 6333:
        raise ValueError('Map inventory differs.')
    rows = read_csv(audit / 'map_match_candidates.csv')
    if len(rows) != 5584 or len({r['candidate_id'] for r in rows}) != 5584:
        raise ValueError('Audited entry inventory differs.')
    counts = collections.Counter(r['map_status'] for r in rows)
    if dict(counts) != summary['map_status_counts']:
        raise ValueError('Audit detail and summary differ.')
    approved_ids = set(APPROVED['entries'])
    if {r['candidate_id'] for r in rows if r['book_plat']=='E' and r['map_status']=='same_lot_only_in_other_map_plat'} != approved_ids:
        raise ValueError('Approved Plat E entry scope differs.')
    fields = list(rows[0]) + ['owner_plat', 'owner_lot', 'map_objectid', 'association_status', 'approval_basis']
    crosswalk = []
    for row in rows:
        cid = row['candidate_id']
        source = by_id[cid]
        values = source['working_values']
        if source['section'] != row['book_plat'] or str(values['Lot']) != row['book_lot']:
            # A missing lot is written as an empty CSV cell.
            if not (source['section']==row['book_plat'] and values['Lot'] is None and row['book_lot']==''):
                raise ValueError('Audited location differs for ' + cid)
        oid = row['map_objectid_suggestion']
        status = 'provisional_same_plat_lot_match' if oid else 'pending_map_review'
        basis = 'Algorithmic attribute match; not source or geometry validation.' if oid else ''
        if cid in approved_ids:
            lot = APPROVED['entries'][cid]
            oid = str(APPROVED['mapping'][lot])
            if row['book_plat'] != 'E' or row['book_lot'] != lot or row['other_plat_hints'] != 'B:' + oid:
                raise ValueError('Approved crosswalk evidence differs for ' + cid)
            status = 'user_confirmed_book_E_owner_B'
            basis = 'User confirmed on 2026-12-05 that book Plat E and owner Plat B refer to this selected map area; preserve both labels.'
        if oid:
            target = map_by_id[oid]
            if target['owner_lot'] != row['book_lot']:
                raise ValueError('Map lot differs for ' + cid)
            expected_plat = 'B' if cid in approved_ids else row['book_plat']
            if target['owner_plat'] != expected_plat:
                raise ValueError('Map plat differs for ' + cid)
            row.update(owner_plat=target['owner_plat'], owner_lot=target['owner_lot'], map_objectid=oid)
        else:
            row.update(owner_plat='', owner_lot='', map_objectid='')
        row.update(association_status=status, approval_basis=basis)
        # This is a separate crosswalk only; the source audit and GIS stay untouched.
        if cid in approved_ids:
            crosswalk.append(dict(candidate_id=cid, book_plat='E', book_lot=row['book_lot'],
                lot_division=row['lot_division'], owner_plat='B', owner_lot=row['owner_lot'],
                map_objectid=int(oid), association_status=status, approval_basis=basis,
                source_evidence_sha256=source['source_evidence_sha256']))
    statuses = collections.Counter(r['association_status'] for r in rows)
    if statuses != collections.Counter(user_confirmed_book_E_owner_B=112, provisional_same_plat_lot_match=5418, pending_map_review=54):
        raise ValueError('Unexpected result counts.')
    pending = [r for r in rows if r['association_status']=='pending_map_review']
    result = dict(crosswalk_version='remaining-map-crosswalk-1.0', source_entries=5584,
        user_confirmed_crosswalk_entries=112, user_confirmed_crosswalk_lots=26,
        provisional_same_plat_lot_matches=5418, entries_with_map_link_candidate=5530,
        pending_map_entries=54, pending_lot_cases=len({(r['book_plat'],r['book_lot']) for r in pending}),
        book_plat_values_changed=0, owner_plat_values_changed=0, working_values_changed=0,
        gis_joins_changed=0, geometry_verified=False, validation_complete=False,
        input_sha256=dict(working_records=sha(records_path), map_reference=sha(reference),
                          audit_summary=sha(audit/'summary.json'), audit_candidates=sha(audit/'map_match_candidates.csv')),
        note='Only the 112 explicit book E / owner B crosswalk entries are user-confirmed. Other unique matches remain provisional. E lot 1313 remains pending. This output does not edit source records or ArcGIS.')
    output.mkdir(parents=True)
    write_csv(output/'map_link_candidates.csv', rows, fields)
    write_csv(output/'pending_map_entries.csv', pending, fields)
    (output/'approved_crosswalk.json').write_text(json.dumps(crosswalk, ensure_ascii=False, indent=2),encoding='utf-8')
    (output/'summary.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base',type=Path,default=Path('runs/remaining_working_002'))
    parser.add_argument('--audit',type=Path,default=Path('runs/remaining_quality_gis_audit_002'))
    parser.add_argument('--map-reference',type=Path,default=Path('reviews/remaining_quality_gis_audit_002/map_reference.csv'))
    parser.add_argument('--output',type=Path,default=Path('runs/remaining_map_crosswalk_001'))
    args=parser.parse_args()
    try:
        print(json.dumps(run(args.base,args.audit,args.map_reference,args.output),indent=2))
    except (OSError,ValueError,KeyError) as error:
        parser.exit(1,'Crosswalk stopped: '+str(error)+'\n')


if __name__=='__main__':
    main()
