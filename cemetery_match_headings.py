"""Rematch reviewed working data without changing any source or review files.
Usage: python cemetery_match_headings.py WORKING_DATA_DIR V4_RUN PREVIOUS_MATCH_DIR NEW_WORKING_DIR NEW_MATCH_DIR
Requires Python standard library only. Matches remain provisional.
"""
import argparse,collections,csv,difflib,hashlib,json,re
from pathlib import Path


def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def comparison_name(v):
    text=str(v or '')
    text=re.split(r'\b(?:Dath|Deathi|Dealh|ASe|Agc|Age|Birth|Burial|Bunal|Death|Bwial|Died|Ded|Cause|TS|IB)\s*[:;]',text,maxsplit=1,flags=re.I)[0]
    return re.sub(r'^(?:(?:Dr|Mrs|Mr|Miss|Rev|Capt|Col)\.?\s+)+','',text,flags=re.I).strip()
def norm(v):return re.sub('[^a-z0-9]','',comparison_name(v).lower())
def identifier(v):
    if v is None:return ''
    if isinstance(v,(float,int)) and int(v)==v:return str(int(v))
    return str(v).strip()
def csv_rows(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(p,rows,headers):
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=headers);w.writeheader();w.writerows(rows)



# Explicit scopes visually checked against Book I, PDF pages 37, 38, 142, 158,
# 160 and 188. These are source-heading readings, not whole-person validation.
HEADING_RULES = json.loads('[{"candidate_id":"A-00505","pdf_page":37,"expected_lot":null,"lot":"80","division":"","record_sha256":"e2bf48bc0dd66e2a62032a221a64b41adb272c09ef228f2d40629024bff1c4d0"},{"candidate_id":"A-00506","pdf_page":37,"expected_lot":null,"lot":"80","division":"","record_sha256":"a9c030749a12776e9b76927460eb6c7ea2249c1c6386373f08ee179f2d01e7e4"},{"candidate_id":"A-00507","pdf_page":37,"expected_lot":null,"lot":"80","division":"","record_sha256":"49236944894f06bace9a35216252af2179dceb1b68236792afd12fac76e4b74d"},{"candidate_id":"A-00512","pdf_page":37,"expected_lot":null,"lot":"82","division":"E","record_sha256":"c8fffbe668cae032cf16f7a460cb36a8c39b16e089b85a182b4639d0e3c6c677"},{"candidate_id":"A-00513","pdf_page":37,"expected_lot":null,"lot":"82","division":"E","record_sha256":"ba45ab8dbbf2a4fe521cf7f4ccbc7d52633897c027db610e5eb3669d646d30f6"},{"candidate_id":"A-00514","pdf_page":37,"expected_lot":null,"lot":"82","division":"E","record_sha256":"e7e4edbce84f2d71a3e81190e15222ae8c723c93c288eb4898ce9262a920d3ce"},{"candidate_id":"A-00515","pdf_page":37,"expected_lot":null,"lot":"82","division":"E","record_sha256":"6e9a11f55b6c8cf7462e0917a1e9a85e5b78c8b51112e7938d2a0e1f3897703e"},{"candidate_id":"A-00516","pdf_page":37,"expected_lot":null,"lot":"82","division":"E","record_sha256":"0a801cca6f25d16e6dbd838c261cd6961d43efceec2aa7ad81e7c8a64b8ff5c1"},{"candidate_id":"A-00527","pdf_page":38,"expected_lot":null,"lot":"84","division":"","record_sha256":"9dad50c96ec886c01e72829965d693e26649d20e75765767a71209d2c8a92c7d"},{"candidate_id":"A-00528","pdf_page":38,"expected_lot":null,"lot":"84","division":"","record_sha256":"67c532aea829d09580da6d855be3faebefd82ac6c7ae9274de1fb35827fa4388"},{"candidate_id":"A-00529","pdf_page":38,"expected_lot":null,"lot":"84","division":"","record_sha256":"227245d89dcc8ec6c162e1c3e33e53152fda1a0deddaf168abc2cc60255bdb93"},{"candidate_id":"A-00530","pdf_page":38,"expected_lot":null,"lot":"84","division":"","record_sha256":"90ca516427860dbc6e4a9239a598ab7b96ecd0a29a4b4b2966179886d923174d"},{"candidate_id":"A-00531","pdf_page":38,"expected_lot":null,"lot":"84","division":"","record_sha256":"5575ae62285ec25f35e8c7edda9161e8b8ad8ab72e36296ed91b76ada36b465a"},{"candidate_id":"A-00532","pdf_page":38,"expected_lot":null,"lot":"84","division":"","record_sha256":"7237bd1a96ef4905e4144cb980a86567b2f6388b2209d492dc8d9868f904d84b"},{"candidate_id":"A-00533","pdf_page":38,"expected_lot":null,"lot":"84","division":"","record_sha256":"63e56bb1ec1111de4d4e9cb696d91f9c8ccd1c4dc4a007c02035dc54a7faa173"},{"candidate_id":"A-00534","pdf_page":38,"expected_lot":null,"lot":"84","division":"","record_sha256":"4dbac33269d1ea2abc0d6a2aa8c016a9b2e9e73173d385e118c33b0b76fa8347"},{"candidate_id":"A-00535","pdf_page":38,"expected_lot":null,"lot":"84","division":"","record_sha256":"b3a225f76d8b88cb38fb5c27c59370fbfe0086c2446142202d685661e8eba2c1"},{"candidate_id":"A-00536","pdf_page":38,"expected_lot":null,"lot":"84","division":"","record_sha256":"c8ceb927b5c4334e1e70351868e35255587f714b5d56e6aa6abffdd7082f8b3d"},{"candidate_id":"A-00537","pdf_page":38,"expected_lot":null,"lot":"84","division":"","record_sha256":"50b47629171bec2d9f77cda0fa6041fbb6c4668091ff976e638e7390a54ef547"},{"candidate_id":"A-02420","pdf_page":142,"expected_lot":null,"lot":"341","division":"W","record_sha256":"a03542da46a47c664ee6a8a1c0e30579c0adeebce06815f8fa6c18a8754c49bd"},{"candidate_id":"A-02421","pdf_page":142,"expected_lot":null,"lot":"341","division":"W","record_sha256":"e3ef8a4ba207269902c74184bb676c9fc9da6efc2282cbd4953f4a6789a937f0"},{"candidate_id":"A-02422","pdf_page":142,"expected_lot":null,"lot":"341","division":"W","record_sha256":"d20134dff1018d5efcffe2732d8a0f8d21ef3d0c2d4f71dddd84b9a366592a4f"},{"candidate_id":"A-02423","pdf_page":142,"expected_lot":null,"lot":"341","division":"W","record_sha256":"360b475dc348a66e7d045226f405bc773fc2cca953575cd1f429157d527026f3"},{"candidate_id":"A-02424","pdf_page":142,"expected_lot":null,"lot":"341","division":"W","record_sha256":"bac065abb489f4fe5e70f867a15b1fcb2146145e27e1956ebfaf8048fbeb6856"},{"candidate_id":"A-02425","pdf_page":142,"expected_lot":null,"lot":"341","division":"W","record_sha256":"32655fcba1fd755c61bd382d59aa35582c8963018933e27018da37f94daeb9eb"},{"candidate_id":"A-02426","pdf_page":142,"expected_lot":"142","lot":"342","division":"","record_sha256":"d2954b8467eee8079228f2f4719edb7b41c96c7b0965f52c4b75642738577532"},{"candidate_id":"A-02427","pdf_page":142,"expected_lot":"142","lot":"342","division":"","record_sha256":"13553738148ed595347d9c982da07a03778317e5869b19be12c3035336ce1730"},{"candidate_id":"A-02428","pdf_page":142,"expected_lot":"142","lot":"342","division":"","record_sha256":"23419a7f643392f94c7d8f13e3eab1fbc1d4e078790dcd9fafeac2b6c6ee6570"},{"candidate_id":"A-02716","pdf_page":158,"expected_lot":null,"lot":"385","division":"","record_sha256":"91e7769481b17d9e51c72b4940c2369a4ad18170162d09ea8bc420fe1b61ffca"},{"candidate_id":"A-02717","pdf_page":158,"expected_lot":null,"lot":"385","division":"","record_sha256":"591b1ffdc21357ca4301f6940ab61e684ff0b5dda434b57963f857ccb4bc2bdc"},{"candidate_id":"A-02718","pdf_page":158,"expected_lot":null,"lot":"385","division":"","record_sha256":"b16ee36df93ed9c427504477968fcf1cb47a7c2d356582770a80c7cfa128ea8e"},{"candidate_id":"A-02719","pdf_page":158,"expected_lot":null,"lot":"385","division":"","record_sha256":"d2b93614d960af1eaf60bab9c78b09818f8f4c1d54ce9885fabfd69bb95eddb0"},{"candidate_id":"A-02720","pdf_page":158,"expected_lot":null,"lot":"385","division":"","record_sha256":"c54a5bb806633a25faf48de0c6775d07f66949f9e9b2478f73c9d66936db394a"},{"candidate_id":"A-02721","pdf_page":158,"expected_lot":null,"lot":"385","division":"","record_sha256":"5bc2a62f9f1cd5c0efeec59a620e3fae663aa2a7a9023ccd83187c41cdc39d50"},{"candidate_id":"A-02722","pdf_page":158,"expected_lot":null,"lot":"385","division":"","record_sha256":"5b7cb8df8295778ad8ed59e461e69aee44232a43d5e0e5ec9fe4e382f30fe22b"},{"candidate_id":"A-02723","pdf_page":158,"expected_lot":null,"lot":"385","division":"","record_sha256":"7b2a05363b0bea8623b6ac6ddd0fc08a8e4655bbd7b266cd1a6eea5fb4d14468"},{"candidate_id":"A-02724","pdf_page":158,"expected_lot":null,"lot":"385","division":"","record_sha256":"9d22402972a76ee61c56907d13f705778cce847c23f6b630c7860d60464e819b"},{"candidate_id":"A-02725","pdf_page":158,"expected_lot":null,"lot":"385","division":"","record_sha256":"6b8949661a811dbc7d37a11f76a452ea9b8d060bbc329cc67d597bbacff84f8c"},{"candidate_id":"A-02747","pdf_page":160,"expected_lot":null,"lot":"389","division":"","record_sha256":"d869d88828f3841f7fec4103c1b1271d0646e38b8c8da4e670fa1f82f18d023d"},{"candidate_id":"A-02748","pdf_page":160,"expected_lot":null,"lot":"389","division":"","record_sha256":"d498284c0e89fa8adad2b5211e6cf6a899c90edd77ebd6f5bf43cfe347fe762b"},{"candidate_id":"A-02749","pdf_page":160,"expected_lot":null,"lot":"389","division":"","record_sha256":"3b74523194abe8c645c92dacf210719eee80dab467a16887da2565a9fc258039"},{"candidate_id":"A-02750","pdf_page":160,"expected_lot":null,"lot":"389","division":"","record_sha256":"4842e6c695786637e627db66700ee57a8ecccaab5a45a8902dbb55530312f515"},{"candidate_id":"A-02751","pdf_page":160,"expected_lot":null,"lot":"389","division":"","record_sha256":"388de76b77b7f8a391ccbf1d5bedb8c8868faa6b3711a28f9f86e1da5f98907d"},{"candidate_id":"A-02752","pdf_page":160,"expected_lot":null,"lot":"389","division":"","record_sha256":"d6897a5c9bdb0c69fabedc16fdf7039fd075e63b49afc48600d76ab6282816c4"},{"candidate_id":"A-02753","pdf_page":160,"expected_lot":null,"lot":"389","division":"","record_sha256":"088e338debe8abe61a4e71500a1048318bdd64f2006a6b40b459d2bc31878dac"},{"candidate_id":"A-02754","pdf_page":160,"expected_lot":null,"lot":"389","division":"","record_sha256":"c6113f9cebc8e25c2229e0086d40bf8d720b674c7614f0f41444723e716ab695"},{"candidate_id":"A-02755","pdf_page":160,"expected_lot":null,"lot":"389","division":"","record_sha256":"6f188a6ba99e1b0a3196f79207642e39651d29fcf83d54e1efbe30cfa7f8cbf5"},{"candidate_id":"A-03227","pdf_page":188,"expected_lot":"451","lot":"458","division":"E","record_sha256":"354199d1a8f3d7932fc8eb308299da5a071e8cbe9c029155be2c03dfefa47e9d"},{"candidate_id":"A-03228","pdf_page":188,"expected_lot":"451","lot":"458","division":"E","record_sha256":"9839ed45981cb6b40f68b9ea18a68615836d383b185c1ed26fe99298ca2eefa2"},{"candidate_id":"A-03229","pdf_page":188,"expected_lot":"451","lot":"458","division":"E","record_sha256":"959bf19b7fc9afb60b83287b92fdd34e72e5109b9616b025703a89009e60d5e9"},{"candidate_id":"A-03230","pdf_page":188,"expected_lot":null,"lot":"458","division":"W","record_sha256":"28cf2ce7a0c45c8c8542ede31e7cdff9f22e9fc1fa68c1d00391e6d8cd51a83b"},{"candidate_id":"A-03231","pdf_page":188,"expected_lot":null,"lot":"458","division":"W","record_sha256":"e0481c56d2d23971e087cf572a4959c538e0505959848e47d60a158243eb3c1f"},{"candidate_id":"A-03232","pdf_page":188,"expected_lot":null,"lot":"458","division":"W","record_sha256":"7d51daa42902f613a8c3d53bbdfb9344e9e6ce062f1d3a38f46ad80bbd7d07b0"},{"candidate_id":"A-03233","pdf_page":188,"expected_lot":null,"lot":"458","division":"W","record_sha256":"279a04547a545e21edf278bf51ceb0999f419475908ba7216ed12452540b92d2"},{"candidate_id":"A-03234","pdf_page":188,"expected_lot":null,"lot":"458","division":"W","record_sha256":"3b765548b0c93031a205dec69bb9508df61f7d32e0ac56b7e25b6194838c7918"}]')
BOOK_SHA256 = '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de'

