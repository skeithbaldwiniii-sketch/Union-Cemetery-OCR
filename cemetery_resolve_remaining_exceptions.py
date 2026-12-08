"""Resolve three printed lot divisions and model the Capital Airlines group.
Run from the Windows project root. Writes a new remaining_working_002 snapshot.
Original review decisions, source text, and remaining_working_001 stay intact.
"""
import argparse,copy,csv,hashlib,json,shutil
from pathlib import Path

EXPECTED_RECORDS_HASH='5cb9d21d61d59cc6bb03a2e43c332df022a06b8d3cbc42f87c9f5a4416263fdb'
BOOK_II_HASH='37ab08c0fe6e213b9a241f5ca351966ddf4266787e77b4f049c75e5811a04640'
GROUP_ID='C-P115-014-GROUP'
GROUP_SOURCE_ID='C-P115-014'
GROUP_EVIDENCE='8a146c5b746d88d2c88c6eea783452985324e426a306758f67cbec7f429403f6'
FIXES={
 'D-P140-017':('Myron R. Jewell','2','0afcb387417d677f09a23447601d47da055c4b749d0530e44ce04d44901001b9'),
 'D-P141-001':('Rosabell G. Jewell','3','21245f96bd0adb02c442736b282e5aa7d197f60f226aa1821f56509b33e80c86'),
 'D-P141-002':('James Randolph Jewell','5','b940e48b576a8259c9cfe1058c0bbf41981bea6488744164d294fbd907f91473'),
}
MEMBER_NAMES=[
 'Harry C. Crogham','Dorothea Peters DeCray','Mrs. John H. Dewar',
 'Robert K. Garretson','Walter D. Hodson','Chevalier H. Ludlow',
 'Charles Haylett McCafferty','Percy John Ness','Marjorie Louise Southerland',
 'Mrs. Logan A. Webster',
]

