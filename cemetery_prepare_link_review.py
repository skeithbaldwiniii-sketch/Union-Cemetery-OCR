"""Prepare source evidence for NEW association suggestions; never apply links or field changes.
Usage: python cemetery_prepare_link_review.py PDF FRESH_DIR WORKING_DIR MATCH_DIR NEW_OUTPUT_DIR --batch 1
Requires PyMuPDF (already used by the OCR pipeline). Each batch defaults to 25 suggestions.
"""
import argparse, csv, hashlib, html, json, math, zipfile
from pathlib import Path
import fitz


def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def save(p,x):p.write_text(json.dumps(x,indent=2,ensure_ascii=False),encoding='utf-8')
def rows(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def text(v):return '(blank)' if v is None or v=='' else str(v)
def esc(v):return html.escape(text(v))
def fingerprint(r):
    obj={k:r[k] for k in ['pdf_page','page_entry_index','raw_text','bbox']}
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=True).encode()).hexdigest()
def ident(v):
    if v is None:return ''
    if isinstance(v,(int,float)) and int(v)==v:return str(int(v))
    return str(v).strip()


def prepare(pdf,fresh,working,matches,out,batch=1,size=25):
    if batch<1 or not 1<=size<=100:raise ValueError('Batch starts at 1; batch size must be 1-100.')
    if out.exists() and any(out.iterdir()):raise ValueError('Choose a new or empty output directory.')
    if out.resolve() in {x.resolve() for x in [fresh,working,matches]}:raise ValueError('Output must differ from inputs.')
    paths=[pdf,fresh/'summary.json',fresh/'candidate_records.json',fresh/'candidate_suggestions.csv',fresh/'lot_headings.json',working/'working_data.json',working/'working_ocr.json',matches/'record_links.csv']
    hashes={str(p):digest(p) for p in paths}
    summary=load(fresh/'summary.json')
    if summary.get('parser_version')!='fresh-plat-a-1.5-source-registrations':raise ValueError('Use the reconciled fresh Plat A 1.5 results.')
    if hashes[str(pdf)]!=summary['source_pdf_sha256']:raise ValueError('PDF differs from the extraction source.')
    for name in ['working_data.json','working_ocr.json']:
        if hashes[str(working/name)]!=summary['input_sha256'][name]:raise ValueError('Working snapshot differs from fresh parser inputs: '+name)
    if hashes[str(matches/'record_links.csv')]!=summary['source_links_sha256']:raise ValueError('Existing links differ from fresh parser inputs.')
    source_records=load(fresh/'candidate_records.json');byid={r['candidate_id']:r for r in source_records}
    if len(byid)!=len(source_records):raise ValueError('Duplicate fresh candidate IDs.')
    proposals=rows(fresh/'candidate_suggestions.csv')
    new=sorted([p for p in proposals if p['status']=='new_provisional_suggestion'],key=lambda p:(int(p['pdf_page']),byid[p['candidate_id']]['page_entry_index']))
    if len(new)!=summary['suggestion_status_counts'].get('new_provisional_suggestion'):raise ValueError('New suggestion count differs from summary.')
    if len({p['candidate_id'] for p in new})!=len(new) or len({p['suggested_excel_row'] for p in new})!=len(new):raise ValueError('Duplicate proposed candidate or workbook row.')
    links=rows(matches/'record_links.csv');old={p['candidate_id']:p for p in links};reserved={int(p['excel_row']) for p in links if p['excel_row']}
    data=load(working/'working_data.json');people={p['excel_row']:p for p in data['people']}
    headings={(h['pdf_page'],h['heading_index']):h for h in load(fresh/'lot_headings.json')}
    items=[]
    for position,p in enumerate(new,1):
        r=byid[p['candidate_id']];row=int(p['suggested_excel_row']);person=people[row];s=person['selected'];cid=p['aligned_old_candidate']
        if row in reserved:raise ValueError('Proposed workbook row already linked: '+str(row))
        if cid and (cid not in old or old[cid]['excel_row']):raise ValueError('Aligned old candidate missing or already linked: '+cid)
        if (str(r['pdf_page']),r['lot'],r['site'],r['name_raw'])!=(p['pdf_page'],p['lot'],p['site'],p['name_raw']):raise ValueError('Proposal differs from saved record.')
        if tuple(ident(s[k]) for k in ['Plat','Lot','Site'])!=('A',r['lot'],r['site']):raise ValueError('Proposed location differs from workbook.')
        h=headings.get((r['heading_pdf_page'],r['heading_index']))
        if not h:raise ValueError('Missing source heading context.')
        items.append(dict(queue_position=position,candidate_id=r['candidate_id'],proposed_excel_row=row,sheet=person['sheet'],aligned_old_candidate=cid or None,
                          source_evidence_sha256=fingerprint(r),pdf_page=r['pdf_page'],source_segments=r['source_segments'],source_heading=h,
                          name_raw=r['name_raw'],plat='A',lot=r['lot'],lot_division=r['lot_division'],site=r['site'],raw_text=r['raw_text'],
                          parsed_fields=r['fields'],review_flags=r['review_flags'],workbook_selected=s,existing_field_reviews=person['reviews'],
                          workbook_row_sha256=hashlib.sha256(json.dumps(s,sort_keys=True,ensure_ascii=True).encode()).hexdigest(),
                          name_similarity=p['name_similarity'],name_margin=p['margin'],review_status='pending',
                          association_scope='Does this printed entry correspond to this workbook row? Acceptance would not validate or import all fields.'))
    total=math.ceil(len(items)/size)
    if batch>total:raise ValueError('Batch exceeds available batches: '+str(total))
    selected=items[(batch-1)*size:batch*size]
    # Validate all inputs before creating outputs, then check again before completion.
    out.mkdir(parents=True,exist_ok=True);assets=out/'images';assets.mkdir(exist_ok=True)
    with fitz.open(pdf) as doc:
        used_pages=sorted({seg['pdf_page'] for item in selected for seg in item['source_segments']}|{item['source_heading']['pdf_page'] for item in selected})
        for page in used_pages:
            doc[page-1].get_pixmap(matrix=fitz.Matrix(1.8,1.8),alpha=False).save(assets/f'page_{page:03}.png')
        for item in selected:
            item['entry_images']=[]
            for index,seg in enumerate(item['source_segments']):
                page=doc[seg['pdf_page']-1];box=seg['bbox'];clip=fitz.Rect(0,max(0,box[1]-6),page.rect.width,min(page.rect.height,box[3]+6))
                rel=f"images/{item['candidate_id']}_{index}.png";page.get_pixmap(matrix=fitz.Matrix(2.5,2.5),clip=clip,alpha=False).save(out/rel);item['entry_images'].append(rel)
    cards=[]
    for item in selected:
        w=item['workbook_selected'];name=' '.join(str(w.get(k) or '') for k in ['First Name/Initial','Middle Name/Initial','Last Name'])
        comparisons=[]
        for field,value in w.items():
            parsed=item['parsed_fields'].get(field,{})
            extraction='(not implemented; full source name retained)' if parsed.get('status','').startswith('not_implemented') else text(parsed.get('value'))
            comparisons.append(f'<tr><th>{esc(field)}</th><td>{esc(value)}</td><td>{esc(extraction)}<br><small>{esc(parsed.get("status"))}</small></td></tr>')
        images=''.join(f'<img src="{html.escape(src)}" alt="Scanned source entry">' for src in item['entry_images'])
        head=item['source_heading'];pages=sorted({seg['pdf_page'] for seg in item['source_segments']}|{head['pdf_page']})
        full=''.join(f'<details><summary>Full PDF page {page}</summary><a href="images/page_{page:03}.png"><img src="images/page_{page:03}.png" alt="Full PDF page {page}"></a></details>' for page in pages)
        cards.append(f'''<article id="{item['candidate_id']}"><h2>{item['queue_position']}. {esc(item['name_raw'])}</h2>
<p><b>{item['candidate_id']}</b> · PDF page {item['pdf_page']} · workbook {esc(item['sheet'])}, row {item['proposed_excel_row']}</p>
<p>Proposed association: {esc(name)} · Plat A · lot {esc(w['Lot'])} · site {esc(w['Site'])}. Source division: {esc(item['lot_division'])}.</p>
<div class="cols"><section><h3>Source scan</h3>{images}<p>Heading on PDF page {head['pdf_page']}: {esc(head['raw_text'])}</p>{full}</section>
<section><h3>Workbook and parser candidates</h3><table><thead><tr><th>Field</th><th>Working workbook</th><th>Fresh parser</th></tr></thead><tbody>{''.join(comparisons)}</tbody></table></section></div>
<details><summary>Complete raw OCR text</summary><pre>{esc(item['raw_text'])}</pre></details>
<details><summary>Flags and existing field reviews</summary><pre>{esc(json.dumps(dict(flags=item['review_flags'],existing_field_reviews=item['existing_field_reviews']),indent=2,ensure_ascii=False))}</pre></details>
<p class="pending">PENDING — No association or field value has been approved or applied.</p></article>''')
    document='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Union Cemetery — association review</title>