def apply_headings(ocr, preserved, old_summary):
    if BOOK_SHA256 not in old_summary['source_sha256'].values():
        raise ValueError('These verified scopes belong to a different source PDF.')
    by_id={o['original_extraction']['candidate_id']:o for o in ocr}
    audit=[]
    for rule in HEADING_RULES:
        cid=rule['candidate_id']
        if cid not in by_id:raise ValueError('Missing heading-scope candidate: '+cid)
        o=by_id[cid];r=o['original_extraction']
        fingerprint=hashlib.sha256(json.dumps(r,sort_keys=True,ensure_ascii=True).encode()).hexdigest()
        if fingerprint!=rule['record_sha256'] or r['pdf_page']!=rule['pdf_page']:
            raise ValueError('Candidate evidence changed: '+cid)
        if o['working_lot']!=rule['expected_lot'] or o.get('lot_review'):
            raise ValueError('Existing lot correction conflicts with this scope: '+cid)
        if cid in preserved:raise ValueError('A targeted record is already linked; review it before changing its lot: '+cid)
        entry=dict(candidate_id=cid,pdf_page=r['pdf_page'],bbox=r['bbox'],name_raw=r['name_raw'],
                   previous_working_lot=o['working_lot'],working_lot=rule['lot'],
                   previous_division=r.get('lot_division',''),working_division=rule['division'],
                   verified_field='printed_lot_heading',verification_method='assistant_visual_reading_of_source_scan',
                   source_pdf_sha256=BOOK_SHA256,original_record_sha256=fingerprint,
                   scope='Explicit candidates on this PDF page only; no continuation propagation',
                   person_link_verified=False)
        audit.append(entry)
        o['working_lot']=rule['lot'];o['working_gis_lot_key']='A-'+rule['lot']
        o['working_lot_division']=rule['division']
        o['lot_review']=dict(decision_id='source-heading:'+cid,note=entry['scope'],
                             pdf_page=r['pdf_page'],verification_method=entry['verification_method'])
    return audit


