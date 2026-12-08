"""Read-only audit for fresh-source-entry-registry-1.0. No links or fields applied.
Usage: python cemetery_audit_registry.py MERGED_RUN NEW_OUTPUT
"""
import argparse,collections,csv,difflib,hashlib,json,re,shutil,tempfile,zipfile
from pathlib import Path
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,x):p.write_text(json.dumps(x,indent=2,ensure_ascii=False),encoding='utf-8')
def require(ok,message):
 if not ok:raise ValueError(message)
def ident(x):
 if x is None:return ''
 if isinstance(x,(int,float)) and int(x)==x:return str(int(x))
 return str(x).strip()
def name(p):return ' '.join(str(p['selected'].get(k) or '') for k in ['First Name/Initial','Middle Name/Initial','Last Name'])
def norm(s):return re.sub('[^a-z0-9]','',str(s).lower())
def csvout(p,items,cols):
 with p.open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=cols,extrasaction='ignore');w.writeheader();w.writerows(items)
def audit(run,out):
 require(not out.exists(),'Output already exists; choose a new directory.')
 require(not out.resolve().is_relative_to(run.resolve()) and not run.resolve().is_relative_to(out.resolve()),'Output must be separate from merged run.')
 paths=[run/'summary.json',run/'working/working_data.json',run/'working/fresh_source_entries.json',run/'working/association_registry.json'];before={str(p):sha(p) for p in paths}
 summary,data,fresh,registry=[load(p) for p in paths]
 require(summary.get('association_registry_schema')=='fresh-source-entry-registry-1.0','Wrong registry schema.')
 people={int(p['excel_row']):p for p in data['people']};records={r['candidate_id']:r for r in fresh}
 require(len(people)==len(data['people']) and len(records)==len(fresh),'Duplicate input IDs.')
 linked={int(r['excel_row']) for r in registry};sourceids={r['source_candidate_id'] for r in registry}
 require(len(linked)==len(sourceids)==len(registry)==summary['associations_now'],'Duplicate or inconsistent registry.')
 require(linked<=set(people) and sourceids<=set(records),'Registry refers to missing data.')
 unpeople=[p for row,p in people.items() if row not in linked];unfresh=[r for r in fresh if r['candidate_id'] not in sourceids]
 require(len(unpeople)==summary['unlinked_workbook_rows'] and len(unfresh)==summary['fresh_entries_without_association'],'Unmatched counts differ from merge summary.')
 loc=lambda r:(ident(r['lot']),ident(r['site']))
 ploc=lambda p:(ident(p['selected']['Lot']),ident(p['selected']['Site']))
 all_by_location=collections.defaultdict(list);all_by_lot=collections.defaultdict(list)
 for r in fresh:all_by_location[loc(r)].append(r);all_by_lot[ident(r['lot'])].append(r)
 people_by_location=collections.defaultdict(list)
 for p in people.values():people_by_location[ploc(p)].append(p)
 workbook_audit=[];fresh_audit=[];hints=[]
 for p in unpeople:
  lot,site=ploc(p);same=all_by_location[(lot,site)];available=[r for r in same if r['candidate_id'] not in sourceids]
  reason='unassociated_entries_same_location' if available else 'same_location_entries_already_associated' if same else 'no_fresh_same_site' if all_by_lot[lot] else 'no_fresh_same_lot'
  workbook_audit.append(dict(excel_row=p['excel_row'],sheet=p['sheet'],lot=lot,site=site,name=name(p),reason=reason,same_location_entries=len(same),unassociated_same_location_entries=len(available)))
  # Hints only: intentionally do not select or apply a best match.
  for r in same:
   hints.append(dict(excel_row=p['excel_row'],workbook_name=name(p),lot=lot,site=site,source_candidate_id=r['candidate_id'],pdf_page=r['pdf_page'],source_name=r['name_raw'],source_already_associated=r['candidate_id'] in sourceids,comparison_similarity=round(difflib.SequenceMatcher(None,norm(name(p)),norm(r['name_raw'])).ratio(),4),status='diagnostic_hint_only'))
 for r in unfresh:
  lot,site=loc(r);same=people_by_location[(lot,site)];available=[p for p in same if p['excel_row'] not in linked]
  reason='source_site_blank' if site=='' else 'source_lot_blank' if lot=='' else 'unlinked_workbook_rows_same_location' if available else 'same_location_workbook_rows_already_associated' if same else 'no_workbook_same_location'
  fresh_audit.append(dict(candidate_id=r['candidate_id'],pdf_page=r['pdf_page'],lot=lot,lot_division=r['lot_division'],site=site,name_raw=r['name_raw'],entry_type=r.get('entry_type',''),reason=reason,unlinked_rows_same_location=len(available)))
 pages=collections.Counter(r['pdf_page'] for r in unfresh)
 result=dict(audit_version='1.0-fresh-registry-unmatched',associations=len(registry),unlinked_workbook_rows=len(unpeople),fresh_entries_without_association=len(unfresh),workbook_reason_counts=dict(collections.Counter(x['reason'] for x in workbook_audit)),source_reason_counts=dict(collections.Counter(x['reason'] for x in fresh_audit)),highest_unassociated_pages=[dict(pdf_page=p,entries=n) for p,n in pages.most_common(15)],links_created=0,fields_changed=0,validation_complete=False,input_sha256=before,note='Diagnostic categories do not establish missing burials, duplicates, incorrect locations or source accuracy. Same-location/name hints are unverified; blank sites remain blank.')
 for p in paths:require(sha(p)==before[str(p)],'Input changed during audit.')
 out.parent.mkdir(parents=True,exist_ok=True);stage=Path(tempfile.mkdtemp(prefix=out.name+'-staging-',dir=out.parent))
 try:
  save(stage/'summary.json',result);save(stage/'unlinked_workbook_records.json',unpeople);save(stage/'unassociated_fresh_entries.json',unfresh)
  csvout(stage/'workbook_audit.csv',workbook_audit,['excel_row','sheet','lot','site','name','reason','same_location_entries','unassociated_same_location_entries'])
  csvout(stage/'source_audit.csv',fresh_audit,['candidate_id','pdf_page','lot','lot_division','site','name_raw','entry_type','reason','unlinked_rows_same_location'])
  csvout(stage/'same_location_hints.csv',hints,['excel_row','workbook_name','lot','site','source_candidate_id','pdf_page','source_name','source_already_associated','comparison_similarity','status'])
  with zipfile.ZipFile(stage/'registry_audit_bundle.zip','w',zipfile.ZIP_DEFLATED) as z:
   for p in stage.iterdir():
    if p.suffix!='.zip':z.write(p,p.name)
  for p in paths:require(sha(p)==before[str(p)],'Input changed before completion.')
  require(not out.exists(),'Output appeared during audit.');stage.rename(out)
 except BaseException:shutil.rmtree(stage,ignore_errors=True);raise
 return result
def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('merged_run',type=Path);ap.add_argument('output',type=Path);a=ap.parse_args()
 try:print(json.dumps(audit(a.merged_run,a.output),indent=2))
 except (ValueError,OSError,KeyError,TypeError) as e:ap.exit(1,'Audit stopped: '+str(e)+'\n')
if __name__=='__main__':main()
