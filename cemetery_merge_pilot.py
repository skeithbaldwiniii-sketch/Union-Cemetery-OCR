"""Merge source-reviewed pilot associations into a NEW JSON working snapshot.
Usage: python cemetery_merge_pilot.py WORKING_DIR MATCH_DIR PILOT_RECORDS_DIR REVIEW.json NEW_WORKING_DIR NEW_MATCH_DIR
Standard library only. Preserves original extraction objects, input files, and prior review decisions.
"""
import argparse,collections,copy,csv,datetime,difflib,hashlib,json,re
from pathlib import Path


def load(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def fingerprint(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=True).encode()).hexdigest()
def save(path,value):path.write_text(json.dumps(value,indent=2,ensure_ascii=False),encoding='utf-8')
def identifier(value):
    if value is None:return ''
    if isinstance(value,(int,float)) and int(value)==value:return str(int(value))
    return str(value).strip()
def csv_rows(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write_csv(path,rows,columns):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=columns);writer.writeheader();writer.writerows(rows)
def norm(value):
    text=re.split(r'\b(?:Dath|Deathi|Dealh|ASe|Agc|Age|Birth|Burial|Bunal|Death|Bwial|Died|Ded|Cause|TS|IB)\s*[:;]',str(value or ''),maxsplit=1,flags=re.I)[0]
    text=re.sub(r'^(?:(?:Dr|Mrs|Mr|Miss|Rev|Capt|Col)\.?\s+)+','',text,flags=re.I)
    return re.sub('[^a-z0-9]','',text.lower())
def person_name(p):return ' '.join(str(p['selected'].get(k) or '') for k in ['First Name/Initial','Middle Name/Initial','Last Name'])