def match(working,old_run,previous,new_working,out):
    if new_working.exists() and any(new_working.iterdir()):raise ValueError("Choose a new or empty working output directory.")
    paths=[p.resolve() for p in [working,old_run,previous,new_working,out]]
    if len(set(paths))!=len(paths):raise ValueError("Input and output directories must be distinct.")
    if out.exists() and any(out.iterdir()):raise ValueError('Choose a new or empty output directory.')
    data=load(working/'working_data.json');ocr=load(working/'working_ocr.json');old_summary=load(old_run/'summary.json')
    if old_summary.get('parser_version')!='4.0-date-candidates':raise ValueError('Supply the original version 4 extraction run.')
    if data['summary']['source_workbook_sha256'] not in old_summary['source_sha256'].values():raise ValueError('Working workbook provenance differs from extraction.')
    originals=load(old_run/'parsed_records.json')
    if [o['original_extraction'] for o in ocr]!=originals:raise ValueError('Working OCR does not correspond exactly to this extraction run.')
    people=data['people'];by_row={p['excel_row']:p for p in people};by_location=collections.defaultdict(list)
    for p in people:
        s=p['selected'];p['_match_name']=' '.join(str(s.get(k) or '') for k in ['First Name/Initial','Middle Name/Initial','Last Name'])
        by_location[(identifier(s['Plat']),identifier(s['Lot']),identifier(s['Site']))].append(p)
    previous_summary=load(previous/'summary.json')
    for filename,want in previous_summary['input_sha256'].items():
        if hashlib.sha256((working/filename).read_bytes()).hexdigest()!=want:raise ValueError('Working inputs changed since the previous match run.')
    preserved={x['candidate_id']:int(x['excel_row']) for x in csv_rows(previous/'record_links.csv') if x['excel_row']}
    if len(set(preserved.values()))!=len(preserved):raise ValueError('Previous links are not one-to-one.')
    if not set(preserved).issubset({r['candidate_id'] for r in originals}):raise ValueError('Previous links contain unknown candidates.')
    if not set(preserved.values()).issubset(by_row):raise ValueError('Previous links contain unknown workbook rows.')
    audit=apply_headings(ocr,preserved,old_summary)
    used=set(preserved.values());links=[];dates=[]
    for o in ocr:
        r=o['original_extraction'];candidates=by_location[('A',identifier(o['working_lot']),identifier(r['site']))]
        def score(p):return difflib.SequenceMatcher(None,norm(r['name_raw']),norm(p['_match_name'])).ratio()
        ranked=sorted(candidates,key=score,reverse=True);best=ranked[0] if ranked else None
        accepted=best is not None and score(best)>=.82 and (len(ranked)==1 or score(best)-score(ranked[1])>=.10)
        status='candidate_link_unverified' if accepted else 'ambiguous_or_unmatched'
        if r['candidate_id'] in preserved:
            best=by_row[preserved[r['candidate_id']]]
            if best not in candidates:raise ValueError('Previously linked location changed.')
            accepted=True;status='candidate_link_unverified'
        elif accepted and best['excel_row'] in used:accepted=False;status='reserved_or_duplicate_candidate'
        link=dict(candidate_id=r['candidate_id'],pdf_page=r['pdf_page'],lot=o['working_lot'],lot_division=o.get('working_lot_division',r.get('lot_division','')),site=r['site'],name_raw=r['name_raw'],name_for_matching=comparison_name(r['name_raw']),excel_row=best['excel_row'] if accepted else '',name_similarity=round(score(best),3) if best else '',status=status,lot_review_applied=bool(o['lot_review']))
        links.append(link)
        if not accepted:continue
        used.add(best['excel_row'])
        for field in ['Birthday','Death Day','Burial']:
            normalized=best['normalized_dates'][field];manual=normalized['value'];value=r.get(field) or None
            result='invalid_working_value' if normalized['status'] not in ['valid','blank'] else 'both_blank' if not manual and not value else 'agree' if manual==value else 'ocr_missing_or_unparsed' if not value else 'working_value_blank' if not manual else 'different'
            review=best['reviews'].get(field)
            dates.append(dict(candidate_id=r['candidate_id'],pdf_page=r['pdf_page'],excel_row=best['excel_row'],name_raw=r['name_raw'],field=field,working_selected=best['selected'][field],working_normalized=manual or '',ocr_candidate=value or '',comparison=result,review_status=review['status'] if review else 'unreviewed',decision_id=review['decision_id'] if review else ''))
    old_links=csv_rows(previous/'record_links.csv');old_map={x['candidate_id']:int(x['excel_row']) for x in old_links if x['status']=='candidate_link_unverified' and x['excel_row']};new_map={x['candidate_id']:x['excel_row'] for x in links if x['excel_row']}
    if len(set(new_map.values()))!=len(new_map):raise ValueError('Result contains duplicate workbook links.')
    changed_links=[dict(candidate_id=cid,previous_excel_row=row,new_excel_row=new_map.get(cid,'')) for cid,row in old_map.items() if new_map.get(cid)!=row]
    new_links=[x for x in links if x['candidate_id'] not in old_map and x['excel_row']]
    pending_dates=[x for x in dates if not x['decision_id'] and x['comparison'] not in ['agree','both_blank']]
    # Reviewed selections remain authoritative only within their reviewed scope. New link changes
    # are surfaced rather than silently carrying old field reviews to another candidate.
    review_link_changes=[]
    for p in people:
        for field,review in p['reviews'].items():
            cid=review.get('candidate_id')
            if cid and new_map.get(cid)!=p['excel_row']:review_link_changes.append(dict(excel_row=p['excel_row'],field=field,candidate_id=cid,new_excel_row=new_map.get(cid,''),decision_id=review['decision_id']))
    summary={'workbook_rows':len(people),'ocr_candidates':len(ocr),'provisional_links_before':len(old_map),'provisional_links_now':len(new_map),'new_provisional_links':len(new_links),'previous_links_changed_or_lost':len(changed_links),'unlinked_workbook_rows':len(people)-len(used),'unmatched_or_ambiguous_candidates':sum(not x['excel_row'] for x in links),'duplicate_candidate_links':sum(x['status']=='duplicate_candidate_link' for x in links),'reviewed_date_fields_preserved':sum(field in ['Birthday','Death Day','Burial'] for p in people for field in p['reviews']),'reviewed_fields_with_changed_links':len(review_link_changes),'date_comparison_counts':dict(collections.Counter(x['comparison'] for x in dates)),'pending_unreviewed_date_comparisons':len(pending_dates),'original_files_modified':False,'validation_complete':False,'note':'Previous links reserved; thresholds unchanged (.82 similarity, .10 margin); titles and recognized field-label tails removed only from comparison names. Raw names preserved. New links are unverified.'}
    out.mkdir(parents=True,exist_ok=True)
    write(out/'record_links.csv',links,list(links[0]))
    write(out/'new_links.csv',new_links,list(links[0]))
    write(out/'changed_previous_links.csv',changed_links,['candidate_id','previous_excel_row','new_excel_row'])
    unlinked=[dict(excel_row=p['excel_row'],plat=p['selected']['Plat'],lot=p['selected']['Lot'],site=p['selected']['Site'],name=p['_match_name']) for p in people if p['excel_row'] not in used]
    write(out/'unlinked_workbook_rows.csv',unlinked,['excel_row','plat','lot','site','name'])
    write(out/'date_comparison.csv',dates,list(dates[0]))
    write(out/'pending_unreviewed_dates.csv',pending_dates,list(dates[0]))
    write(out/'review_link_changes.csv',review_link_changes,['excel_row','field','candidate_id','new_excel_row','decision_id'])
    page_summary=[]
    for page in sorted({r['pdf_page'] for r in links}):
        pp=[r for r in links if r['pdf_page']==page];page_summary.append(dict(pdf_page=page,candidates=len(pp),provisional_links=sum(bool(r['excel_row']) for r in pp),unknown_lot=sum(not r['lot'] for r in pp),unknown_site=sum(identifier(r['site'])=='' for r in pp)))
    write(out/'page_coverage.csv',page_summary,['pdf_page','candidates','provisional_links','unknown_lot','unknown_site'])
    summary['comparison_rules_version']='1.0-conservative-name-cleanup'
    summary['previous_links_sha256']=hashlib.sha256((previous/'record_links.csv').read_bytes()).hexdigest()
    # Persist a new JSON working snapshot. No stale SQLite copy is carried forward.
    new_working.mkdir(parents=True,exist_ok=True)
    (new_working/'working_data.json').write_bytes((working/'working_data.json').read_bytes())
    (new_working/'working_ocr.json').write_text(json.dumps(ocr,indent=2,ensure_ascii=False),encoding='utf-8')
    (new_working/'heading_corrections.json').write_text(json.dumps(audit,indent=2),encoding='utf-8')
    (out/'heading_corrections.json').write_text(json.dumps(audit,indent=2),encoding='utf-8')
    summary['heading_groups_corrected']=9
    summary['heading_scope_candidates']=len(audit)
    summary['working_snapshot_format']='JSON only; original working SQLite is unchanged'
    summary['working_snapshot_directory']=str(new_working)
    summary['source_input_sha256']=previous_summary['input_sha256']
    summary['input_sha256']={name:hashlib.sha256((new_working/name).read_bytes()).hexdigest() for name in ['working_data.json','working_ocr.json']}
    summary['heading_corrections_sha256']=hashlib.sha256((out/'heading_corrections.json').read_bytes()).hexdigest()
    summary['note']='Nine visually checked headings applied only to explicit page scopes. Previous links reserved; .82 similarity and .10 margin unchanged. New person links remain unverified.'
    (new_working/'summary.json').write_text(json.dumps({'source_working_directory':str(working),'heading_groups_corrected':9,'heading_scope_candidates':len(audit),'original_files_modified':False,'whole_records_validated':0,'input_sha256':summary['input_sha256']},indent=2),encoding='utf-8')
    (out/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    return summary


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('working',type=Path);p.add_argument('old_run',type=Path);p.add_argument('previous',type=Path);p.add_argument('new_working',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
    try:print(json.dumps(match(a.working,a.old_run,a.previous,a.new_working,a.output),indent=2))
    except (OSError,ValueError,KeyError) as e:p.exit(1,f'Matching stopped: {e}\n')
if __name__=='__main__':main()
