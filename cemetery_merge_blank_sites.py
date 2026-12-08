"""Apply 30 reviewed blank-site source-entry associations to a NEW registry run.
Usage: python cemetery_merge_blank_sites.py MERGED_RUN REVIEW_JSON NEW_OUTPUT
Standard library only. Does not change workbook/OCR field values or fill site numbers.
"""
import argparse,csv,hashlib,json,shutil,tempfile
from pathlib import Path
EXPECTED_REVIEW='2359215656615eeade7c2f6137e5b6674a4e471e751d2658007de703454f743a'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def fp(v):return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=True).encode()).hexdigest()
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def save(p,x):p.write_text(json.dumps(x,indent=2,ensure_ascii=False),encoding='utf-8')
def need(ok,msg):
 if not ok:raise ValueError(msg)
def ident(v):
 if v is None:return ''
 if isinstance(v,(int,float)) and int(v)==v:return str(int(v))
 return str(v).strip()
def merge(run,review_path,out):
 need(not out.exists(),'Output already exists; choose a new directory.')
 need(not out.resolve().is_relative_to(run.resolve()) and not run.resolve().is_relative_to(out.resolve()),'Output must be separate from input run.')
 need(not review_path.resolve().is_relative_to(out.resolve()),'Output cannot contain review input.')
 need(sha(review_path)==EXPECTED_REVIEW,'Review file differs from the supplied reviewed decisions.')
 review=load(review_path);need(review['review_format_version']=='residual-blank-site-review-1.0','Unexpected review format.')
 paths={'summary.json':run/'summary.json','working_data.json':run/'working/working_data.json','fresh_source_entries.json':run/'working/fresh_source_entries.json','association_registry.json':run/'working/association_registry.json'}
 expected={k.replace('\\','/').rsplit('/',1)[-1]:v for k,v in review['audit_input_sha256'].items()}
 for name,p in paths.items():need(sha(p)==expected[name],'Stale merged input: '+name)
 # Check all input run files before staging/copying, including previous reviews.
 before={str(p.relative_to(run)):sha(p) for p in run.rglob('*') if p.is_file()}
 s=load(paths['summary.json']);data=load(paths['working_data.json']);fresh=load(paths['fresh_source_entries.json']);registry=load(paths['association_registry.json'])
 need(s.get('association_registry_schema')=='fresh-source-entry-registry-1.0' and len(registry)==s['associations_now']==3186,'Wrong base registry schema/count.')
 people={int(p['excel_row']):p for p in data['people']};records={r['candidate_id']:r for r in fresh};linked={int(r['excel_row']) for r in registry};ids={r['source_candidate_id'] for r in registry}
 need(len(linked)==len(ids)==len(registry),'Base associations are duplicated.')
 accepted=[d for d in review['decisions'] if d['decision']=='support_source_entry_association'];deferred=[d for d in review['decisions'] if d['decision']=='defer']
 need(len(accepted)==30 and len(deferred)==3,'Review counts changed.')
 need(len({d['candidate_id'] for d in accepted})==len({d['excel_row'] for d in accepted})==30,'Duplicate review targets.')
 additions=[]
 for d in accepted:
  cid=d['candidate_id'];row=d['excel_row'];need(cid not in ids and row not in linked,'Reviewed target already associated: '+cid)
  r=records[cid];p=people[row]
  need(d.get('applied') is False and d.get('fields_validated')==[] and d.get('whole_record_validated') is False,'Unexpected review scope.')
  need(fp({k:r[k] for k in ['pdf_page','page_entry_index','raw_text','bbox']})==d['source_evidence_sha256'],'Source entry changed: '+cid)
  need(fp(p['selected'])==d['workbook_row_sha256'],'Working values changed: '+cid)
  need(r['site'] is None and p['selected']['Site'] in [None,''] and d['site'] is None,'Site must remain blank: '+cid)
  need((ident(p['selected']['Plat']),ident(p['selected']['Lot']))==(d['plat'],d['lot']) and r['lot']==d['lot'] and r['lot_division']==d['lot_division'],'Location differs from review: '+cid)
  need(r['pdf_page']==d['pdf_page'] and p['sheet']==d['sheet'],'Source page or sheet differs.')
  additions.append(dict(source_candidate_id=cid,legacy_candidate_id='',excel_row=row,sheet=p['sheet'],pdf_page=r['pdf_page'],plat='A',lot=d['lot'],lot_division=d['lot_division'],site=None,association_status='source_entry_association_supported',prior_link_review_status='',decision_id=d['decision_id'],entry_type=d['entry_type'],whole_record_validated=False,location_qualification=d['location_qualification'],site_review_status='blank_in_source_and_workbook'))
 prior=list(registry);registry=registry+additions
 need(len(registry)==3216 and len({r['source_candidate_id'] for r in registry})==len({r['excel_row'] for r in registry})==3216,'Final associations not unique.')
 need(registry[:len(prior)]==prior,'Previous associations changed.')
 linked={r['excel_row'] for r in registry};ids={r['source_candidate_id'] for r in registry}
 result=dict(s);result.update(merge_version='1.1-reviewed-blank-site-associations',previous_associations_preserved=3186,reviewed_blank_site_associations_added=30,associations_now=3216,unlinked_workbook_rows=len(people)-len(linked),fresh_entries_without_association=len(records)-len(ids),deferred_blank_site_entries=3,previous_links_changed_or_lost=0,duplicate_associations=0,working_values_changed=0,working_ocr_fields_changed=0,site_numbers_assigned=0,whole_records_validated=0,validation_complete=False,base_run_input_sha256=before,blank_site_review_sha256=sha(review_path),note='30 source-entry associations added with sites left blank. Memorial/outside-burial qualifications retained. Three ambiguous entries remain deferred. Existing associations and selected fields unchanged; OCR field values not imported.')
 out.parent.mkdir(parents=True,exist_ok=True);stage=Path(tempfile.mkdtemp(prefix=out.name+'-staging-',dir=out.parent))
 try:
  shutil.copytree(run,stage,dirs_exist_ok=True)
  save(stage/'working/association_registry.json',registry)
  observations=load(stage/'working/unapplied_field_observations.json');observations+=review['field_observations'];save(stage/'working/unapplied_field_observations.json',observations)
  save(stage/'working/blank_site_association_audit.json',[dict(d,association_applied=True,fields_applied=False) for d in accepted]);save(stage/'working/deferred_blank_site_entries.json',deferred)
  shutil.copyfile(review_path,stage/'reviews/blank_site_review_001.json')
  cols=list(dict.fromkeys(k for r in registry for k in r))
  with (stage/'matching/association_registry.csv').open('w',encoding='utf-8-sig',newline='') as f:
   writer=csv.DictWriter(f,fieldnames=cols);writer.writeheader();writer.writerows(registry)
  save(stage/'matching/unlinked_workbook_rows.json',[p for row,p in people.items() if row not in linked]);save(stage/'matching/fresh_entries_without_association.json',[r for cid,r in records.items() if cid not in ids]);save(stage/'summary.json',result)
  (stage/'README.txt').write_text('Authoritative associations: working/association_registry.json or matching/association_registry.csv.\n3216 source-entry associations. Workbook/OCR fields unchanged. Thirty new sites remain blank.\nRead location_qualification: memorial and outside-burial entries do not establish remains at mapped Union lots. Field observations are unapplied.\nExisting 3186 associations retain their previous review status. Plat A validation is incomplete.\n',encoding='utf-8')
  for name,h in before.items():need(sha(run/name)==h,'Input changed during merge: '+name)
  for name in ['working/working_data.json','working/working_ocr.json','working/fresh_source_entries.json','matching/previous_record_links.csv']:
   need(sha(stage/name)==sha(run/name),'Preserved file changed: '+name)
  need(not out.exists(),'Output appeared during merge.');stage.rename(out)
 except BaseException:shutil.rmtree(stage,ignore_errors=True);raise
 return result

def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('merged_run',type=Path);ap.add_argument('review_json',type=Path);ap.add_argument('output',type=Path);a=ap.parse_args()
 try:
  r=merge(a.merged_run,a.review_json,a.output)
  print(json.dumps({k:v for k,v in r.items() if k not in ['input_sha256','base_run_input_sha256']},indent=2))
 except (ValueError,OSError,KeyError,TypeError) as e:ap.exit(1,'Merge stopped: '+str(e)+'\n')
if __name__=='__main__':main()
