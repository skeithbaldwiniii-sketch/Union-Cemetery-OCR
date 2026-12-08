"""Merge source-entry associations only; standard library; never import OCR fields.
Usage: python cemetery_merge_reviewed_links.py WORKING MATCHES FRESH REVIEWS NEW_OUTPUT
NEW_OUTPUT contains working/ and matching/. The registry schema is new: do not
feed it to older matching scripts expecting one row per legacy OCR candidate.
"""
import argparse, collections, csv, hashlib, json, shutil, tempfile
from pathlib import Path

BOOK='3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de'
def require(ok,message):
    if not ok: raise ValueError(message)
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def fingerprint(x): return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=True).encode()).hexdigest()
def load(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def rows(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def save(p,x):p.write_text(json.dumps(x,indent=2,ensure_ascii=False),encoding='utf-8')
def ident(v):
    if v is None:return ''
    if isinstance(v,(int,float)) and int(v)==v:return str(int(v))
    return str(v).strip()
def unique(items,key,label):
    d={key(x):x for x in items};require(len(d)==len(items),'Duplicate '+label);return d

def merge(working,matches,fresh,reviews,out):
    inputs=[working/'working_data.json',working/'working_ocr.json',matches/'record_links.csv',fresh/'summary.json',fresh/'candidate_records.json',fresh/'candidate_suggestions.csv',fresh/'lot_headings.json',reviews/'review_completion_summary.json']
    inputs += [reviews/f'batch_{n:03}'/f'link_review_decisions_batch_{n:03}.json' for n in range(1,17)]
    require(not out.exists(),'Output already exists; choose a new output directory.')
    for parent in [working,matches,fresh,reviews]:
        require(not out.resolve().is_relative_to(parent.resolve()),'Output must be outside every input directory.')
        require(not parent.resolve().is_relative_to(out.resolve()),'Output cannot contain input directories.')
    before={str(p):digest(p) for p in inputs}
    summary=load(fresh/'summary.json');completion=load(reviews/'review_completion_summary.json')
    require(summary.get('parser_version')=='fresh-plat-a-1.5-source-registrations','Unexpected fresh parser version.')
    require(summary['source_pdf_sha256']==completion['source_pdf_sha256']==BOOK,'Wrong source PDF identity.')
    for name in ['working_data.json','working_ocr.json']:require(digest(working/name)==summary['input_sha256'][name],'Stale working snapshot: '+name)
    require(digest(matches/'record_links.csv')==summary['source_links_sha256'],'Stale existing links.')
    data=load(working/'working_data.json');ocr=load(working/'working_ocr.json');records=load(fresh/'candidate_records.json');suggestions=rows(fresh/'candidate_suggestions.csv');legacy=rows(matches/'record_links.csv')
    people=unique(data['people'],lambda x:int(x['excel_row']),'workbook row');byid=unique(records,lambda x:x['candidate_id'],'fresh ID');old=unique(legacy,lambda x:x['candidate_id'],'legacy link ID')
    oldocr=unique(ocr,lambda x:x['original_extraction']['candidate_id'],'legacy OCR ID');require(set(old)==set(oldocr),'Legacy link/OCR inventories differ.')
    prior={cid:int(x['excel_row']) for cid,x in old.items() if x['excel_row']};require(len(set(prior.values()))==len(prior),'Existing links share a workbook row.');require(set(prior.values())<=set(people),'Existing link refers to missing row.')
    proposed={x['candidate_id']:x for x in suggestions if x['status']=='new_provisional_suggestion'}
    require(len(proposed)==381,'Expected exactly 381 new suggestions.')
    decisions=[];observations=[];man=unique(completion['review_files'],lambda x:x['batch'],'manifest batch')
    input_names={p.name:digest(p) for p in inputs[:7]}
    for n in range(1,17):
        path=reviews/f'batch_{n:03}'/f'link_review_decisions_batch_{n:03}.json';r=load(path)
        require(n in man and man[n]['sha256']==digest(path),'Review manifest mismatch: batch '+str(n))
        require(r.get('review_format_version')=='source-link-review-1.0' and r['batch']==n and r['source_pdf_sha256']==BOOK,'Unexpected review batch format/source.')
        require(r['source_provenance']['batch']==n,'Batch provenance differs.')
        for k,v in r['source_provenance']['input_sha256'].items():
            name=k.replace('\\','/').rsplit('/',1)[-1]
            if name in input_names:require(input_names[name]==v,'Review input changed: '+name)
        require(len(r['decisions'])==(25 if n<16 else 6),'Incomplete review batch.')
        decisions+=r['decisions'];observations+=r.get('field_observations',[])
    reviewed=unique(decisions,lambda x:x['candidate_id'],'review candidate')
    require(len(decisions)==381 and set(reviewed)==set(proposed),'Reviewed inventory differs from new suggestions.')
    require(len({int(x['excel_row']) for x in decisions})==381,'Review rows are duplicated.')
    # Bind existing associations to fresh evidence without reclassifying prior reviews.
    existing_fresh={}
    for s in suggestions:
        if s['status'].startswith('same_as_'):
            row=int(s['suggested_excel_row']);cid=s['candidate_id'];require(row not in existing_fresh,'Duplicate fresh alignment to prior row.');existing_fresh[row]=cid
    require(set(existing_fresh)==set(prior.values()),'Not every existing association is reidentified in fresh extraction.')
    registry=[]
    for oldid,row in prior.items():
        cid=existing_fresh[row];rec=byid[cid]
        registry.append(dict(source_candidate_id=cid,legacy_candidate_id=oldid,excel_row=row,sheet=people[row]['sheet'],pdf_page=rec['pdf_page'],plat='A',lot=rec['lot'],lot_division=rec['lot_division'],site=rec['site'],association_status='existing_link_preserved',prior_link_review_status=old[oldid].get('link_review_status','unreviewed'),decision_id='',entry_type=rec.get('entry_type',''),whole_record_validated=False))
    for cid,d in reviewed.items():
        s=proposed[cid];rec=byid[cid];row=int(d['excel_row']);p=people[row]
        require(d['decision']=='support_source_entry_association' and d.get('applied') is False and d.get('whole_record_validated') is False and d.get('fields_validated')==[],'Review scope is not association-only: '+cid)
        require(row==int(s['suggested_excel_row']) and row not in prior.values(),'Row reservation conflict: '+cid)
        require((d.get('aligned_old_candidate') or '')==(s.get('aligned_old_candidate') or ''),'Legacy alignment differs: '+cid)
        aligned=d.get('aligned_old_candidate')
        if aligned:require(aligned in old and not old[aligned]['excel_row'],'Legacy candidate already linked or missing: '+cid)
        require(fingerprint({k:rec[k] for k in ['pdf_page','page_entry_index','raw_text','bbox']})==d['source_evidence_sha256'],'Source entry changed: '+cid)
        require(fingerprint(p['selected'])==d['workbook_row_sha256'],'Workbook row changed: '+cid)
        require(p['sheet']==d['sheet'] and rec['pdf_page']==d['pdf_page'],'Sheet/page changed: '+cid)
        require(tuple(ident(p['selected'][k]) for k in ['Plat','Lot','Site'])==tuple(ident(d[k]) for k in ['plat','lot','site']),'Reviewed workbook location differs: '+cid)
        require(tuple(ident(rec[k]) for k in ['plat','lot','lot_division','site'])==tuple(ident(d[k]) for k in ['plat','lot','lot_division','site']),'Reviewed source location differs: '+cid)
        registry.append(dict(source_candidate_id=cid,legacy_candidate_id=aligned or '',excel_row=row,sheet=p['sheet'],pdf_page=rec['pdf_page'],plat=d['plat'],lot=d['lot'],lot_division=d['lot_division'],site=d['site'],association_status='source_entry_association_supported',prior_link_review_status='',decision_id=d['decision_id'],entry_type=d['entry_type'],whole_record_validated=False))
    require(len(registry)==3186 and len({x['source_candidate_id'] for x in registry})==len({x['excel_row'] for x in registry})==3186,'Final registry is not one-to-one.')
    require({x['legacy_candidate_id']:x['excel_row'] for x in registry if x['association_status']=='existing_link_preserved'}==prior,'Previous links changed.')
    reviewed_fields=sum(field in ['Birthday','Death Day','Burial'] for p in people.values() for field in p.get('reviews',{}))
    report=dict(merge_version='1.0-source-association-registry',association_registry_schema='fresh-source-entry-registry-1.0',workbook_rows=len(people),fresh_source_entries=len(records),existing_associations_preserved=len(prior),reviewed_associations_added=len(decisions),associations_now=len(registry),unlinked_workbook_rows=len(people)-len(registry),fresh_entries_without_association=len(records)-len(registry),previous_links_changed_or_lost=0,duplicate_associations=0,existing_reviewed_date_fields_preserved=reviewed_fields,working_values_changed=0,working_ocr_fields_changed=0,whole_records_validated=0,validation_complete=False,source_pdf_sha256=BOOK,input_sha256=before,note='Source-entry links only. Fresh OCR field values and field observations were not imported. Prior links retain prior validation status. Grouped and unknown entries are not asserted to be individual named people. Older match scripts do not accept this registry schema.')
    for p in inputs:require(digest(p)==before[str(p)],'Input changed during merge: '+str(p))
    out.parent.mkdir(parents=True,exist_ok=True)
    stage=Path(tempfile.mkdtemp(prefix=out.name+'-staging-',dir=out.parent))
    try:
        w=stage/'working';m=stage/'matching';v=stage/'reviews';w.mkdir();m.mkdir();v.mkdir()
        # Exact copies preserve every selected value, previous review and extraction object.
        for name in ['working_data.json','working_ocr.json']:shutil.copyfile(working/name,w/name)
        shutil.copyfile(fresh/'candidate_records.json',w/'fresh_source_entries.json')
        shutil.copyfile(matches/'record_links.csv',m/'previous_record_links.csv')
        for n in range(1,17):shutil.copyfile(reviews/f'batch_{n:03}'/f'link_review_decisions_batch_{n:03}.json',v/f'link_review_decisions_batch_{n:03}.json')
        save(w/'association_registry.json',registry);save(w/'applied_association_decisions.json',[dict(x,association_applied=True,fields_applied=False) for x in decisions]);save(w/'unapplied_field_observations.json',observations)
        with (m/'association_registry.csv').open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(registry[0]));writer.writeheader();writer.writerows(registry)
        linked={x['excel_row'] for x in registry};save(m/'unlinked_workbook_rows.json',[p for row,p in people.items() if row not in linked]);save(m/'fresh_entries_without_association.json',[x for x in records if x['candidate_id'] not in {r['source_candidate_id'] for r in registry}])
        save(stage/'summary.json',report)
        (stage/'README.txt').write_text('Authoritative new association registry: working/association_registry.json or matching/association_registry.csv.\nExisting workbook and legacy OCR JSON are exact copies. Existing link CSV preserved as previous_record_links.csv. Fresh OCR fields remain candidate evidence only.\nDo not feed this new registry to old scripts expecting one row per legacy OCR candidate. Do not treat prior algorithmic links as source-validated. Field observations remain unapplied; whole-record validation is incomplete.\n',encoding='utf-8')
        for name in ['working_data.json','working_ocr.json']:require(digest(w/name)==digest(working/name),'Copied snapshot changed.')
        for p in inputs:require(digest(p)==before[str(p)],'Input changed before commit.')
        require(not out.exists(),'Output appeared during merge.');stage.rename(out)
    except BaseException:
        shutil.rmtree(stage,ignore_errors=True);raise
    return report

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('working',type=Path);ap.add_argument('matches',type=Path);ap.add_argument('fresh',type=Path);ap.add_argument('reviews',type=Path);ap.add_argument('output',type=Path);a=ap.parse_args()
    try:print(json.dumps(merge(a.working,a.matches,a.fresh,a.reviews,a.output),indent=2))
    except (ValueError,OSError,KeyError,TypeError) as e:ap.exit(1,'Merge stopped: '+str(e)+'\n')
if __name__=='__main__':main()