<style>body{font:16px/1.5 system-ui;margin:24px;color:#172b35;background:#f3f5f5}article{background:white;padding:22px;margin:24px 0;border:1px solid #b8c6ca;border-radius:8px}.cols{display:grid;grid-template-columns:1fr 1fr;gap:24px}section{min-width:0}img{max-width:100%;height:auto}table{border-collapse:collapse;width:100%;font-size:14px}th,td{border:1px solid #c8d2d6;padding:7px;text-align:left;vertical-align:top;overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere}summary{cursor:pointer;padding:8px}.pending{border-left:4px solid #b47a10;padding:10px;background:#fff8e7}@media(max-width:1000px){.cols{grid-template-columns:1fr}}@media print{article{break-before:page}.cols{display:block}}</style>'''
    document+=f'<h1>Union Cemetery — new association review</h1><p>Batch {batch} of {total}: {len(selected)} suggestions out of {len(items)}. PDF page numbers are PDF viewer positions, not printed page labels.</p><p>Check the person or placeholder, lot heading, site, and proposed workbook row against the scan. Date agreement alone does not establish identity. Dates and other fields remain separate review tasks. Directional divisions remain separate from the GIS base lot; half-lots stay distinct.</p><p>This is a read-only report. It does not save decisions or modify records.</p>'+''.join(cards)+'</html>'
    (out/'review.html').write_text(document,encoding='utf-8')
    result=dict(tool_version='new-association-evidence-1.0',batch=batch,batch_size=size,total_batches=total,total_pending_suggestions=len(items),items_in_batch=len(selected),first_queue_position=selected[0]['queue_position'],last_queue_position=selected[-1]['queue_position'],source_pdf_sha256=summary['source_pdf_sha256'],input_sha256=hashes,associations_applied=0,fields_changed=0,existing_reviews_modified=False,validation_complete=False)
    save(out/'review_items.json',dict(provenance=result,items=selected));save(out/'summary.json',result)
    for p,original in hashes.items():
        if digest(Path(p))!=original:raise ValueError('Input changed while preparing review: '+p)
    with zipfile.ZipFile(out/'link_review_bundle.zip','w',zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.rglob('*')):
            if p.is_file() and p.suffix!='.zip':z.write(p,p.relative_to(out))
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['pdf','fresh','working','matches','output']:p.add_argument(name,type=Path)
    p.add_argument('--batch',type=int,default=1);p.add_argument('--batch-size',type=int,default=25)
    a=p.parse_args()
    try:print(json.dumps(prepare(a.pdf,a.fresh,a.working,a.matches,a.output,a.batch,a.batch_size),indent=2))
    except (OSError,ValueError,KeyError,IndexError) as e:p.exit(1,f'Association review preparation stopped: {e}\n')
if __name__=='__main__':main()