BOOK_SHA256='3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de'
# Exact source-entry bindings checked after visual review. Original extraction
# fingerprints guard against ID drift; numeric ID similarity is never used.
BINDINGS=json.loads('{"T-P054-011":{"candidate_id":"A-00828","excel_row":895,"expected_working_lot":"126","original_record_sha256":"37fc8403de02a1782044c93075493b1aff396bc8b60d871df3917241464bce7d"},"T-P054-013":{"candidate_id":"A-00830","excel_row":897,"expected_working_lot":"126","original_record_sha256":"4d88616f5c622748a7b378ccf123b5e9b4e0177c691a8958fc6fb3be71275165"},"T-P054-014":{"candidate_id":"A-00831","excel_row":898,"expected_working_lot":"126","original_record_sha256":"a860124ec17b291c2cf350fdd4d185420e63327f07638609daaa662506816a85"},"T-P054-015":{"candidate_id":"A-00832","excel_row":899,"expected_working_lot":"126","original_record_sha256":"ef9d318f7bb29d93dfbf9964532a12305b8b649413f49444d1d4bb8f26f560e0"},"T-P054-016":{"candidate_id":"A-00833","excel_row":900,"expected_working_lot":"126","original_record_sha256":"114838ec09fbced4a17d067d398d9f8000572fc3bae2bed8a7a5606cca3c8a63"},"T-P054-017":{"candidate_id":"A-00834","excel_row":901,"expected_working_lot":"126","original_record_sha256":"8c56081461b683527b28dc70209507ed5796e67924ab43040418a839db5917fc"},"T-P106-005":{"candidate_id":"A-01782","excel_row":1881,"expected_working_lot":"25","original_record_sha256":"b469ec4df21977cee1940ff4ffcecc9d20047b8253ddb1912ad24a82ec607620"},"T-P106-006":{"candidate_id":"A-01783","excel_row":1882,"expected_working_lot":"25","original_record_sha256":"0f5e394b545326b2af8c6bece41467a22f16144342899b23fbc593e4ec7d6e3b"},"T-P106-007":{"candidate_id":"A-01784","excel_row":1883,"expected_working_lot":"25","original_record_sha256":"e41022db0b938ddbb8e1d42e01750f2afd20ba58aee21f37205029bf20f63b6e"},"T-P106-008":{"candidate_id":"A-01785","excel_row":1884,"expected_working_lot":"25","original_record_sha256":"04816576c5ab9799032e33e8afe9c01656a7a5956a4dea859d0907de4c5e6a3b"},"T-P106-009":{"candidate_id":"A-01786","excel_row":1885,"expected_working_lot":"25","original_record_sha256":"8e1cb6a4bc293d1d738c92ce909db178e1f8dcc030b62aa336ff861607272494"},"T-P106-012":{"candidate_id":"A-01789","excel_row":1888,"expected_working_lot":"25","original_record_sha256":"d9298226ffc9a455bc85e1f255eab28b7711ff32331acedf8480ba4b1f9b0055"},"T-P106-013":{"candidate_id":"A-01790","excel_row":1889,"expected_working_lot":"25","original_record_sha256":"0b212710c5955e4cc74e19a07d7aa340e80b9eb465b0bb0e39d801f5fbce9b77"},"T-P106-014":{"candidate_id":"A-01791","excel_row":1890,"expected_working_lot":"25","original_record_sha256":"a4766748f024fa71c8029e01b18ec2a5d71cbd8333fb772e5477adf874da10a0"},"T-P106-015":{"candidate_id":"A-01792","excel_row":1891,"expected_working_lot":"239","original_record_sha256":"98f5ee120fb0f00d31717d522eecc7c2539411f73b9c78ebf9f9721470e9f490"},"T-P106-016":{"candidate_id":"A-01793","excel_row":1892,"expected_working_lot":"239","original_record_sha256":"6e99df2972e17db5235d197f1b9cba1d55d5d60bb7b4dc2598fb66b2cb63a600"},"T-P150-004":{"candidate_id":"A-02562","excel_row":2691,"expected_working_lot":"359","original_record_sha256":"7a919c965121ee3a8bbb1e58587912b3e4738a07597c1fe0db4ce533a030f945"},"T-P150-005":{"candidate_id":"A-02563","excel_row":2692,"expected_working_lot":"359","original_record_sha256":"6e90f20c329ba7d4b7ff03d3e622aad1813ba3f387c320a641d73dc745d0801d"},"T-P150-006":{"candidate_id":"A-02564","excel_row":2693,"expected_working_lot":"359","original_record_sha256":"1e2b56e3c060385981b03a38c212ff24994a01f0bf2a394122e7d579e0af8647"},"T-P150-007":{"candidate_id":"A-02565","excel_row":2694,"expected_working_lot":"359","original_record_sha256":"73d4d269029a798a225ff3dee7914aa1b6de1a369b6e51306bc95be295dd456e"},"T-P150-008":{"candidate_id":"A-02566","excel_row":2695,"expected_working_lot":"359","original_record_sha256":"f110f3e18b7ecd9f8918fce82041937477b9986be1957a6ce1ee3f8924377925"},"T-P150-009":{"candidate_id":"A-02567","excel_row":2696,"expected_working_lot":"359","original_record_sha256":"687120ceaefb2077ab0a782a589fa3cfd4f5943b32a4018603aebfb253305faa"},"T-P150-010":{"candidate_id":"A-02568","excel_row":2697,"expected_working_lot":"359","original_record_sha256":"62de0fbf237dbfd79158bfc85b5bffd0288fb932cb59a269fec6298ca1e75bb0"},"T-P150-011":{"candidate_id":"A-02569","excel_row":2698,"expected_working_lot":"359","original_record_sha256":"ea9d4f0df6adaf306d135b5eba2b7009a61289ad6e214851818d56cf34b61f4d"},"T-P150-012":{"candidate_id":"A-02570","excel_row":2699,"expected_working_lot":"359","original_record_sha256":"100dbffbfbd7809270e7d89144c335ca80df04ba4699806f9a965267c837aab8"},"T-P150-013":{"candidate_id":"A-02571","excel_row":2700,"expected_working_lot":"359","original_record_sha256":"1b9d9f15138336ee1d9a9073d267c2b55bb3aafbf5d7f52e93c86f7fbb7548de"},"T-P150-014":{"candidate_id":"A-02572","excel_row":2701,"expected_working_lot":"359","original_record_sha256":"56a63e0851bd2390b4357565598e879ef35e616e862f55208b56c00e0b9e979e"}}')
FIELD_CORRECTIONS=[dict(excel_row=897,field='Burial',before='11/16/1886',after='1886-11-26',candidate_id='A-00830',fresh_candidate_id='T-P054-013',pdf_page=54),dict(excel_row=1885,field='First Name/Initial',before='Henrieta',after='Henrietta',candidate_id='A-01786',fresh_candidate_id='T-P106-009',pdf_page=106)]


