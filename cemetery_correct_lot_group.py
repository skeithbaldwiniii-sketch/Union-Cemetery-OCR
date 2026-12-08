"""Rematch reviewed working data without changing any source or review files.
Usage: python cemetery_correct_lot_group.py WORKING_DATA_DIR V4_RUN PREVIOUS_MATCH_DIR NEW_WORKING_DIR NEW_MATCH_DIR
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



# Source-confirmed lot correction: PDF page 178 (printed 170), headings
# 438 1/2 E and 438 1/2 W. Exact workbook row and evidence guards prevent reuse
# after unrelated edits. Person links and other fields remain provisional.
LOT_GROUP_RULES = json.loads('[{"excel_row":3207,"candidate_id":"A-03059","selected_sha256":"4bc5e8e40528820cfd425fcae6899ba1f97fb1bdde05f02f761517fdf9ea4587","original_record_sha256":"eaa5062b9c52b771209c1dff961b44adf7ae5280755f997e9302088f559ab2f6"},{"excel_row":3208,"candidate_id":"A-03060","selected_sha256":"321a8f06de84e62046cee3dd40a77c719a1851a4f2e39a0620082102f7e77680","original_record_sha256":"d13b01de4f3be2272cf093a8a05c8b55d5e7d6ce831e5dd1f03ba392e9fa07c4"},{"excel_row":3209,"candidate_id":"A-03061","selected_sha256":"df9f76078ac82ddca521349bb210643aabd4e7b5a4037242de87ec23d7e1c279","original_record_sha256":"d8b689d8662b25c6c3e3c54eaae0af45c0cef96918f84766c1cf79da1099abdb"},{"excel_row":3210,"candidate_id":"A-03062","selected_sha256":"ce4a699103b349df52ab07206bd20f3a23e72b271a1c8e20871140625e214a7b","original_record_sha256":"3594b62fa2e4bf472a7976cff1c217c22d9c3e544e12a03692a568dca83d14f0"},{"excel_row":3211,"candidate_id":"A-03063","selected_sha256":"8f614af54a51e7b2d0f7633d6ba76ef782e2695472367688d171e11603738739","original_record_sha256":"74a773482282ee52d4baa410e401af10548ccb1eabf31a05c0778c16227d3b28"},{"excel_row":3212,"candidate_id":"A-03064","selected_sha256":"ae093fef0773022be6393809ad33946f4f4ac54fc8a6a2e78187862dc8f93042","original_record_sha256":"46e5acd9e2e1d95b02dc8e7b42426a9eaff513f6e843b031bfbdfaec5a83729a"},{"excel_row":3213,"candidate_id":"A-03065","selected_sha256":"790dfe3adf28880b188ab936cbc4b9ee27a2c8a02a946a162f09d47d8421c4fb","original_record_sha256":"c889759a17bcf7872a3e6e11af077e71d73be1671032a39dd7e3aa888e97858a"},{"excel_row":3214,"candidate_id":"A-03066","selected_sha256":"81b44fc54a9044632e90a9eafaf853bffe94081658ab683d1ae876e8b66f8733","original_record_sha256":"84a8514339d32d6d72fdc494f1cda5538db44350098f20ded631b521dd418f69"},{"excel_row":3215,"candidate_id":"A-03067","selected_sha256":"2455f1ae332f2834f99eb51f8598a405414cc7f6006b22d917bee40619060554","original_record_sha256":"cad6faf879ad1b49c87abe2e83d7ed51333b055493fc201b97cb92677578a357"},{"excel_row":3216,"candidate_id":"A-03068","selected_sha256":"e95f9fcf88bef849701298ca007c0954ee34ff45f74c70f50bf2f381d12b2072","original_record_sha256":"66854bfb8a35b8f2d67c8f8af8764d87a132301c6f59433fc9284766da78b382"},{"excel_row":3217,"candidate_id":"A-03069","selected_sha256":"73b40abf7c693e79b5ef897f01499968171984aaf42bad5a80d305020240dfad","original_record_sha256":"96b9a8d146b13ca59dcd9dfd82a8777f8504040b36085b77413d0193e862dc8f"}]')


def correct_workbook_lot_group(data,ocr,preserved,old_summary):
    expected_book='3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de'
    if expected_book not in old_summary['source_sha256'].values():raise ValueError('Wrong source PDF provenance.')
    by_row={p['excel_row']:p for p in data['people']};by_id={o['original_extraction']['candidate_id']:o for o in ocr}
    audit=[]
    for rule in LOT_GROUP_RULES:
        person=by_row[rule['excel_row']];item=by_id[rule['candidate_id']];record=item['original_extraction']
        selected_hash=hashlib.sha256(json.dumps(person['selected'],sort_keys=True,ensure_ascii=True).encode()).hexdigest()
        original_hash=hashlib.sha256(json.dumps(record,sort_keys=True,ensure_ascii=True).encode()).hexdigest()
        if selected_hash!=rule['selected_sha256'] or original_hash!=rule['original_record_sha256']:
            raise ValueError('Workbook row or source evidence changed: '+str(rule['excel_row']))
        if identifier(person['selected']['Lot'])!='439.5' or identifier(item['working_lot'])!='438.5' or record['pdf_page']!=178:
            raise ValueError('Unexpected lot or page in the correction group.')
        if 'Lot' in person['reviews'] or person['excel_row'] in preserved.values() or rule['candidate_id'] in preserved:
            raise ValueError('Target lot already reviewed or linked; manual inspection required.')
        if identifier(person['selected']['Site'])!=identifier(record['site']):raise ValueError('Source site differs from workbook site.')
        entry=dict(target='working_person',excel_row=person['excel_row'],sheet=person['sheet'],field='Lot',before=439.5,after=438.5,
                   decision_id='source-lot-438.5:row-'+str(person['excel_row']),pdf_page=178,printed_page=170,
                   evidence_candidate_id=record['candidate_id'],source_record_bbox=record['bbox'],
                   source_heading='438 1/2 E' if record['candidate_id']<'A-03063' else '438 1/2 W',
                   verification_method='assistant_visual_comparison_of_scan_heading_site_and_name_with_workbook',
                   note='Workbook group was assigned 439.5; source headings identify 438.5. Original cells retained.',
                   whole_record_validated=False,source_pdf_sha256=expected_book)
        audit.append(entry)
    # Validate the whole group before changing the in-memory working copy.
    for entry in audit:
        p=by_row[entry['excel_row']];p['selected']['Lot']=438.5;p['gis_lot_key']='A-438.5'
        p['reviews']['Lot']=dict(decision_id=entry['decision_id'],batch='source_lot_group_001',
                               action='source_confirmed_correction',status='source_verified_lot_field',
                               selected_raw=438.5,normalized='438.5',note=entry['note'],
                               candidate_id=None,evidence_candidate_id=entry['evidence_candidate_id'],pdf_page=178)
        p['record_status']='partially_reviewed'
        data['changes'].append(entry)
    data.setdefault('source_lot_corrections',[]).extend(audit)
    data['summary']['source_confirmed_lot_fields']=len(data['source_lot_corrections'])
    data['summary']['unique_review_items']+=len(audit)
    data['summary']['people_with_reviewed_fields']=sum(bool(p['reviews']) for p in data['people'])
    data['summary']['working_person_changes']=sum(x['target']=='working_person' for x in data['changes'])
    return audit



def match(working,old_run,previous,new_working,out):
    if new_working.exists() and any(new_working.iterdir()):raise ValueError('Choose a new or empty working output directory.')
    paths=[p.resolve() for p in [working,old_run,previous,new_working,out]]
    if len(set(paths))!=len(paths):raise ValueError('Input and output directories must be distinct.')
    if out.exists() and any(out.iterdir()):raise ValueError('Choose a new or empty output directory.')
    data=load(working/'working_data.json');ocr=load(working/'working_ocr.json');old_summary=load(old_run/'summary.json')
    if old_summary.get('parser_version')!='4.0-date-candidates':raise ValueError('Supply the original version 4 extraction run.')
    if data['summary']['source_workbook_sha256'] not in old_summary['source_sha256'].values():raise ValueError('Working workbook provenance differs from extraction.')
    originals=load(old_run/'parsed_records.json')
    if [o['original_extraction'] for o in ocr]!=originals:raise ValueError('Working OCR does not correspond exactly to this extraction run.')
    previous_summary=load(previous/'summary.json')
    for filename,want in previous_summary['input_sha256'].items():
        if hashlib.sha256((working/filename).read_bytes()).hexdigest()!=want:raise ValueError('Working inputs changed since the previous match run.')
    preserved={x['candidate_id']:int(x['excel_row']) for x in csv_rows(previous/'record_links.csv') if x['excel_row']}
    if len(set(preserved.values()))!=len(preserved):raise ValueError('Previous links are not one-to-one.')
    if not set(preserved).issubset({r['candidate_id'] for r in originals}):raise ValueError('Previous links contain unknown candidates.')
    by_row={p['excel_row']:p for p in data['people']}
    if not set(preserved.values()).issubset(by_row):raise ValueError('Previous links contain unknown workbook rows.')
    audit=correct_workbook_lot_group(data,ocr,preserved,old_summary)
    people=data['people'];by_row={p['excel_row']:p for p in people};by_location=collections.defaultdict(list)
    for p in people:
        s=p['selected'];p['_match_name']=' '.join(str(s.get(k) or '') for k in ['First Name/Initial','Middle Name/Initial','Last Name'])
        by_location[(identifier(s['Plat']),identifier(s['Lot']),identifier(s['Site']))].append(p)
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
    # Remove temporary comparison-only values from the persistent person records.
    for person in data['people']:person.pop('_match_name',None)
    new_working.mkdir(parents=True,exist_ok=True)
    (new_working/'working_data.json').write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding='utf-8')
    (new_working/'working_ocr.json').write_bytes((working/'working_ocr.json').read_bytes())
    for destination in [new_working,out]:
        (destination/'workbook_lot_corrections.json').write_text(json.dumps(audit,indent=2),encoding='utf-8')
    summary['workbook_lot_fields_corrected']=len(audit)
    summary['working_snapshot_format']='JSON only; original workbook and working SQLite unchanged'
    summary['working_snapshot_directory']=str(new_working)
    summary['source_input_sha256']=previous_summary['input_sha256']
    summary['input_sha256']={name:hashlib.sha256((new_working/name).read_bytes()).hexdigest() for name in ['working_data.json','working_ocr.json']}
    summary['note']='Workbook rows 3207-3217 corrected from 439.5 to 438.5 using PDF page 178. Exact evidence guards; original cells retained. Earlier links reserved, .82 similarity and .10 margin unchanged. New links remain provisional.'
    (new_working/'summary.json').write_text(json.dumps({'source_working_directory':str(working),'workbook_lot_fields_corrected':len(audit),'original_files_modified':False,'whole_records_validated':0,'input_sha256':summary['input_sha256']},indent=2),encoding='utf-8')
    (out/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    return summary


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('working',type=Path);p.add_argument('old_run',type=Path);p.add_argument('previous',type=Path);p.add_argument('new_working',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
    try:print(json.dumps(match(a.working,a.old_run,a.previous,a.new_working,a.output),indent=2))
    except (OSError,ValueError,KeyError) as e:p.exit(1,f'Matching stopped: {e}\n')
if __name__=='__main__':main()
