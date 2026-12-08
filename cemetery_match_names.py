"""Rematch reviewed working data without changing any source or review files.
Usage: python cemetery_match_names.py WORKING_DATA_DIR V4_RUN PREVIOUS_MATCH_DIR NEW_OUTPUT_DIR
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


def match(working,old_run,previous,out):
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
        link=dict(candidate_id=r['candidate_id'],pdf_page=r['pdf_page'],lot=o['working_lot'],lot_division=r.get('lot_division',''),site=r['site'],name_raw=r['name_raw'],name_for_matching=comparison_name(r['name_raw']),excel_row=best['excel_row'] if accepted else '',name_similarity=round(score(best),3) if best else '',status=status,lot_review_applied=bool(o['lot_review']))
        links.append(link)
        if not accepted:continue
        used.add(best['excel_row'])
        for field in ['Birthday','Death Day','Burial']:
            normalized=best['normalized_dates'][field];manual=normalized['value'];value=r.get(field) or None
            result='invalid_working_value' if normalized['status'] not in ['valid','blank'] else 'both_blank' if not manual and not value else 'agree' if manual==value else 'ocr_missing_or_unparsed' if not value else 'working_value_blank' if not manual else 'different'
            review=best['reviews'].get(field)
            dates.append(dict(candidate_id=r['candidate_id'],pdf_page=r['pdf_page'],excel_row=best['excel_row'],name_raw=r['name_raw'],field=field,working_selected=best['selected'][field],working_normalized=manual or '',ocr_candidate=value or '',comparison=result,review_status=review['status'] if review else 'unreviewed',decision_id=review['decision_id'] if review else ''))
    old_links=csv_rows(previous/'record_links.csv');old_map={x['candidate_id']:int(x['excel_row']) for x in old_links if x['status']=='candidate_link_unverified' and x['excel_row']};new_map={x['candidate_id']:x['excel_row'] for x in links if x['excel_row']}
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
        pp=[r for r in links if r['pdf_page']==page];page_summary.append(dict(pdf_page=page,candidates=len(pp),provisional_links=sum(bool(r['excel_row']) for r in pp),unknown_lot=sum(not r['lot'] for r in pp),unknown_site=sum(not r['site'] for r in pp)))
    write(out/'page_coverage.csv',page_summary,['pdf_page','candidates','provisional_links','unknown_lot','unknown_site'])
    summary['comparison_rules_version']='1.0-conservative-name-cleanup'
    summary['previous_links_sha256']=hashlib.sha256((previous/'record_links.csv').read_bytes()).hexdigest()
    summary['input_sha256']={name:hashlib.sha256((working/name).read_bytes()).hexdigest() for name in ['working_data.json','working_ocr.json']}
    (out/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    return summary


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('working',type=Path);p.add_argument('old_run',type=Path);p.add_argument('previous',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
    try:print(json.dumps(match(a.working,a.old_run,a.previous,a.output),indent=2))
    except (OSError,ValueError,KeyError) as e:p.exit(1,f'Matching stopped: {e}\n')
if __name__=='__main__':main()