def validate_and_apply(data,ocr,links,pilot_records,review):
    """Validate the complete scope before mutating in-memory copies."""
    if review['review_version']!='1.0-pilot-source-review' or review['source_pdf_sha256']!=BOOK_SHA256:
        raise ValueError('Unexpected source review version or PDF.')
    if len(review['associations'])!=len(BINDINGS):raise ValueError('The reviewed association inventory changed.')
    people={p['excel_row']:p for p in data['people']};by_id={o['original_extraction']['candidate_id']:o for o in ocr};fresh={r['candidate_id']:r for r in pilot_records};link_index={x['candidate_id']:x for x in links}
    if len(people)!=len(data['people']) or len(by_id)!=len(ocr) or len(fresh)!=len(pilot_records) or len(link_index)!=len(links):
        raise ValueError('Duplicate record IDs or workbook rows.')
    if set(link_index)!=set(by_id):raise ValueError('Existing link inventory differs from working OCR.')
    prior={x['candidate_id']:int(x['excel_row']) for x in links if x['excel_row']}
    if len(set(prior.values()))!=len(prior):raise ValueError('Existing links are not one-to-one.')
    if not set(prior.values()).issubset(people):raise ValueError('An existing link refers to an unknown workbook row.')
    scope=[];seen_rows=set();seen_old=set();seen_fresh=set()
    for association in review['associations']:
        cid=association['candidate_id'];binding=BINDINGS.get(cid)
        if not binding or association['status']!='source_entry_association_supported':raise ValueError('Unrecognized or unsupported reviewed association: '+cid)
        old=binding['candidate_id'];row=int(association['excel_row']);r=fresh[cid];o=by_id[old];p=people[row];original=o['original_extraction']
        if row!=binding['excel_row'] or fingerprint(original)!=binding['original_record_sha256']:
            raise ValueError('Legacy binding evidence changed: '+cid)
        evidence={k:r[k] for k in ['pdf_page','page_entry_index','raw_text','bbox']}
        if fingerprint(evidence)!=association['source_evidence_sha256']:raise ValueError('Fresh source evidence changed: '+cid)
        if identifier(o['working_lot'])!=binding['expected_working_lot'] or o.get('lot_review'):
            raise ValueError('An existing lot decision conflicts with the reviewed binding: '+old)
        if old in prior or row in prior.values():raise ValueError('Reviewed target is already linked; no reassignment allowed.')
        if old in seen_old or cid in seen_fresh or row in seen_rows:raise ValueError('Duplicate target in review scope.')
        seen_old.add(old);seen_fresh.add(cid);seen_rows.add(row)
        expected=(identifier(association['source_lot']),identifier(association['source_site']))
        if (identifier(r['lot']),identifier(r['site']))!=expected or (identifier(p['selected']['Lot']),identifier(p['selected']['Site']))!=expected:
            raise ValueError('Fresh/workbook location differs from the reviewed location: '+cid)
        if identifier(original['site'])!=expected[1] or original['pdf_page']!=r['pdf_page'] or r['pdf_page']!=association['pdf_page']:
            raise ValueError('Original site or page differs from the reviewed source entry: '+old)
        if r['lot_division']!=association['source_division']:raise ValueError('Lot division differs from reviewed source.')
        scope.append((association,binding))
    for correction in FIELD_CORRECTIONS:
        p=people[correction['excel_row']];field=correction['field']
        if p['selected'][field]!=correction['before'] or field in p['reviews']:
            raise ValueError('Field already changed or reviewed: row '+str(p['excel_row'])+' '+field)
        findings=[f for f in review['field_findings'] if f['excel_row']==p['excel_row'] and f['field']==field and f['source_value']==correction['after']]
        if len(findings)!=1:raise ValueError('Expected source-confirmed field finding is missing.')
    stamp=datetime.datetime.now(datetime.timezone.utc).isoformat();audit=[];field_audit=[]
    for association,binding in scope:
        cid=association['candidate_id'];old=binding['candidate_id'];o=by_id[old];p=people[association['excel_row']]
        entry=copy.deepcopy(association);entry.update(legacy_candidate_id=old,previous_working_lot=o['working_lot'],previous_working_division=o.get('working_lot_division',o['original_extraction'].get('lot_division','')),applied=True,reviewed_at=stamp)
        o['working_lot']=association['source_lot'];o['working_gis_lot_key']='A-'+identifier(association['source_lot']);o['working_lot_division']=association['source_division']
        o['lot_review']=dict(decision_id='pilot-lot:'+old,pdf_page=association['pdf_page'],note='Source heading and entry association checked visually; fresh OCR retained separately.')
        o['link_review']=dict(decision_id='pilot-link:'+old,excel_row=association['excel_row'],fresh_candidate_id=cid,status='source_entry_association_supported',source_pdf_sha256=BOOK_SHA256,source_evidence_sha256=association['source_evidence_sha256'],scope=association['scope'],reviewed_at=stamp)
        o['fresh_evidence_id']=cid
        p.setdefault('source_supported_associations',[]).append(copy.deepcopy(o['link_review']));p['record_status']='partially_reviewed'
        link=link_index[old];link.update(lot=o['working_lot'],lot_division=o['working_lot_division'],excel_row=association['excel_row'],status='candidate_link_unverified',lot_review_applied=True,
                                      name_similarity=round(difflib.SequenceMatcher(None,norm(o['original_extraction']['name_raw']),norm(person_name(p))).ratio(),4),
                                      link_review_status='source_entry_association_supported',review_evidence_candidate_id=cid)
        audit.append(entry)
    for correction in FIELD_CORRECTIONS:
        p=people[correction['excel_row']];field=correction['field'];p['selected'][field]=correction['after']
        event=dict(target='working_person',excel_row=p['excel_row'],field=field,before=correction['before'],after=correction['after'],decision_id='pilot-field:'+str(p['excel_row'])+':'+field,
                   candidate_id=correction['candidate_id'],fresh_candidate_id=correction['fresh_candidate_id'],pdf_page=correction['pdf_page'],reviewed_at=stamp,reviewer='assistant',source_pdf_sha256=BOOK_SHA256,
                   note='Printed source checked visually; original workbook value retained in original/changes.')
        if field=='Burial':
            event['normalized_before']=copy.deepcopy(p['normalized_dates'][field]);p['normalized_dates'][field]=dict(value=correction['after'],precision='day',status='valid');event['normalized_after']=copy.deepcopy(p['normalized_dates'][field])
        p['reviews'][field]=dict(decision_id=event['decision_id'],batch='reviewed_fresh_pilot_001',action='source_confirmed_correction',status='source_verified_field',candidate_id=correction['candidate_id'],fresh_candidate_id=correction['fresh_candidate_id'],pdf_page=correction['pdf_page'],selected_raw=correction['after'],normalized=correction['after'],note=event['note'],reviewed_at=stamp)
        p['record_status']='partially_reviewed';data['changes'].append(event);field_audit.append(event)
    data.setdefault('source_supported_associations',[]).extend(audit);data.setdefault('source_field_review_history',[]).extend(field_audit)
    data['summary']['reviewed_date_fields']=sum(f in ['Birthday','Death Day','Burial'] for p in data['people'] for f in p['reviews'])
    data['summary']['unique_review_items']+=len(field_audit)
    data['summary']['people_with_reviewed_fields']=sum(bool(p['reviews']) for p in data['people'])
    data['summary']['working_person_changes']=sum(c['target']=='working_person' for c in data['changes'])
    data['summary']['date_value_changes']+=1
    data['summary']['source_supported_associations']=len(data['source_supported_associations'])
    return audit,field_audit,prior


