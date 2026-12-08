"""Apply reviewed residual source-entry associations to a NEW registry run.
Usage: python cemetery_merge_residual_review.py MERGED_RUN REVIEW_JSON NEW_OUTPUT
Standard library only. Does not change workbook/OCR field values. Grouped entries and monuments remain distinct types.
"""
import argparse,csv,hashlib,json,shutil,tempfile
from pathlib import Path
SUPPORTED_REVIEWS={'fe92f45c1ff86743b80998096535570314771d9fd3e3932a9026bf6a2c2f7423':(3216,25),'6e0dca84fbdba44383cf1b98e9f318e6b954f853d298129294b5ed5cefbbe69c':(3241,25),'70f818f2d3ee7b7589d2d6b0f8ad8c3b5d1e633add151a502959b01acb8e20a8':(3266,25),
 'c5cd5b9f3c93d045008cd223f103e366bd6ddba6c4f653921556fa2f3d2c9460':(3291,34,3),
}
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
def reviewed_site_fields(decision, source, person):
    candidate_id = decision['candidate_id']
    ocr_site = source['site']
    workbook_site = person['selected']['Site']
    observation = decision.get('site_observation')
    if observation is None:
        need(ident(ocr_site) == ident(workbook_site) == ident(decision['site']),
             'Reviewed sites differ: ' + candidate_id)
        return {'site': decision['site'], 'site_review_status': 'source_and_workbook_agree'}

    need(observation['ocr_site'] == ocr_site == decision['site']
         and observation['workbook_site'] == workbook_site,
         'Site evidence differs from review: ' + candidate_id)
    printed_site = observation['printed_site']
    need(printed_site is None or (isinstance(printed_site, str) and printed_site.isdecimal()),
         'Invalid printed site observation: ' + candidate_id)
    if printed_site is None:
        status = 'printed_site_blank'
    else:
        need(printed_site != ident(workbook_site), 'Expected a site conflict: ' + candidate_id)
        status = 'printed_and_workbook_sites_differ'

    return {
        'site': printed_site,
        'site_review_status': status,
        'workbook_site': workbook_site,
        'ocr_site': ocr_site,
    }


