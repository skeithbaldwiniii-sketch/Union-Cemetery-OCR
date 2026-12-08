"""Explain unresolved Plat A matches without changing data or making links.

Usage: python cemetery_audit_unmatched.py WORKING_DIR MATCH_DIR NEW_AUDIT_DIR
Python standard library only. Similarity scores are ranking aids, not probabilities.
"""
import argparse
import collections
import csv
import difflib
import hashlib
import json
import re
from pathlib import Path


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def identifier(value):
    if value is None:
        return ''
    if isinstance(value, (int, float)) and int(value) == value:
        return str(int(value))
    return str(value).strip()


def normalized_name(value):
    text = re.split(
        r'\b(?:Dath|Deathi|Dealh|ASe|Agc|Age|Birth|Burial|Bunal|Death|Bwial|Died|Ded|Cause|TS|IB)\s*[:;]',
        str(value or ''), maxsplit=1, flags=re.I)[0]
    text = re.sub(r'^(?:(?:Dr|Mrs|Mr|Miss|Rev|Capt|Col)\.?\s+)+', '', text, flags=re.I)
    return re.sub('[^a-z0-9]', '', text.lower())


def similarity(a, b):
    return difflib.SequenceMatcher(None, normalized_name(a), normalized_name(b)).ratio()


def person_name(person):
    return ' '.join(str(person['selected'].get(k) or '') for k in
                    ['First Name/Initial', 'Middle Name/Initial', 'Last Name'])


