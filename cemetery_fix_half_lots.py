"""Rematch reviewed working data without changing any source or review files.
Usage: python cemetery_fix_half_lots.py BOOK_I.pdf WORKING_DATA_DIR V4_RUN PREVIOUS_MATCH_DIR NEW_WORKING_DIR NEW_MATCH_DIR
Requires pymupdf (already installed for the extraction scripts). Matches remain provisional.
"""
import argparse,bisect,collections,csv,difflib,hashlib,json,re
import fitz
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


def parse_half_heading(text):
    """Read explicit fractions in heading position; never repair a bare lot number."""
    m=re.match(r"^\S+\s+([0-9]+)\s*(?:[1Il]/2|½)\s*([NSEW]?)\s*(?:[O0]wn|On'ne|Owu)",text,re.I)
    if not m:return None
    return str(int(m.group(1)))+'.5',m.group(2).upper()


def page_headings(page, pno):
    """Preserve v4 heading cues and add explicit half-lot heading cues."""
    words=page.get_text('words');width=page.rect.width;anchors=[]
    for w in words:
        if w[0]>width*.27 or w[1]>page.rect.height*.9:continue
        if re.fullmatch(r'(?:Lot|L[ao]t|Lof|I[.,]at|[lLI],[oO]t|l,o,j)[a-z!:.,0-9]*',w[4],re.I):
            anchors.append((w[3],w))
    for ow in words:
        if not re.match(r"^(?:Own|On'ne|Owu)",ow[4],re.I):continue
        left=[w for w in words if w[0]<ow[0] and abs(w[3]-ow[3])<7 and w[0]<width*.35]
        if not left:continue
        first=min(left,key=lambda w:w[0])
        if first[0]<width*.27 and not any(abs(b-first[3])<8 for b,w in anchors):
            anchors.append((first[3],first))
    grouped=[]
    for w in sorted(words,key=lambda w:w[3]):
        if not grouped or abs(w[3]-grouped[-1][0])>3.4:grouped.append([w[3],[w]])
        else:grouped[-1][1].append(w)
    for bottom, group in grouped:
        row=sorted(group,key=lambda w:w[0]);text=' '.join(w[4] for w in row)
        if row[0][0]<width*.27 and row[0][1]<page.rect.height*.9 and parse_half_heading(text):
            if not any(abs(b-bottom)<8 for b,w in anchors):anchors.append((bottom,row[0]))
    headings=[]
    for bottom,anchor in sorted(anchors):
        row=sorted([w for w in words if abs(w[3]-bottom)<4 and w[0]>=anchor[0]-2],key=lambda w:w[0])
        text=' '.join(w[4] for w in row)
        headings.append(dict(pdf_page=pno,bottom=bottom,bbox=[round(anchor[0],2),round(anchor[1],2),round(max(w[2] for w in row),2),round(bottom,2)],heading=text,half_lot=parse_half_heading(text)))
    return headings


BOOK_SHA256='3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de'
# Every explicit fraction heading on these pages was checked visually against the scan.
# The map constrains scope to reviewed readings while the parser handles spacing/OCR variants.
VISUALLY_CHECKED={174:[('428.5','')],175:[('430.5','')],176:[('433.5',''),('434.5',''),('435.5','')],177:[('436.5',''),('437.5','')],178:[('438.5','E'),('438.5','W')],179:[('439.5',''),('440.5','')],180:[('441.5',''),('442.5','')],181:[('443.5','E'),('443.5','W'),('444.5',''),('445.5','')],182:[('446.5','E'),('446.5','W')]}