def merge(run,review_path,out):
 need(not out.exists(),'Output already exists; choose a new directory.')
 need(not out.resolve().is_relative_to(run.resolve()) and not run.resolve().is_relative_to(out.resolve()),'Output must be separate from input run.')
 need(not review_path.resolve().is_relative_to(out.resolve()),'Output cannot contain review input.')
 review_hash=sha(review_path)
 need(review_hash in SUPPORTED_REVIEWS,'Review file differs from supplied reviewed decisions.')
 base_count, addition_count, *deferred_counts = SUPPORTED_REVIEWS[review_hash]
 expected_deferred = deferred_counts[0] if deferred_counts else 0
 final_count=base_count+addition_count
 review=load(review_path);need(review['review_format_version']=='residual-association-review-1.0','Unexpected review format.')
 review_tag=review['review_id'].replace('-','_')
 paths={'summary.json':run/'summary.json','working_data.json':run/'working/working_data.json','fresh_source_entries.json':run/'working/fresh_source_entries.json','association_registry.json':run/'working/association_registry.json'}
 expected={k.replace('\\','/').rsplit('/',1)[-1]:v for k,v in review['audit_input_sha256'].items()}
 for name,p in paths.items():need(sha(p)==expected[name],'Stale merged input: '+name)
 # Check all input run files before staging/copying, including previous reviews.
 before={str(p.relative_to(run)):sha(p) for p in run.rglob('*') if p.is_file()}
 s=load(paths['summary.json']);data=load(paths['working_data.json']);fresh=load(paths['fresh_source_entries.json']);registry=load(paths['association_registry.json'])
 need(s.get('association_registry_schema')=='fresh-source-entry-registry-1.0' and len(registry)==s['associations_now']==base_count,'Wrong base registry schema/count.')
 people={int(p['excel_row']):p for p in data['people']};records={r['candidate_id']:r for r in fresh};linked={int(r['excel_row']) for r in registry};ids={r['source_candidate_id'] for r in registry}
 need(len(linked)==len(ids)==len(registry),'Base associations are duplicated.')
 accepted=[d for d in review['decisions'] if d['decision']=='support_source_entry_association'];deferred=[d for d in review['decisions'] if d['decision']=='defer']
 need(len(accepted)==addition_count and len(deferred)==expected_deferred and len(review['decisions'])==len(accepted)+len(deferred),'Review counts changed.')
 need(len({d['candidate_id'] for d in accepted})==len({d['excel_row'] for d in accepted})==addition_count,'Duplicate review targets.')
 additions=[]
 for d in accepted:
  cid=d['candidate_id'];row=d['excel_row'];need(cid not in ids and row not in linked,'Reviewed target already associated: '+cid)
  r=records[cid];p=people[row]
  need(d.get('applied') is False and d.get('fields_validated')==[] and d.get('whole_record_validated') is False,'Unexpected review scope.')
  need(fp({k:r[k] for k in ['pdf_page','page_entry_index','raw_text','bbox']})==d['source_evidence_sha256'],'Source entry changed: '+cid)
  need(fp(p['selected'])==d['workbook_row_sha256'],'Working values changed: '+cid)
  site_fields = reviewed_site_fields(d, r, p)
  need((ident(p['selected']['Plat']),ident(p['selected']['Lot']))==(d['plat'],d['lot']) and r['lot']==d['lot'] and r['lot_division']==d['lot_division'],'Location differs from review: '+cid)
  need(r['pdf_page']==d['pdf_page'] and p['sheet']==d['sheet'],'Source page or sheet differs.')
  association = dict(
      source_candidate_id=cid, legacy_candidate_id='', excel_row=row,
      sheet=p['sheet'], pdf_page=r['pdf_page'], plat=d['plat'], lot=d['lot'],
      lot_division=d['lot_division'], site=site_fields['site'],
      association_status='source_entry_association_supported',
      prior_link_review_status='', decision_id=d['decision_id'],
      entry_type=d['entry_type'], whole_record_validated=False,
      location_qualification=d['location_qualification'],
      site_review_status=site_fields['site_review_status'],
      source_group_size=d.get('source_group_size'),
  )
  for field in ('workbook_site', 'ocr_site'):
   if field in site_fields:
    association[field] = site_fields[field]
  if 'printed_lot_division' in d:
   association['printed_lot_division'] = d['printed_lot_division']
  additions.append(association)
 prior=list(registry);registry=registry+additions
 need(len(registry)==final_count and len({r['source_candidate_id'] for r in registry})==len({r['excel_row'] for r in registry})==final_count,'Final associations not unique.')
 need(registry[:len(prior)]==prior,'Previous associations changed.')
 linked={r['excel_row'] for r in registry};ids={r['source_candidate_id'] for r in registry}
 result=dict(s);result.update(merge_version='1.5-reviewed-residual-associations',previous_associations_preserved=base_count,reviewed_residual_associations_added=addition_count,cumulative_reviewed_residual_associations_added=s.get('cumulative_reviewed_residual_associations_added',s.get('reviewed_residual_associations_added',0))+addition_count,associations_now=final_count,unlinked_workbook_rows=len(people)-len(linked),fresh_entries_without_association=len(records)-len(ids),deferred_residual_review_entries=len(deferred),previous_links_changed_or_lost=0,duplicate_associations=0,working_values_changed=0,working_ocr_fields_changed=0,site_numbers_assigned=0,whole_records_validated=0,validation_complete=False,base_run_input_sha256=before,residual_review_sha256=sha(review_path),note='Reviewed source-entry associations added. Entry counts are not person or burial counts. All prior association objects and workbook values unchanged; source-field observations remain unapplied.')
 if review['review_id'] == 'residual-review-004':
  result['reviewed_site_exceptions'] = sum('site_observation' in d for d in accepted)
  result['reviewed_printed_blank_sites'] = sum(
      'site_observation' in d and d['site_observation']['printed_site'] is None
      for d in accepted
  )
 out.parent.mkdir(parents=True,exist_ok=True);stage=Path(tempfile.mkdtemp(prefix=out.name+'-staging-',dir=out.parent))
 try:
  shutil.copytree(run,stage,dirs_exist_ok=True)
  save(stage/'working/association_registry.json',registry)
  observations=load(stage/'working/unapplied_field_observations.json');observations+=review['field_observations'];save(stage/'working/unapplied_field_observations.json',observations)
  save(stage/('working/'+review_tag+'_association_audit.json'),[dict(d,association_applied=True,fields_applied=False) for d in accepted]);save(stage/('working/'+review_tag+'_deferred.json'),deferred)
  shutil.copyfile(review_path,stage/('reviews/'+review_tag+'.json'))
  cols=list(dict.fromkeys(k for r in registry for k in r))
  with (stage/'matching/association_registry.csv').open('w',encoding='utf-8-sig',newline='') as f:
   writer=csv.DictWriter(f,fieldnames=cols);writer.writeheader();writer.writerows(registry)
  save(stage/'matching/unlinked_workbook_rows.json',[p for row,p in people.items() if row not in linked]);save(stage/'matching/fresh_entries_without_association.json',[r for cid,r in records.items() if cid not in ids]);save(stage/'summary.json',result)
  (stage/'README.txt').write_text(f'Authoritative associations: working/association_registry.json or matching/association_registry.csv.\n{final_count} source-entry associations. Workbook/OCR fields unchanged. Monument and grouped entries are not individual named burials.\nRead location_qualification: memorial and outside-burial entries do not establish remains at mapped Union lots. Field observations are unapplied.\nExisting {base_count} associations retain their previous review status. Plat A validation is incomplete.\n',encoding='utf-8')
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
 except (ValueError,OSError,KeyError,TypeError) as e:ap.exit(1,'Residual merge stopped: '+str(e)+'\n')
if __name__=='__main__':main()