def merge(working,matches,pilot,review_path,new_working,out):
    paths=[p.resolve() for p in [working,matches,pilot,new_working,out]]
    if len(set(paths))!=len(paths):raise ValueError('Use distinct input and output directories.')
    for directory in [new_working,out]:
        if directory.exists() and any(directory.iterdir()):raise ValueError('Choose new or empty output directories.')
    review=load(review_path);current_summary=load(matches/'summary.json');pilot_summary=load(pilot/'summary.json')
    files=[working/'working_data.json',working/'working_ocr.json',matches/'record_links.csv',matches/'summary.json',pilot/'candidate_records.json',pilot/'summary.json',review_path]
    before={str(p):digest(p) for p in files}
    for name in ['working_data.json','working_ocr.json']:
        if digest(working/name)!=current_summary['input_sha256'][name]:raise ValueError('Working snapshot changed since matching: '+name)
    expected=[(working/'working_data.json','target_working_data_sha256'),(working/'working_ocr.json','target_working_ocr_sha256'),(matches/'record_links.csv','target_existing_links_sha256')]
    for path,key in expected:
        if digest(path)!=review[key]:raise ValueError('Source review belongs to a different working snapshot or link run: '+key)
    if pilot_summary['parser_version']!='fresh-pilot-1.1-raw-age-preserved' or pilot_summary['source_pdf_sha256']!=BOOK_SHA256:
        raise ValueError('Use the completed v2 pilot parsing run.')
    for filename,path in [('working_data.json',working/'working_data.json'),('working_ocr.json',working/'working_ocr.json'),('record_links.csv',matches/'record_links.csv')]:
        values=[v for k,v in pilot_summary['input_sha256'].items() if k.replace('\\','/').rsplit('/',1)[-1]==filename]
        if values!=[digest(path)]:raise ValueError('Pilot comparison used different inputs: '+filename)
    data=load(working/'working_data.json');ocr=load(working/'working_ocr.json');links=csv_rows(matches/'record_links.csv');fresh=load(pilot/'candidate_records.json')
    original_data=copy.deepcopy(data);original_ocr=copy.deepcopy(ocr)
    original_reviews={(p['excel_row'],field):copy.deepcopy(value) for p in data['people'] for field,value in p['reviews'].items()}
    old_map={x['candidate_id']:int(x['excel_row']) for x in links if x['excel_row']}
    if len(old_map)!=current_summary['provisional_links_now']:raise ValueError('Existing link count differs from summary.')
    audit,field_audit,preserved=validate_and_apply(data,ocr,links,fresh,review)
    by_row={p['excel_row']:p for p in data['people']};by_id={o['original_extraction']['candidate_id']:o for o in ocr}
    new_map={x['candidate_id']:int(x['excel_row']) for x in links if x['excel_row']}
    if len(set(new_map.values()))!=len(new_map):raise ValueError('Merge would create duplicate workbook links.')
    changed=[cid for cid,row in old_map.items() if new_map.get(cid)!=row]
    if changed:raise ValueError('Merge would change existing links.')
    for (row,field),value in original_reviews.items():
        if by_row[row]['reviews'].get(field)!=value:raise ValueError('A saved review decision changed.')
    for old,new in zip(original_ocr,ocr):
        if old['original_extraction']!=new['original_extraction']:raise ValueError('Original extraction evidence changed.')
    for old,new in zip(original_data['people'],data['people']):
        if old['original']!=new['original'] or old['original_types']!=new['original_types']:raise ValueError('Original workbook values changed.')
    for link in links:
        link.setdefault('link_review_status','unreviewed');link.setdefault('review_evidence_candidate_id','')
        if link['excel_row']:
            o=by_id[link['candidate_id']];p=by_row[int(link['excel_row'])]
            if identifier(o['working_lot'])!=identifier(p['selected']['Lot']) or identifier(o['original_extraction']['site'])!=identifier(p['selected']['Site']):raise ValueError('Linked working locations disagree.')
    dates=[]
    for cid,row in new_map.items():
        p=by_row[row];r=by_id[cid]['original_extraction']
        for field in ['Birthday','Death Day','Burial']:
            n=p['normalized_dates'][field];a=n['value'];b=r.get(field) or None;reviewed=p['reviews'].get(field)
            result='invalid_working_value' if n['status'] not in ['valid','blank'] else 'both_blank' if not a and not b else 'agree' if a==b else 'ocr_missing_or_unparsed' if not b else 'working_value_blank' if not a else 'different'
            dates.append(dict(candidate_id=cid,pdf_page=r['pdf_page'],excel_row=row,name_raw=r['name_raw'],field=field,working_selected=p['selected'][field],working_normalized=a or '',ocr_candidate=b or '',comparison=result,review_status=reviewed['status'] if reviewed else 'unreviewed',decision_id=reviewed['decision_id'] if reviewed else ''))
    pending=[r for r in dates if not r['decision_id'] and r['comparison'] not in ['agree','both_blank']]
    review_link_changes=[]
    for p in data['people']:
        for field,value in p['reviews'].items():
            cid=value.get('candidate_id')
            if cid and new_map.get(cid)!=p['excel_row']:review_link_changes.append(dict(excel_row=p['excel_row'],field=field,candidate_id=cid,new_excel_row=new_map.get(cid,''),decision_id=value['decision_id']))
    if review_link_changes:raise ValueError('A reviewed field would refer to a different linked entry.')
    date_count=sum(f in ['Birthday','Death Day','Burial'] for row,f in original_reviews)
    summary=dict(merge_version='1.0-reviewed-pilot',workbook_rows=len(data['people']),ocr_candidates=len(ocr),provisional_links_before=len(old_map),provisional_links_now=len(new_map),new_source_supported_associations=len(audit),previous_links_changed_or_lost=len(changed),
                 unlinked_workbook_rows=len(data['people'])-len(new_map),unmatched_or_ambiguous_candidates=len(ocr)-len(new_map),duplicate_candidate_links=0,
                 existing_reviewed_date_fields_preserved=date_count,reviewed_date_fields_now=data['summary']['reviewed_date_fields'],reviewed_fields_with_changed_links=0,working_field_corrections=len(field_audit),working_ocr_location_corrections=len(audit),
                 date_comparison_counts=dict(collections.Counter(r['comparison'] for r in dates)),pending_unreviewed_date_comparisons=len(pending),original_files_modified=False,whole_records_validated=0,validation_complete=False,
                 comparison_rules_version='1.0-conservative-name-cleanup',previous_links_sha256=digest(matches/'record_links.csv'),source_input_sha256=current_summary['input_sha256'],
                 source_review_sha256=digest(review_path),fresh_candidate_records_sha256=digest(pilot/'candidate_records.json'),working_snapshot_format='JSON only; original workbook, extraction objects and SQLite unchanged',
                 note='27 source-reviewed associations were bound explicitly to existing v4 entries. Only reviewed source-backed location/field changes were applied. Raw fresh OCR is stored separately; unreviewed fresh field values were not imported. Existing link maps and prior reviews were preserved.')
    for path in files:
        if digest(path)!=before[str(path)]:raise ValueError('An input changed during the merge.')
    new_working.mkdir(parents=True,exist_ok=True);out.mkdir(parents=True,exist_ok=True)
    save(new_working/'working_data.json',data);save(new_working/'working_ocr.json',ocr)
    (new_working/'fresh_pilot_candidates.json').write_bytes((pilot/'candidate_records.json').read_bytes())
    (new_working/'pilot_source_review.json').write_bytes(review_path.read_bytes())
    save(new_working/'pilot_association_audit.json',audit);save(new_working/'pilot_field_corrections.json',field_audit)
    summary['input_sha256']={name:digest(new_working/name) for name in ['working_data.json','working_ocr.json']}
    save(new_working/'summary.json',summary);save(out/'summary.json',summary)
    save(out/'pilot_association_audit.json',audit);save(out/'pilot_field_corrections.json',field_audit)
    write_csv(out/'record_links.csv',links,list(links[0]));write_csv(out/'new_links.csv',[x for x in links if x['candidate_id'] not in old_map and x['excel_row']],list(links[0]))
    write_csv(out/'changed_previous_links.csv',[],['candidate_id','previous_excel_row','new_excel_row'])
    write_csv(out/'review_link_changes.csv',[],['excel_row','field','candidate_id','new_excel_row','decision_id'])
    write_csv(out/'date_comparison.csv',dates,list(dates[0]));write_csv(out/'pending_unreviewed_dates.csv',pending,list(dates[0]))
    used=set(new_map.values());unlinked=[dict(excel_row=p['excel_row'],plat=p['selected']['Plat'],lot=p['selected']['Lot'],site=p['selected']['Site'],name=person_name(p)) for p in data['people'] if p['excel_row'] not in used]
    write_csv(out/'unlinked_workbook_rows.csv',unlinked,['excel_row','plat','lot','site','name'])
    coverage=[]
    for page in sorted({int(x['pdf_page']) for x in links}):
        page_links=[x for x in links if int(x['pdf_page'])==page]
        coverage.append(dict(pdf_page=page,candidates=len(page_links),provisional_links=sum(bool(x['excel_row']) for x in page_links),unknown_lot=sum(identifier(x['lot'])=='' for x in page_links),unknown_site=sum(identifier(x['site'])=='' for x in page_links)))
    write_csv(out/'page_coverage.csv',coverage,['pdf_page','candidates','provisional_links','unknown_lot','unknown_site'])
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['working','matches','pilot','review','new_working','output']:parser.add_argument(name,type=Path)
    a=parser.parse_args()
    try:print(json.dumps(merge(a.working,a.matches,a.pilot,a.review,a.new_working,a.output),indent=2))
    except (OSError,ValueError,KeyError,IndexError) as error:parser.exit(1,f'Pilot merge stopped: {error}\n')
if __name__=='__main__':main()
