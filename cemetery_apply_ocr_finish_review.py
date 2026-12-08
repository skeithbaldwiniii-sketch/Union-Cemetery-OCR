r"""Apply the completed Tkinter OCR review into new snapshots only.

Run from the project root:
  .\.venv\Scripts\python.exe .\cemetery_apply_ocr_finish_review.py

Creates runs/remaining_working_006 and runs/remaining_map_crosswalk_005.
Requires only Python's standard library. Original snapshots, journals and GIS
remain unchanged. This release is bound to the journal returned on 2026-12-07.
"""
import argparse
import collections
import copy
import csv
import datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile

VERSION = 'remaining-ocr-human-review-1.0'
DATE_FIELDS = ('Birthday', 'Death Day', 'Burial')
JOURNAL_RELATIVE = 'reviews/remaining_ocr_tk_review_001/ocr_finish_review_decisions.json'
EXPECTED_REVIEW_CONTENT_SHA256 = '974576ff4e54ec13b5e8e9fadd479aecae2797fb6a3ddb9db0ee5f588118c37f'
EXPECTED_INPUTS = {
    "runs/remaining_working_005/ambiguous_lot_observations.json": "5b62dee0ae9c9c6306aab8929d82799fc6d79aa5c15f78df6aa769060d2cda4d",
    "runs/remaining_working_005/burial_related_working_records.csv": "b3f68e44cdaabb81c112373b4015ba629ee35bf8c1b2709ea3fcd14c06028990",
    "runs/remaining_working_005/deferred_fields.json": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
    "runs/remaining_working_005/deferred_fields.original.json": "cdf14868d497b2c8cadc0c122dfbe49ca07e854eff383c355eedaf26049d7b30",
    "runs/remaining_working_005/division_conflicts.csv": "b51eb5c3104d3c6074feefc78160d7e63929e846cd618ea25d5ef126cdf5c203",
    "runs/remaining_working_005/division_conflicts.json": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
    "runs/remaining_working_005/division_conflicts.original.json": "52830dc29488f9c53dbdd8608f7b77fbbbb6367ab70099a603237ff725cd3a57",
    "runs/remaining_working_005/final_date_findings.json": "67533c0166d8adf03bd62970d4ee2be1f49f605598f965322494b340c41766a8",
    "runs/remaining_working_005/final_ocr_date_flag_reviews.json": "96c01bf20e5c2ba612e24a817b02d6d9761d816daafa8be8f85667099725c255",
    "runs/remaining_working_005/final_ocr_field_changes.json": "876f601e3210d21e2861faa0c66aa09504bdf9da5ba93d5c2c070c0783171b77",
    "runs/remaining_working_005/final_ocr_source_observations.json": "cdd53fef40523bdd7086783872620b5987a8b1c380514da79f165aba9201a800",
    "runs/remaining_working_005/group_burials.json": "bdc07d4823e870651988dfeaf20f23280e9ca9418cba1947a5b57efcddb2f192",
    "runs/remaining_working_005/group_members.csv": "6766c87594e5b8d2d1a032929072b75e0d512e813f3b9024bf717d08b2f4f9ce",
    "runs/remaining_working_005/group_members.json": "e9c3e2b6af0a3d7383bf5062b4d897efba695c72490740b64527e72ed010498e",
    "runs/remaining_working_005/input_field_review_decisions.json": "349eeb8bbc0689b28fa20bdac149a4c746bec6f159a7bec46f7da0f090cbed6b",
    "runs/remaining_working_005/lot_heading_repairs.json": "57115fc0a8947f06a5d4f38dc3747d59afe5eb0fa960e34bb8901521fc117b06",
    "runs/remaining_working_005/ocr_finish_audit_summary.json": "6d1c73b5a0b7a1b89514b6b0a9c6cc29725a1463dd87697f3c9c508fd5d9087c",
    "runs/remaining_working_005/recovered_source_entries.json": "bc900d698a3efacfa0c4e7a5fb67b67aefeea6a3d2b641da3dffab9356be8dc6",
    "runs/remaining_working_005/resolved_division_conflicts.json": "2280d4c434580b656b4fb1186c6485bd8c19dbeef5a342041f701fa330b110c0",
    "runs/remaining_working_005/source_checked_changes.json": "67a8ad2c8c1e66fc80c517a416ff2277709b89272fff01dc741a95309ca687d6",
    "runs/remaining_working_005/source_observations.json": "eed1ff7d036a711742c3112c33912a6abbf8d9297a9c94104e142207e4916b31",
    "runs/remaining_working_005/source_specific_dates.json": "2569ada1604060b2c8b2164a3fecf8faf2460e3e3660966d50ada7088ed880c6",
    "runs/remaining_working_005/summary.json": "4795b543551dd8d565df82c467033e54c0ad0aa1930ba982bd41e79206d662ca",
    "runs/remaining_working_005/summary.original.json": "73fc47dea2ce0d1949a68e19c57df45519c547b663a87945b93349eeb6a70a8a",
    "runs/remaining_working_005/working_records.csv": "1e669235cb6e89090d9f01d905599795a5611bd2aad9e6c57a6b3ff3ad1a595e",
    "runs/remaining_working_005/working_records.json": "807e6b9251f73652e4e458ba7a6bfe9ed5297cec507f9923ea09c75cb5080851",
    "runs/remaining_map_crosswalk_004/approved_crosswalk.json": "d205b6efeffb7fdcf0c6bc00ce6fc0df5f2db32ad8248be3725a62de3b0a281e",
    "runs/remaining_map_crosswalk_004/map_link_candidates.csv": "cc7238a63fcf0f169133e9b2a34427a6348411058fe189d98e46c5f853bceb8b",
    "runs/remaining_map_crosswalk_004/pending_map_entries.csv": "e20f96f82e689fec769fd89da12cd124be2a47098a5ec5ed88001e211f92f5ef",
    "runs/remaining_map_crosswalk_004/summary.json": "8edef78b8c54b81a063cdc769d1f961615d0bcc9b847fc8cbe317dcac7aef938",
    "reviews/remaining_ocr_tk_review_001/review_queue.json": "eb0452eb70c863b13a5a42391ee2d60f3b4f0eaa6d05744ea66fc62179283b31",
    "reviews/remaining_ocr_tk_review_001/ocr_finish_review_decisions.json": "0e00cd93062ae6f038695fc98baaf356a83631df281f6ee4cd75f64f4b844c70"
}


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1048576), b''):
            h.update(block)
    return h.hexdigest()