def load(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def save(path,value):path.write_text(json.dumps(value,indent=2,ensure_ascii=False),encoding='utf-8')
def canonical_hash(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def file_hash(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def csv_write(path,rows,columns):
 with path.open('w',encoding='utf-8-sig',newline='') as stream:
  writer=csv.DictWriter(stream,fieldnames=columns,extrasaction='ignore');writer.writeheader();writer.writerows(rows)


def run(base,out):
 if out.exists():raise ValueError('Output already exists; select a new --output folder.')
 records=load(base/'working_records.json');summary=load(base/'summary.json')
 if canonical_hash(records)!=EXPECTED_RECORDS_HASH:raise ValueError('Working snapshot differs from the audited input. Keep your newer data and request a refreshed resolver.')
 if summary.get('preserved_review_decisions')!=26233 or summary.get('missing_lot_divisions_restored')!=75:raise ValueError('Unexpected consolidation checkpoint.')
 by={r['candidate_id']:r for r in records}
 if len(by)!=5634:raise ValueError('Unexpected or duplicate source-entry IDs')
 original_journal_hash=file_hash(base/'input_field_review_decisions.json')
 if original_journal_hash!='349eeb8bbc0689b28fa20bdac149a4c746bec6f159a7bec46f7da0f090cbed6b':raise ValueError('Review history fingerprint differs.')
 conflicts=load(base/'division_conflicts.json')
 if {c['candidate_id'] for c in conflicts}!=set(FIXES) or len(conflicts)!=3:raise ValueError('Conflict inventory differs.')
 resolutions=[]
 for cid,(name,site,evidence) in FIXES.items():
  r=by[cid];v=r['working_values']
  if (v['Lot'],v['Site'],v['Full name'],v['Lot division'],r['heading_id'],r['source_evidence_sha256'])!=('1033',site,name,'E','D-H140-076',evidence):raise ValueError('Exact source/value guard failed for '+cid)
  if r['source_pdf_sha256']!=BOOK_II_HASH:raise ValueError('Source book changed')
  observation=dict(candidate_id=cid,field='Lot division',previous='E',value='W',
   source_heading_id='D-H140-076',source_pdf_sha256=BOOK_II_HASH,heading_pdf_page=140,
   source_evidence_sha256=evidence,reviewer='assistant',review_date='2026-12-05',
   reason='Printed heading is 1033 W. Following the established policy of retaining printed book values; original E decision preserved in input journal.')
  r.setdefault('superseded_working_field_values',[]).append(dict(field='Lot division',value='E',status=r['working_field_status']['Lot division']))
  v['Lot division']='W';r['working_field_status']['Lot division']='assistant_source_checked_resolution'
  r.setdefault('source_checked_observations',[]).append(observation)
  r['audit_flags']=[f for f in r['audit_flags'] if f!='division:human_value_conflicts_with_scan']
  resolutions.append(observation)
 r=by[GROUP_SOURCE_ID];v=r['working_values']
 if (r['source_evidence_sha256'],r['source_pdf_sha256'],v['Plat'],v['Lot'],v['Site'])!=(GROUP_EVIDENCE,BOOK_II_HASH,'C','937',None):raise ValueError('Group source guard failed')
 deferred=load(base/'deferred_fields.json')
 if {(d['candidate_id'],d['field']) for d in deferred}!={(GROUP_SOURCE_ID,'Site'),(GROUP_SOURCE_ID,'Full name')} or len(deferred)!=2:raise ValueError('Unexpected deferred fields')
 # Validate every member name/date against the exact source text as well as its hash.
 lines=r['raw_text'].splitlines()
 for name in MEMBER_NAMES:
  if name+' Death: 1947/06/13' not in lines:raise ValueError('Member source line changed: '+name)
 if '10 bodies, 12 sites Death: 1947/06/13 Burial: 1947/06/16' not in lines:raise ValueError('Group date/count evidence changed')
 group=dict(group_burial_id=GROUP_ID,source_candidate_id=GROUP_SOURCE_ID,
  label_as_printed='Capital Airlines Inc.',plat='C',lot='937',lot_division=None,
  source_site_expression='1-12',site_range_start=1,site_range_end=12,
  printed_body_count=10,printed_site_count=12,cause_as_printed='Plane Crash 6/13/47',
  death_date_as_printed='1947-06-13',group_burial_date_as_printed='1947-06-16',
  exact_member_site_assignments_known=False,book='II',pdf_page=115,
  source_pdf_sha256=BOOK_II_HASH,source_evidence_sha256=GROUP_EVIDENCE,
  source_segments=copy.deepcopy(r['source_segments']),whole_record_validated=False,
  review_scope='Group label, printed counts, site range, dates and ten listed names checked against the scan. Individual grave positions and independent person identities are unverified.')
 members=[dict(member_candidate_id=GROUP_SOURCE_ID+f'-M{i:02}',group_burial_id=GROUP_ID,
   name_as_printed=name,death_date_as_printed='1947-06-13',burial_date=None,
   plat='C',lot='937',site=None,book='II',pdf_page=115,
   source_candidate_id=GROUP_SOURCE_ID,source_pdf_sha256=BOOK_II_HASH,
   source_evidence_sha256=GROUP_EVIDENCE,individual_identity_validated=False,
   note='Linked to the group burial; no individual site or burial date inferred.') for i,name in enumerate(MEMBER_NAMES,1)]
 r.setdefault('superseded_working_field_values',[]).append(dict(field='Full name',value=v['Full name'],status=r['working_field_status']['Full name'],reason='Move organization/group label out of individual name field.'))
 v['Full name']=None;r['working_entry_type']='group_burial';r['is_individual_person_entry']=False
 r['group_burial_id']=GROUP_ID;r['group_label_as_printed']=group['label_as_printed']
 r['working_field_status']['Site']='resolved_as_group_site_range'
 r['working_field_status']['Full name']='resolved_as_group_label'
 r['audit_flags']=[f for f in r['audit_flags'] if f not in ('deferred:Site','deferred:Full name')]
 r['audit_flags'].append('group:individual_site_positions_unknown')
 r['group_resolution']=dict(source_evidence_sha256=GROUP_EVIDENCE,reviewer='assistant',review_date='2026-12-05',original_deferred_fields_preserved=True)
 # Prepare the flat view before making a destination directory.
 with (base/'working_records.csv').open(encoding='utf-8-sig',newline='') as stream:
  reader=csv.DictReader(stream);columns=list(reader.fieldnames);flat=list(reader)
 if len(flat)!=5634 or {x['candidate_id'] for x in flat}!=set(by):raise ValueError('Flat inventory mismatch')
 for row in flat:
  q=by[row['candidate_id']]
  if row['candidate_id'] in FIXES:row['Lot division']='W'
  if row['candidate_id']==GROUP_SOURCE_ID:row['Full name']=''
  row['audit_flags']='; '.join(q['audit_flags'])
  row['working_entry_type']=q.get('working_entry_type',q['entry_type'])
  row['group_burial_id']=q.get('group_burial_id','')
  row['group_label_as_printed']=q.get('group_label_as_printed','')
  row['is_individual_person_entry']=False if row['candidate_id']==GROUP_SOURCE_ID else ''
 columns+=['working_entry_type','group_burial_id','group_label_as_printed','is_individual_person_entry']
 # Copy to a new checkpoint so the preceding one remains fully recoverable.
 shutil.copytree(base,out)
 save(out/'working_records.json',records);csv_write(out/'working_records.csv',flat,columns)
 shutil.copyfile(base/'division_conflicts.json',out/'division_conflicts.original.json')
 shutil.copyfile(base/'deferred_fields.json',out/'deferred_fields.original.json')
 save(out/'division_conflicts.json',[]);csv_write(out/'division_conflicts.csv',[],['candidate_id','field','previous','source_value','heading_id','pdf_page','name','reason'])
 save(out/'deferred_fields.json',[]);save(out/'resolved_division_conflicts.json',resolutions)
 save(out/'group_burials.json',[group]);save(out/'group_members.json',members)
 csv_write(out/'group_members.csv',members,['member_candidate_id','group_burial_id','name_as_printed','death_date_as_printed','burial_date','plat','lot','site','book','pdf_page','source_candidate_id','source_pdf_sha256','source_evidence_sha256','individual_identity_validated','note'])
 shutil.copyfile(base/'summary.json',out/'summary.original.json')
 summary.update(exception_resolver_version='remaining-exceptions-1.0',
  base_checkpoint=base.name,resolved_division_conflicts=3,conflicting_nonblank_divisions_preserved=0,
  assistant_value_changes_before_exception_resolution=summary['assistant_value_changes'],
  assistant_value_changes=summary['assistant_value_changes']+4,
  historical_deferred_fields_preserved=2,deferred_fields=0,original_review_targets_still_unresolved=0,
  group_burials=1,group_member_candidates=10,individual_group_sites_assigned=0,
  source_entries_reclassified_as_groups=1,original_files_modified=False,gis_joins_changed=0,
  group_burial_date_applied_to_individuals=False,whole_records_validated=0,validation_complete=False,
  base_working_records_canonical_sha256=EXPECTED_RECORDS_HASH)
 summary['limitations']=[
  'This is a working snapshot, not a final independently validated cemetery database.',
  'Group members are separate candidate rows linked to a group; no individual site assignments or independent identity linkage were made.',
  'The group burial date remains at group level, not on individual member records.',
  'The 50 appendix amendment candidates remain separate and unapplied to base records.',
  'The 81-heading division audit does not establish full heading or source-entry completeness.',
  'Name splitting, remaining grouped-site cases, data quality checks and remaining-plat GIS linkage remain outstanding.']
 save(out/'summary.json',summary)
 if file_hash(out/'input_field_review_decisions.json')!=original_journal_hash:raise ValueError('Copied review history mismatch')
 return dict(output=str(out),source_entries_preserved=len(records),preserved_review_decisions=26233,
  lot_division_conflicts_resolved=3,group_burials=1,group_member_candidates=10,
  individual_sites_assigned=0,unresolved_prior_deferred_fields=0,original_files_modified=False,
  gis_joins_changed=0,whole_records_validated=0,validation_complete=False)


def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--base',type=Path,default=Path('runs/remaining_working_001'))
 p.add_argument('--output',type=Path,default=Path('runs/remaining_working_002'))
 a=p.parse_args()
 try:print(json.dumps(run(a.base,a.output),indent=2))
 except (OSError,ValueError,KeyError) as e:p.exit(1,'Resolution stopped: '+str(e)+'\n')
if __name__=='__main__':main()