def apply_half_lots(ocr,preserved,pdf):
    if hashlib.sha256(pdf.read_bytes()).hexdigest()!=BOOK_SHA256:
        raise ValueError('The verified half-lot readings belong to a different PDF.')
    with fitz.open(pdf) as doc:
        headings=[h for pno in range(9,193) for h in page_headings(doc[pno-1],pno)]
        words_by_page={pno:doc[pno-1].get_text('words') for pno in range(9,193)}
    observed=collections.defaultdict(list)
    for h in headings:
        if h['half_lot']:observed[h['pdf_page']].append(h['half_lot'])
    if dict(observed)!=VISUALLY_CHECKED:
        raise ValueError('Half-lot heading inventory differs from the visually checked readings. Do not apply automatically.')
    positions=[(h['pdf_page'],h['bottom']) for h in headings]
    audit=[];blocked=[];correct_already=0
    for o in ocr:
        r=o['original_extraction']
        anchors=[w for w in words_by_page[r['pdf_page']] if w[0]<r['bbox'][2]*.27 and abs(w[1]-r['bbox'][1])<.02 and re.fullmatch(r'(?:Site|Sile|Sit[e€c]|Sits|Sir[e€])[0-9IlOt]*',w[4],re.I)]
        if len(anchors)!=1:raise ValueError('Cannot locate original site anchor: '+r['candidate_id'])
        # Compare word bottoms with word bottoms. OCR font boxes can overlap;
        # comparing a record's top against a heading's bottom misassigns first entries.
        index=bisect.bisect_left(positions,(r['pdf_page'],anchors[0][3]))-1
        if index<0:continue
        h=headings[index]
        if not h['half_lot']:continue
        lot,division=h['half_lot'];current_division=o.get('working_lot_division',r.get('lot_division',''))
        if o['working_lot']==lot and current_division==division:
            correct_already+=1;continue
        entry=dict(candidate_id=r['candidate_id'],pdf_page=r['pdf_page'],record_bbox=r['bbox'],name_raw=r['name_raw'],
                   heading_pdf_page=h['pdf_page'],heading_bbox=h['bbox'],heading_text=h['heading'],
                   previous_working_lot=o['working_lot'],working_lot=lot,previous_division=current_division,working_division=division,
                   page_top_continuation=r['pdf_page']!=h['pdf_page'],source_pdf_sha256=BOOK_SHA256,
                   verification_method='explicit_fraction_rule_with_visually_checked_heading_and_geometric_scope',person_link_verified=False)
        if r['candidate_id'] in preserved or o.get('lot_review'):
            entry['blocked_reason']='already_linked_or_lot_reviewed';blocked.append(entry);continue
        o['working_lot']=lot;o['working_gis_lot_key']='A-'+lot;o['working_lot_division']=division
        o['lot_review']=dict(decision_id='half-lot:'+r['candidate_id'],pdf_page=r['pdf_page'],note='Explicit fraction in source heading; inherited until next detected heading',heading_pdf_page=h['pdf_page'])
        audit.append(entry)
    return audit,blocked,correct_already,headings



def match(pdf,working,old_run,previous,new_working,out):
    if new_working.exists() and any(new_working.iterdir()):raise ValueError('Choose a new or empty working output directory.')
    paths=[p.resolve() for p in [working,old_run,previous,new_working,out]]
    if len(set(paths))!=len(paths):raise ValueError('Input and output directories must be distinct.')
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
    audit,blocked,already_correct,headings=apply_half_lots(ocr,preserved,pdf)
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
    new_working.mkdir(parents=True,exist_ok=True)
    (new_working/'working_data.json').write_bytes((working/'working_data.json').read_bytes())
    (new_working/'working_ocr.json').write_text(json.dumps(ocr,indent=2,ensure_ascii=False),encoding='utf-8')
    for destination in [new_working,out]:
        (destination/'half_lot_corrections.json').write_text(json.dumps(audit,indent=2),encoding='utf-8')
        (destination/'blocked_half_lot_corrections.json').write_text(json.dumps(blocked,indent=2),encoding='utf-8')
    (out/'heading_inventory.json').write_text(json.dumps(headings,indent=2),encoding='utf-8')
    summary['half_lot_headings_recognized']=sum(bool(h['half_lot']) for h in headings)
    summary['corrected_heading_groups']=len({(x['heading_pdf_page'],tuple(x['heading_bbox'])) for x in audit})
    summary['half_lot_candidate_locations_corrected']=len(audit)
    summary['continuation_locations_corrected']=sum(x['page_top_continuation'] for x in audit)
    summary['half_lot_candidates_already_correct']=already_correct
    summary['blocked_half_lot_corrections']=len(blocked)
    summary['working_snapshot_format']='JSON only; original working SQLite is unchanged'
    summary['working_snapshot_directory']=str(new_working)
    summary['source_input_sha256']=previous_summary['input_sha256']
    summary['input_sha256']={name:hashlib.sha256((new_working/name).read_bytes()).hexdigest() for name in ['working_data.json','working_ocr.json']}
    summary['note']='Explicit half-lot fractions parsed from source headings, including attached fractions and l/2. Scope follows PDF coordinates through continuations to the next heading. Previously linked or lot-reviewed targets are blocked; previous links reserved. New person links remain unverified.'
    (new_working/'summary.json').write_text(json.dumps({'source_working_directory':str(working),'half_lot_candidate_locations_corrected':len(audit),'original_files_modified':False,'whole_records_validated':0,'input_sha256':summary['input_sha256']},indent=2),encoding='utf-8')
    (out/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    return summary


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('pdf',type=Path);p.add_argument('working',type=Path);p.add_argument('old_run',type=Path);p.add_argument('previous',type=Path);p.add_argument('new_working',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
    try:print(json.dumps(match(a.pdf,a.working,a.old_run,a.previous,a.new_working,a.output),indent=2))
    except (OSError,ValueError,KeyError) as e:p.exit(1,f'Matching stopped: {e}\n')
if __name__=='__main__':main()