def verify_inputs(project):
    if not EXPECTED_INPUTS:
        raise ValueError('Input fingerprints are missing; do not use this incomplete release.')
    for relative, expected in EXPECTED_INPUTS.items():
        path = project / relative
        if relative == JOURNAL_RELATIVE and path.is_file():
            journal = load(path)
            core = {key: journal[key] for key in ('schema','queue_sha256','source_snapshot',
                                                 'source_snapshot_sha256','decisions','history')}
            fingerprint = hashlib.sha256(json.dumps(core,sort_keys=True,ensure_ascii=False,
                                                     separators=(',',':')).encode()).hexdigest()
            if fingerprint == EXPECTED_REVIEW_CONTENT_SHA256:
                # Closing the GUI may update only the cursor and save timestamp.
                continue
        if not path.is_file() or sha(path) != expected:
            raise ValueError('Input missing or changed: ' + relative
                             + '. Preserve the current file and send the updated snapshot/journal; do not bypass this guard.')


def readcsv(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        return list(reader), reader.fieldnames


def writecsv(path, rows, fields):
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction='raise')
        writer.writeheader()
        writer.writerows(rows)


def validate_review(queue, journal, records, queue_hash, records_hash):
    if (queue.get('schema') != 'cemetery-ocr-tk-review-1.0'
            or journal.get('schema') != 'cemetery-ocr-tk-decisions-1.0'
            or journal.get('queue_sha256') != queue_hash
            or journal.get('source_snapshot_sha256') != records_hash
            or queue.get('source_snapshot_sha256') != records_hash):
        raise ValueError('Review schema or snapshot/queue fingerprint differs.')
    by = {r['candidate_id']: r for r in records}
    if len(by) != len(records) or len(records) != 5638:
        raise ValueError('Working entry inventory differs.')
    tasks = {}
    for entry in queue['records']:
        cid = entry['candidate_id']
        if cid not in by or entry['source_evidence_sha256'] != by[cid]['source_evidence_sha256']:
            raise ValueError('Queue source evidence differs: ' + cid)
        for item in entry['items']:
            key = cid + ':' + item['field']
            if key in tasks:
                raise ValueError('Duplicate task: ' + key)
            if item['kind'] == 'value' and by[cid]['working_values'][item['field']] != item['current_value']:
                raise ValueError('Current field differs from queue: ' + key)
            tasks[key] = (entry, item)
    if len(tasks) != 425 or len(queue['records']) != 199 or set(tasks) != set(journal['decisions']):
        raise ValueError('Expected all 425 tasks on 199 entries, with no missing or extra decisions.')

    def check(key, decision):
        if key not in tasks:
            raise ValueError('Unknown review key: ' + key)
        entry, item = tasks[key]
        action = decision.get('action')
        if (decision.get('candidate_id') != entry['candidate_id']
                or decision.get('field') != item['field']
                or decision.get('snapshot_value') != item['current_value']
                or decision.get('previous_value') != item['previous_value']
                or decision.get('source_evidence_sha256') != entry['source_evidence_sha256']
                or decision.get('source_pdf_sha256') != entry['source_pdf_sha256']
                or decision.get('book') != entry['book']
                or decision.get('pdf_page') != entry['pdf_page']):
            raise ValueError('Review evidence or field binding differs: ' + key)
        if action not in ('confirm', 'correct', 'printed_blank', 'defer'):
            raise ValueError('Unknown review action: ' + key)
        if item['kind'] == 'context' and action not in ('confirm', 'defer'):
            raise ValueError('Context cannot be edited as a normal field: ' + key)
        if action in ('confirm', 'defer') and decision.get('value') != item['current_value']:
            raise ValueError('Confirmation or deferral differs from its snapshot value: ' + key)
        if action == 'printed_blank' and decision.get('value') is not None:
            raise ValueError('Printed blank is not null: ' + key)
        if action == 'correct' and (decision.get('value') is None or not str(decision['value']).strip()):
            raise ValueError('Empty correction: ' + key)

    for key, decision in journal['decisions'].items():
        check(key, decision)
    replay = {}
    for event in journal['history']:
        key = event['key']
        if event.get('previous_decision') != replay.get(key):
            raise ValueError('Decision history chain differs: ' + key)
        check(key, event['new_decision'])
        replay[key] = event['new_decision']
    if replay != journal['decisions']:
        raise ValueError('Latest decisions do not match the recorded history.')
    actions = collections.Counter(d['action'] for d in journal['decisions'].values())
    if actions != collections.Counter(confirm=394, correct=9, printed_blank=22):
        raise ValueError('Returned journal action inventory differs from this reviewed release.')
    return by, tasks, actions