def write_csv(path, rows, columns):
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def audit(working, matches, output):
    if output.exists() and any(output.iterdir()):
        raise ValueError('Choose a new or empty audit output directory.')
    if output.resolve() in [working.resolve(), matches.resolve()]:
        raise ValueError('The audit output must differ from the input directories.')
    summary = load(matches / 'summary.json')
    if summary.get('comparison_rules_version') != '1.0-conservative-name-cleanup':
        raise ValueError('This audit supports the current conservative name comparison rules only.')
    for name in ['working_data.json', 'working_ocr.json']:
        actual = hashlib.sha256((working / name).read_bytes()).hexdigest()
        if actual != summary['input_sha256'][name]:
            raise ValueError('Working snapshot differs from matching inputs: ' + name)
    people = load(working / 'working_data.json')['people']
    ocr = load(working / 'working_ocr.json')
    with (matches / 'record_links.csv').open(encoding='utf-8-sig', newline='') as stream:
        links = list(csv.DictReader(stream))
    by_id = {x['candidate_id']: x for x in links}
    if len(by_id) != len(links) or set(by_id) != {x['original_extraction']['candidate_id'] for x in ocr}:
        raise ValueError('Matching candidate inventory differs from the working snapshot.')
    used_rows = [int(x['excel_row']) for x in links if x['excel_row']]
    if len(used_rows) != len(set(used_rows)):
        raise ValueError('Matching output contains duplicate workbook links.')
    if not set(used_rows).issubset({p['excel_row'] for p in people}):
        raise ValueError('Matching output contains unknown workbook rows.')
    used_rows = set(used_rows)
    by_location = collections.defaultdict(list)
    by_lot = collections.defaultdict(list)
    ocr_by_location = collections.defaultdict(list)
    ocr_by_lot = collections.defaultdict(list)
    for p in people:
        selected = p['selected']
        key = tuple(identifier(selected[k]) for k in ['Plat', 'Lot', 'Site'])
        by_location[key].append(p)
        by_lot[key[:2]].append(p)
    for item in ocr:
        record = item['original_extraction']
        key = ('A', identifier(item['working_lot']), identifier(record['site']))
        link = by_id[record['candidate_id']]
        if (identifier(link['lot']), identifier(link['site'])) != key[1:]:
            raise ValueError('Matching location differs from working OCR: ' + record['candidate_id'])
        ocr_by_location[key].append(item)
        ocr_by_lot[key[:2]].append(item)

    candidates = []
    for item in ocr:
        r = item['original_extraction']
        if by_id[r['candidate_id']]['excel_row']:
            continue
        key = ('A', identifier(item['working_lot']), identifier(r['site']))
        ranked = sorted(by_location[key], key=lambda p: similarity(r['name_raw'], person_name(p)), reverse=True)
        best = ranked[0] if ranked else None
        score = similarity(r['name_raw'], person_name(best)) if best else None
        margin = score - similarity(r['name_raw'], person_name(ranked[1])) if len(ranked) > 1 else None
        if not key[1]:
            reason = 'unknown_lot'
        elif not key[2]:
            reason = 'unknown_site'
        elif not ranked:
            reason = 'no_workbook_same_lot_site'
        elif score < .82:
            reason = 'name_below_threshold'
        elif margin is not None and margin < .10:
            reason = 'name_margin_below_threshold'
        elif best['excel_row'] in used_rows:
            reason = 'best_workbook_row_already_linked'
        else:
            reason = 'eligible_but_unlinked_check_matcher'
        # Cross-site suggestions are visible review leads only. They make no links.
        lot_options = by_lot[key[:2]] if key[1] else []
        lot_best = max(lot_options, key=lambda p: similarity(r['name_raw'], person_name(p)), default=None)
        candidates.append(dict(
            candidate_id=r['candidate_id'], pdf_page=r['pdf_page'],
            lot=key[1], lot_division=item.get('working_lot_division', r.get('lot_division', '')),
            site=key[2], name_raw=r['name_raw'], reason=reason,
            same_location_workbook_rows=len(ranked),
            top_excel_row=best['excel_row'] if best else '',
            top_workbook_name=person_name(best) if best else '',
            top_similarity=round(score, 4) if score is not None else '',
            top_margin=round(margin, 4) if margin is not None else '',
            top_row_already_linked=best['excel_row'] in used_rows if best else '',
            same_lot_hint_excel_row=lot_best['excel_row'] if lot_best else '',
            same_lot_hint_site=identifier(lot_best['selected']['Site']) if lot_best else '',
            same_lot_hint_name=person_name(lot_best) if lot_best else '',
            same_lot_hint_similarity=round(similarity(r['name_raw'], person_name(lot_best)), 4) if lot_best else '',
            same_lot_hint_already_linked=lot_best['excel_row'] in used_rows if lot_best else '',
            review_status='unverified'))

    workbook = []
    for p in people:
        if p['excel_row'] in used_rows:
            continue
        selected = p['selected']
        key = tuple(identifier(selected[k]) for k in ['Plat', 'Lot', 'Site'])
        options = ocr_by_location[key]
        free = [o for o in options if not by_id[o['original_extraction']['candidate_id']]['excel_row']]
        reason = ('no_ocr_same_lot' if not ocr_by_lot[key[:2]] else
                  'no_ocr_same_lot_site' if not options else
                  'same_location_candidates_already_linked' if not free else
                  'unresolved_candidates_same_location')
        best = max(free, key=lambda o: similarity(o['original_extraction']['name_raw'], person_name(p)), default=None)
        r = best['original_extraction'] if best else {}
        workbook.append(dict(excel_row=p['excel_row'], plat=key[0], lot=key[1], site=key[2],
                             name=person_name(p), reason=reason,
                             candidates_same_location=len(options),
                             unlinked_candidates_same_location=len(free),
                             top_unlinked_candidate=r.get('candidate_id', ''),
                             pdf_page=r.get('pdf_page', ''), name_raw=r.get('name_raw', ''),
                             similarity=round(similarity(r['name_raw'], person_name(p)), 4) if best else '',
                             review_status='unverified'))
    if len(candidates) != summary['unmatched_or_ambiguous_candidates'] or len(workbook) != summary['unlinked_workbook_rows']:
        raise ValueError('Audit totals differ from matching summary.')
    page_rows = []
    for page in sorted({r['pdf_page'] for r in candidates}):
        records = [r for r in candidates if r['pdf_page'] == page]
        counts = collections.Counter(r['reason'] for r in records)
        page_rows.append(dict(pdf_page=page, unlinked_candidates=len(records),
                              unknown_lot=counts['unknown_lot'], unknown_site=counts['unknown_site'],
                              no_workbook_same_lot_site=counts['no_workbook_same_lot_site'],
                              name_below_threshold=counts['name_below_threshold'],
                              name_margin_below_threshold=counts['name_margin_below_threshold']))
    page_rows.sort(key=lambda r: (-r['unlinked_candidates'], r['pdf_page']))
    result = dict(unlinked_workbook_rows=len(workbook), unmatched_ocr_candidates=len(candidates),
                  ocr_reason_counts=dict(collections.Counter(r['reason'] for r in candidates)),
                  workbook_reason_counts=dict(collections.Counter(r['reason'] for r in workbook)),
                  highest_unlinked_candidate_pages=page_rows[:10],
                  input_sha256=summary['input_sha256'],
                  record_links_sha256=hashlib.sha256((matches / 'record_links.csv').read_bytes()).hexdigest(),
                  links_created=0, original_files_modified=False, validation_complete=False,
                  limitations=['Reasons describe matching failures, not confirmed errors or missing burials.',
                               'Same-lot hints may involve different sites or already-linked people; verify scans.',
                               'Provisional links are outside this audit; matching does not establish source accuracy.'])
    output.mkdir(parents=True, exist_ok=True)
    candidate_columns = ['candidate_id', 'pdf_page', 'lot', 'lot_division', 'site', 'name_raw', 'reason',
                         'same_location_workbook_rows', 'top_excel_row', 'top_workbook_name',
                         'top_similarity', 'top_margin', 'top_row_already_linked', 'same_lot_hint_excel_row',
                         'same_lot_hint_site', 'same_lot_hint_name', 'same_lot_hint_similarity',
                         'same_lot_hint_already_linked', 'review_status']
    workbook_columns = ['excel_row', 'plat', 'lot', 'site', 'name', 'reason', 'candidates_same_location',
                        'unlinked_candidates_same_location', 'top_unlinked_candidate', 'pdf_page',
                        'name_raw', 'similarity', 'review_status']
    write_csv(output / 'unmatched_ocr_diagnostics.csv', candidates, candidate_columns)
    write_csv(output / 'unlinked_workbook_diagnostics.csv', workbook, workbook_columns)
    write_csv(output / 'page_priorities.csv', page_rows,
              ['pdf_page', 'unlinked_candidates', 'unknown_lot', 'unknown_site',
               'no_workbook_same_lot_site', 'name_below_threshold', 'name_margin_below_threshold'])
    (output / 'summary.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('working', type=Path)
    parser.add_argument('matches', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(audit(args.working, args.matches, args.output), indent=2))
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f'Audit stopped: {error}\n')


if __name__ == '__main__':
    main()