def normalize_date(value):
    """Remove whitespace only when the result is a single, explicit ISO-shaped date."""
    if not isinstance(value, str):
        raise ValueError('A corrected date must be text.')
    compact = re.sub(r'\s+', '', value)
    if not re.fullmatch(r'\d{4}(?:-\d{2}){0,2}', compact):
        raise ValueError('Corrected date is not a single YYYY[-MM[-DD]] value: ' + repr(value))
    if not re.fullmatch(r'[\d\s-]+', value):
        raise ValueError('Date contains unexpected non-date characters.')
    return compact


def date_findings(records):
    findings = []
    for record in records:
        if record['section'] == 'APPENDIX' or record.get('exclude_from_burial_export'):
            continue
        values = record['working_values']
        parsed = {}
        def issue(field, value, reason):
            findings.append(dict(candidate_id=record['candidate_id'], book=record['book'],
                pdf_pages=record['pdf_pages'], name=values['Full name'] or record.get('group_label_as_printed'),
                field=field, value=value, reason=reason,
                disposition='retained_source_finding_after_targeted_human_review',
                source_evidence_sha256=record['source_evidence_sha256']))
        for field in DATE_FIELDS:
            text = values[field]
            if text in (None, ''):
                parsed[field] = None
                continue
            if not isinstance(text, str) or not re.fullmatch(r'\d{4}(?:-\d{2}){0,2}', text):
                issue(field, text, 'unparsed_working_date')
                parsed[field] = None
                continue
            parts = list(map(int, text.split('-')))
            try:
                value = datetime.date(parts[0], parts[1] if len(parts)>1 else 1, parts[2] if len(parts)>2 else 1)
            except ValueError:
                issue(field, text, 'invalid_calendar_date_as_printed')
                parsed[field] = None
                continue
            parsed[field] = (value, len(parts))
        for first, last, reason in [('Birthday','Death Day','birth_after_death_as_recorded'),
                                     ('Death Day','Burial','burial_before_death_as_recorded')]:
            a, b = parsed[first], parsed[last]
            if a and b and a[1] == b[1] == 3 and a[0] > b[0]:
                issue(first+' / '+last, str(values[first])+' / '+str(values[last]), reason)
        a, b = parsed['Death Day'], parsed['Burial']
        if a and b and a[1] == b[1] == 3 and (b[0]-a[0]).days > 365:
            issue('Death Day / Burial', str(values['Death Day'])+' / '+str(values['Burial']),
                  'long_interval_not_automatically_an_error')
    return findings


def run(project, working_output=None, map_output=None):
    project = project.resolve()
    base = project/'runs/remaining_working_005'
    links = project/'runs/remaining_map_crosswalk_004'
    queue_path = project/'reviews/remaining_ocr_tk_review_001/review_queue.json'
    decisions_path = project/'reviews/remaining_ocr_tk_review_001/ocr_finish_review_decisions.json'
    out = project/(working_output or Path('runs/remaining_working_006'))
    linkout = project/(map_output or Path('runs/remaining_map_crosswalk_005'))
    if out.exists() or linkout.exists() or out.resolve() == linkout.resolve():
        raise ValueError('Choose distinct new output directories; existing snapshots will not be overwritten.')
    for target in (out.resolve(), linkout.resolve()):
        if any(source.resolve() == target or source.resolve() in target.parents for source in (base, links)):
            raise ValueError('Outputs must not be inside an input snapshot.')
    verify_inputs(project)
    records = load(base/'working_records.json')
    originals = copy.deepcopy(records)
    queue, journal = load(queue_path), load(decisions_path)
    by, tasks, actions = validate_review(queue, journal, records, sha(queue_path), sha(base/'working_records.json'))
    journal_hash = sha(decisions_path)
    changes, normalizations, contexts, date_selections = [], [], [], []
    scalar_decisions = 0
    for key, decision in journal['decisions'].items():
        cid, field = decision['candidate_id'], decision['field']
        record = by[cid]
        if field == '_record_context':
            contexts.append(decision)
            record['working_interpretation_review'] = dict(action=decision['action'],
                reviewed_context=decision['value'], journal_sha256=journal_hash,
                reviewed_at=decision['reviewed_at'], review_note=decision['review_note'])
            continue
        scalar_decisions += 1
        action = decision['action']
        if action == 'defer':
            continue
        value = decision['value']
        if action == 'correct' and field in DATE_FIELDS:
            normalized = normalize_date(value)
            if normalized != value:
                normalizations.append(dict(candidate_id=cid, field=field, journal_value=value,
                    normalized_working_value=normalized, rule='Remove embedded whitespace only; digits and hyphens unchanged.'))
            value = normalized
        old = record['working_values'][field]
        if old != value:
            changes.append(dict(candidate_id=cid, field=field, previous_value=old,
                journal_value=decision['value'], new_value=value, decision=action,
                previous_status=record['working_field_status'][field],
                source_evidence_sha256=record['source_evidence_sha256']))
        record['working_values'][field] = value
        record['working_field_status'][field] = 'human_ocr_finish_'+action
        if action == 'correct' and field in DATE_FIELDS:
            matches = [a['source_label'] for a in record.get('source_specific_date_assertions', [])
                       if a['field'] == field and a['value'] == value]
            selection = dict(candidate_id=cid, field=field, selected_working_value=value,
                prior_source_checked_snapshot_value=old, journal_value=decision['value'],
                matching_explicit_source_labels=matches, selection_basis='User correction in completed Tkinter review.',
                printed_evidence_preserved=True, independent_historical_verification=False,
                source_evidence_sha256=record['source_evidence_sha256'], journal_sha256=journal_hash)
            date_selections.append(selection)
            record.setdefault('reviewed_date_values', {})[field] = selection
    for entry in queue['records']:
        record = by[entry['candidate_id']]
        record['completed_ocr_finish_review'] = dict(journal_sha256=journal_hash,
            queue_sha256=sha(queue_path), targeted_items=len(entry['items']), all_targeted_items_reviewed=True,
            ordinary_fields_exhaustively_validated=False,
            reviewed_fields=[i['field'] for i in entry['items'] if i['kind'] == 'value'])
    if len(changes) != 11 or len(normalizations) != 6 or len(contexts) != 41 or scalar_decisions != 384:
        raise ValueError('Unexpected merge or normalization counts.')
    if len(date_selections) != 9 or {x['field'] for x in changes} != {'Lot division','Birthday','Death Day','Burial'}:
        raise ValueError('Unexpected changed-field scope.')
    for before in originals:
        after = by[before['candidate_id']]
        for key, value in before.items():
            if key not in ('working_values','working_field_status') and after[key] != value:
                raise ValueError('An existing evidence or metadata field was altered: '+before['candidate_id']+':'+key)
    findings = date_findings(records)
    reason_counts = dict(collections.Counter(x['reason'] for x in findings))
    if len(findings) != 82 or reason_counts.get('unparsed_working_date', 0):
        raise ValueError('Date findings differ from the checked merge.')
    map_rows, map_fields = readcsv(links/'map_link_candidates.csv')
    pending, _ = readcsv(links/'pending_map_entries.csv')
    approved = load(links/'approved_crosswalk.json')
    if len(map_rows) != 5588 or len(pending) != 40 or len(approved) != 114:
        raise ValueError('Crosswalk inventory differs.')
    # None and empty string both mean no printed division; no location has changed.
    for change in changes:
        if change['field'] == 'Lot division' and (change['previous_value'] or change['new_value']):
            raise ValueError('Nonblank location change needs a separate crosswalk review.')
    if any((by[row['candidate_id']]['working_values']['Lot division'] or '') != row['lot_division'] for row in map_rows):
        raise ValueError('Map division values differ from working values.')
    result = dict(review_merge_version=VERSION, working_snapshot=str(out.relative_to(project)),
        map_crosswalk_snapshot=str(linkout.relative_to(project)), review_items_completed=425,
        reviewed_source_entries=199, scalar_fields_reviewed=384, entry_interpretations_confirmed=41,
        confirmations=actions['confirm'], corrections=actions['correct'], printed_blank_decisions=actions['printed_blank'],
        deferred_items=0, working_values_changed=11, date_values_changed=9,
        blank_division_representations_normalized=2, embedded_date_linebreaks_normalized=6,
        approved_crosswalk_entries_preserved=114, pending_map_entries=40, pending_lot_cases=10,
        source_date_findings_retained=82, targeted_review_complete=True,
        whole_records_validated=0, original_files_modified=False, gis_joins_changed=0, validation_complete=False)
    (project/'runs').mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='ocr_review_merge_stage_', dir=project/'runs'))
    created = []
    try:
        work_stage, link_stage = stage/'working', stage/'crosswalk'
        shutil.copytree(base, work_stage)
        shutil.copytree(links, link_stage)
        save(work_stage/'working_records.json', records)
        for filename in ('working_records.csv','burial_related_working_records.csv'):
            rows, fields = readcsv(base/filename)
            for row in rows:
                record = by[row['candidate_id']]
                for field in record['working_values']:
                    row[field] = record['working_values'][field]
            writecsv(work_stage/filename, rows, fields)
        shutil.copyfile(decisions_path, work_stage/'input_ocr_finish_review_decisions.json')
        shutil.copyfile(queue_path, work_stage/'input_ocr_finish_review_queue.json')
        save(work_stage/'ocr_finish_human_value_changes.json', changes)
        save(work_stage/'ocr_finish_review_normalizations.json', normalizations)
        save(work_stage/'reviewed_date_selections.json', date_selections)
        save(work_stage/'reviewed_entry_interpretations.json', contexts)
        save(work_stage/'ocr_finish_human_review_summary.json', result)
        history = work_stage/'prior_snapshot_diagnostics'
        history.mkdir(exist_ok=True)
        for filename in ('final_date_findings.json','ocr_finish_audit_summary.json'):
            shutil.copyfile(base/filename, history/filename)
        save(work_stage/'final_date_findings.json', findings)
        audit = load(base/'ocr_finish_audit_summary.json')
        audit.update(review_merge_version=VERSION, targeted_human_review_complete=True,
            targeted_human_review_items=425, targeted_human_review_entries=199,
            final_date_findings_after_human_review=82, final_date_findings_by_reason=reason_counts,
            working_dates_selected_by_user=9, interpretation_changes_not_claimed_as_literal_OCR_corrections=True,
            remaining_unparsed_scalar_dates=0, whole_records_validated=0, validation_complete=False)
        save(work_stage/'ocr_finish_audit_summary.json', audit)
        summary = load(base/'summary.json')
        summary['prior_summary_before_human_ocr_review'] = copy.deepcopy(summary)
        summary.update(review_merge_version=VERSION, base_checkpoint='runs/remaining_working_005',
            targeted_human_review_complete=True, targeted_human_review_items=425,
            targeted_human_review_entries=199, human_ocr_finish_corrections=9,
            human_ocr_finish_value_changes=11, human_ocr_finish_normalizations=6,
            human_ocr_finish_deferred_items=0, whole_records_validated=0, validation_complete=False,
            review_merge_input_sha256=dict(working_records=sha(base/'working_records.json'),
                queue=sha(queue_path),review_decisions=journal_hash,prior_map_summary=sha(links/'summary.json')))
        summary['limitations'].append('Completed review covers 425 targeted items on 199 entries; it is not exhaustive validation of every ordinary record. User-selected working dates remain distinct from printed source evidence.')
        save(work_stage/'summary.json', summary)
        link_summary = load(links/'summary.json')
        link_summary['prior_summary_before_human_ocr_review'] = copy.deepcopy(link_summary)
        link_summary.update(review_merge_version=VERSION,working_snapshot=str(out.relative_to(project)),
            targeted_human_review_complete=True, human_review_value_changes=11,
            pending_map_entries=40,pending_lot_cases=10,gis_joins_changed=0,validation_complete=False)
        link_summary['input_sha256'] = dict(working_records=sha(work_stage/'working_records.json'),
            map_reference=load(links/'summary.json')['input_sha256']['map_reference'],
            prior_working_records=sha(base/'working_records.json'),review_decisions=journal_hash,
            prior_map_summary=sha(links/'summary.json'))
        save(link_stage/'summary.json', link_summary)
        for filename in ('approved_crosswalk.json','map_link_candidates.csv','pending_map_entries.csv'):
            if sha(link_stage/filename) != sha(links/filename):
                raise ValueError('Crosswalk content was unexpectedly changed: ' + filename)
        if sha(work_stage/'input_field_review_decisions.json') != sha(base/'input_field_review_decisions.json'):
            raise ValueError('Earlier human review journal changed.')
        if sha(work_stage/'input_ocr_finish_review_decisions.json') != journal_hash:
            raise ValueError('Returned review journal was not preserved exactly.')
        report = ['# Completed OCR review merge','', 'Completed: December 7, 2026','',
            '425 / 425 review items completed on 199 source entries; no deferrals.',
            'Nine user date corrections applied. Six contain embedded line breaks removed as formatting only. Two blank lot divisions change from empty text to null without changing location.',
            'All original source evidence, both human review journals, and 114 approved crosswalk entries are preserved.',
            '', '## Working date selections', '',
            'Some selected dates differ from the printed book. The working date reflects your review; the printed evidence remains separate. Dr. C.E. Cassaday\'s selected 1909-10-31 date matches the IB assertion; CR and TS assertions remain preserved.', '',
            '| Entry | Field | Prior source-checked value | Selected working value |',
            '|---|---|---|---|']
        for item in date_selections:
            report.append('| '+item['candidate_id']+' | '+item['field']+' | '+str(item['prior_source_checked_snapshot_value'])+' | '+item['selected_working_value']+' |')
        report += ['', '## Remaining scope', '',
            '- The targeted review is complete. Whole-record validation remains incomplete; ordinary fields have not all been exhaustively proofread.',
            '- The 40 external location entries / 10 lot cases remain pending. Your existing need_validation lists are unchanged.',
            '- The 50 appendix candidates remain separate and unapplied.',
            '- The 82 retained date findings include source conflicts, impossible printed calendar dates and long intervals; they are not a new queue of 82 unreviewed OCR corrections.',
            '- Use working_values for current data. Literal parser evidence and source-specific assertions remain available for provenance.', '']
        (work_stage/'ocr_finish_human_review_report.md').write_text('\n'.join(report),encoding='utf-8')
        verify_inputs(project)
        if sha(decisions_path) != journal_hash:
            raise ValueError('Journal changed during the merge. Close the reviewer and retry in new output directories.')
        if out.exists() or linkout.exists():
            raise ValueError('An output appeared during staging. No snapshot will be overwritten.')
        out.parent.mkdir(parents=True,exist_ok=True)
        linkout.parent.mkdir(parents=True,exist_ok=True)
        work_stage.rename(out)
        created.append(str(out))
        link_stage.rename(linkout)
        created.append(str(linkout))
        verify_inputs(project)
    except Exception as exc:
        if created:
            raise RuntimeError('Merge stopped after creating: '+', '.join(created)+'. Preserve these outputs; do not rerun blindly. '+str(exc)) from exc
        raise
    finally:
        shutil.rmtree(stage,ignore_errors=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-root',type=Path,default=Path.cwd())
    parser.add_argument('--working-output',type=Path)
    parser.add_argument('--map-output',type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.project_root,args.working_output,args.map_output),indent=2))
    except (OSError,ValueError,KeyError,RuntimeError) as exc:
        parser.exit(1,'Review merge stopped: '+str(exc)+'\n')


if __name__=='__main__':
    main()
