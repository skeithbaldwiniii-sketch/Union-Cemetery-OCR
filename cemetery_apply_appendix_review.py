r"""Apply completed appendix review to a new working snapshot; preserve source evidence.

From project root: .\.venv\Scripts\python.exe .\cemetery_apply_appendix_review.py
Requires remaining_working_006, remaining_map_crosswalk_005 and installed appendix review.
Creates remaining_working_007 and remaining_map_crosswalk_006. Never overwrites a snapshot.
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
import zipfile

VERSION = 'appendix-human-review-1.0'
EXPECTED = {'working_projection': '57484b6b6ed092b9e9b33a97444aad62eb70ca8cdebf8123f80d9dcc20c40ad0', 'journal_projection': 'b43c902677b39611b358a96f93fecf52c7e86b05839aecaa85aebdad09c08b58', 'queue': '4913204eaf4ea39891096d06394f45ad60b4771c1fe133d872a93aa21ee49a38', 'proposals': '5299228988f6b10b3c0141c271e15f4463a8e4c68d4478198be785209e7d04ca', 'comparisons': '1eeda55a9ea4b879f910c1f40cd9450213cf6280872e3326261674e860924fb0', 'crosswalk': {'approved_crosswalk.json': 'd205b6efeffb7fdcf0c6bc00ce6fc0df5f2db32ad8248be3725a62de3b0a281e', 'map_link_candidates.csv': 'cc7238a63fcf0f169133e9b2a34427a6348411058fe189d98e46c5f853bceb8b', 'pending_map_entries.csv': 'e20f96f82e689fec769fd89da12cd124be2a47098a5ec5ed88001e211f92f5ef'}}
CLARIFICATIONS = [
    dict(candidate_id='APPENDIX-P234-011', name='Evelyn L. Ford',
         decision='same_person_site_correction', target_id='B-P228-004',
         prior_site='7', selected_site='11', user_answer='Same person; appendix corrects the site to 11'),
    dict(candidate_id='APPENDIX-P233-013', name='Jane Herndon',
         decision='new_entry', user_answer='make new entry',
         note='Preserve Book I Unknown sites 10 and 12; do not identify or erase the grouped Unknown evidence.'),
    dict(candidate_id='APPENDIX-P233-007', name='Helen G. Passapae',
         decision='additional_burial', user_answer='Yes—add Helen and keep Charles',
         note='Keep Charles Odell Passapae at the same site; no identity link to Charles.'),
]
DATE_FIELDS = ('Birthday', 'Death Day', 'Burial')


def load(p):
    return json.loads(Path(p).read_text(encoding='utf-8-sig'))


def save(p, obj):
    Path(p).write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding='utf-8')


def sha(p):
    h = hashlib.sha256()
    with Path(p).open('rb') as stream:
        for block in iter(lambda: stream.read(1048576), b''):
            h.update(block)
    return h.hexdigest()


def canonical(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def source_projection(records):
    records = copy.deepcopy(records)
    for record in records:
        for key in ('completed_ocr_finish_review', 'working_interpretation_review'):
            if isinstance(record.get(key), dict):
                record[key].pop('journal_sha256', None)
        for item in record.get('reviewed_date_values', {}).values():
            item.pop('journal_sha256', None)
    return canonical(records)


def journal_projection(journal):
    return canonical({k: journal[k] for k in ('schema', 'queue_sha256', 'source_snapshot',
                                             'source_snapshot_sha256', 'decisions', 'history')})


def readcsv(p):
    with Path(p).open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        return list(reader), list(reader.fieldnames)


def writecsv(p, rows, fields):
    with Path(p).open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)


def inventory(folder):
    return {str(p.relative_to(folder)): sha(p) for p in sorted(folder.rglob('*')) if p.is_file()}


def validate(records, queue, journal, proposals):
    if source_projection(records) != EXPECTED['working_projection']:
        raise ValueError('Working record contents differ from the reviewed 006 snapshot. No output written.')
    if journal_projection(journal) != EXPECTED['journal_projection']:
        raise ValueError('Review decisions/history differ from the returned completed journal. Preserve it; request a refreshed merge.')
    if journal['schema'] != 'cemetery-appendix-tk-decisions-1.0' or journal['queue_sha256'] != EXPECTED['queue']:
        raise ValueError('Unexpected appendix review schema or queue binding.')
    by = {r['candidate_id']: r for r in records}
    if len(by) != 5638 or len(records) != 5638:
        raise ValueError('Record IDs or inventory differ.')
    items = {}
    for r in queue['records']:
        original = by[r['candidate_id']]
        if original['source_evidence_sha256'] != r['source_evidence_sha256']:
            raise ValueError('Appendix evidence differs: ' + r['candidate_id'])
        for item in r['items']:
            key = r['candidate_id'] + ':' + item['field']
            if key in items:
                raise ValueError('Duplicate review task: ' + key)
            items[key] = (r, item)
            if item['kind'] == 'value' and original['working_values'][item['field']] != item['previous_value']:
                raise ValueError('Original value differs from the proposal baseline: ' + key)
    if len(items) != 56 or len(queue['records']) != 50 or set(items) != set(journal['decisions']):
        raise ValueError('Expected all 56 review decisions on 50 entries.')
    def check(key, d):
        if key not in items:
            raise ValueError('Unknown decision: ' + key)
        r, item = items[key]
        expected = dict(candidate_id=r['candidate_id'], field=item['field'], action='confirm',
                        value=item['current_value'], snapshot_value=item['current_value'],
                        previous_value=item['previous_value'], source_evidence_sha256=r['source_evidence_sha256'],
                        source_pdf_sha256=r['source_pdf_sha256'], book=r['book'], pdf_page=r['pdf_page'])
        if any(d.get(k) != value for k, value in expected.items()):
            raise ValueError('Review evidence or accepted proposal differs: ' + key)
    replay = {}
    for event in journal['history']:
        key = event['key']
        if event['previous_decision'] != replay.get(key):
            raise ValueError('Review history chain differs: ' + key)
        check(key, event['new_decision'])
        replay[key] = event['new_decision']
    if replay != journal['decisions']:
        raise ValueError('Review history does not reproduce the saved decisions.')
    for key, d in journal['decisions'].items():
        check(key, d)
    if {r['candidate_id'] for r in proposals['records']} != {r['candidate_id'] for r in queue['records']}:
        raise ValueError('Proposal inventory differs from the review queue.')
    return by


def build_records(records, queue, journal, proposals, comparisons, journal_hash):
    records = copy.deepcopy(records)
    by = validate(records, queue, journal, proposals)
    before = copy.deepcopy(by)
    changes, registry, conflicts, evidence = [], [], [], []
    clarifications = {r['candidate_id']: r for r in CLARIFICATIONS}
    def assign(r, field, value, reason, appendix_id):
        old = r['working_values'].get(field)
        if old == value:
            return
        changes.append(dict(candidate_id=r['candidate_id'], field=field, previous_value=old, value=value,
                            prior_status=r['working_field_status'].get(field), reason=reason, appendix_id=appendix_id))
        r['working_values'][field] = value
        r['working_field_status'][field] = 'human_appendix_' + reason
    for qr in queue['records']:
        r = by[qr['candidate_id']]
        for item in qr['items']:
            if item['kind'] == 'value':
                assign(r, item['field'], journal['decisions'][r['candidate_id']+':'+item['field']]['value'],
                       'accepted_transcription_proposal', r['candidate_id'])
    for p in proposals['records']:
        cid = p['candidate_id']
        r = by[cid]
        plats = {re.search(r'Plat / lot ([AB]) ', page['label']).group(1)
                 for page in comparisons['records'][cid]['pages']}
        if len(plats) != 1:
            raise ValueError('Corresponding Book I plat is not unique: ' + cid)
        plat = plats.pop()
        assign(r, 'Plat', plat, 'book_lot_routing', cid)
        target = p['target_id']
        classification = 'same_person_supplement' if target else 'additional_burial'
        decision = journal['decisions'][cid+':_record_context']
        clarification = clarifications.get(cid)
        if target and decision['review_note'].strip().lower() == 'new entry' and not clarification:
            raise ValueError('New-entry note conflicts with an identity link: ' + cid)
        if not target and decision['review_note'].strip().lower() != 'new entry' and not clarification:
            raise ValueError('Additional burial classification needs an explicit decision: ' + cid)
        link = dict(appendix_id=cid, name=r['working_values']['Full name'], plat=plat,
                    classification=classification, target_id=target, review_note=decision['review_note'],
                    reference_target_source=p['target_source'], reference_target_values=copy.deepcopy(p['target_values']),
                    clarification=clarification, appendix_values=copy.deepcopy(r['working_values']),
                    appendix_source_evidence_sha256=r['source_evidence_sha256'],
                    appendix_pdf_page=r['pdf_page'], main_book_pages=[x['pdf_page'] for x in comparisons['records'][cid]['pages']],
                    journal_sha256=journal_hash, reviewed_at=decision['reviewed_at'],
                    plat_a_registry_applied=False if plat == 'A' else None,
                    gis_join_applied=False)
        r['appendix_review'] = copy.deepcopy(link)
        r['working_entry_type'] = ('appendix_supplement_assertion' if target else
                                   'appendix_plat_a_handoff_entry' if plat == 'A' else 'appendix_new_burial_entry')
        r['exclude_from_burial_export'] = bool(target) or plat == 'A'
        if not target and plat == 'B':
            r['is_individual_person_entry'] = True
        if target and plat == 'B':
            main = by[target]
            main.setdefault('appendix_supplements', []).append(copy.deepcopy(link))
            for field, value in r['working_values'].items():
                if value in (None, '') or field in ('Plat','Lot','double check','Last Name','First Name/Initial','Middle Name/Initial'):
                    continue
                current = main['working_values'].get(field)
                evidence.append(dict(target_id=target, appendix_id=cid, field=field, value=value,
                    source_pdf_page=r['pdf_page'], source_evidence_sha256=r['source_evidence_sha256'],
                    disposition='later_appendix_source_assertion'))
                if field == 'Site' and cid == 'APPENDIX-P234-011':
                    if str(current) != '7' or str(value) != '11':
                        raise ValueError('Evelyn Ford site correction baseline differs.')
                    assign(main, field, value, 'explicit_site_correction', cid)
                elif field == 'Full name' and current != value:
                    if target not in ('B-P193-012','B-P281-010'):
                        raise ValueError('Unexamined main-book name difference: ' + target)
                    main.setdefault('appendix_name_aliases', []).append(dict(value=current,
                        basis='Prior working name retained before selecting confirmed appendix full name.',appendix_id=cid))
                    assign(main, field, value, 'confirmed_appendix_full_name', cid)
                elif field == 'notes' and current and re.sub(r'\s+','',str(current)) == re.sub(r'\s+','',str(value)):
                    assign(main, field, value, 'confirmed_note_whitespace', cid)
                elif current in (None, ''):
                    assign(main, field, value, 'fill_missing_from_later_source', cid)
                elif field == 'Lot division' and (current or '') == (value or ''):
                    continue
                elif current != value:
                    conflicts.append(dict(target_id=target, appendix_id=cid, field=field,
                        main_book_working_value=current, appendix_value=value,
                        disposition='both_sources_retained; existing_working_value_preserved',
                        is_date_conflict=field in DATE_FIELDS))
            link['integration'] = 'supplement_attached; missing_fields_filled; nonblank_conflicts_retained'
        elif plat == 'A':
            link['integration'] = 'handoff_for_current_plat_a_registry; no_workbook_edit'
        else:
            link['integration'] = 'additional_burial_in_remaining_working_export; GIS_not_assigned'
        registry.append(link)
    # Every source assertion, raw segment, source hash and previous review annotation survives.
    allowed = {'working_values','working_field_status','working_entry_type','exclude_from_burial_export','is_individual_person_entry'}
    for cid, original in before.items():
        for key, value in original.items():
            if key not in allowed and by[cid].get(key) != value:
                raise ValueError('Original evidence changed: ' + cid + ':' + key)
    return records, changes, registry, conflicts, evidence


def date_findings(records):
    findings = []
    for r in records:
        if r.get('exclude_from_burial_export'):
            continue
        if r['section'] == 'APPENDIX' and r.get('working_entry_type') != 'appendix_new_burial_entry':
            continue
        values, parsed = r['working_values'], {}
        def issue(field, value, reason):
            findings.append(dict(candidate_id=r['candidate_id'], book=r['book'], pdf_pages=r['pdf_pages'],
                name=values['Full name'] or r.get('group_label_as_printed'), field=field, value=value, reason=reason,
                disposition='retained_source_finding_after_appendix_review', source_evidence_sha256=r['source_evidence_sha256']))
        for f in DATE_FIELDS:
            value = values[f]
            parsed[f] = None
            if value in (None, ''):
                continue
            if not isinstance(value,str) or not re.fullmatch(r'\d{4}(?:-\d{2}){0,2}',value):
                issue(f,value,'unparsed_working_date'); continue
            parts = [int(x) for x in value.split('-')]
            try:
                parsed[f] = (datetime.date(parts[0],parts[1] if len(parts)>1 else 1,parts[2] if len(parts)>2 else 1),len(parts))
            except ValueError:
                issue(f,value,'invalid_calendar_date_as_printed')
        for a,b,reason in [('Birthday','Death Day','birth_after_death_as_recorded'),('Death Day','Burial','burial_before_death_as_recorded')]:
            if parsed[a] and parsed[b] and parsed[a][1]==parsed[b][1]==3 and parsed[a][0]>parsed[b][0]:
                issue(a+' / '+b,str(values[a])+' / '+str(values[b]),reason)
        a,b=parsed['Death Day'],parsed['Burial']
        if a and b and a[1]==b[1]==3 and (b[0]-a[0]).days>365:
            issue('Death Day / Burial',str(values['Death Day'])+' / '+str(values['Burial']),'long_interval_not_automatically_an_error')
    return findings


def registry_csv(path, registry):
    fields = ['appendix_id','target_id','classification','plat','integration','review_note','main_book_pages',
              'Full name','Lot','Lot division','Site','Birthday','Death Day','Burial','Place of Death','notes']
    rows=[]
    for item in registry:
        row=dict(item)
        row.update(item['appendix_values'])
        row['main_book_pages']=';'.join(map(str,item['main_book_pages']))
        rows.append(row)
    writecsv(path,rows,fields)


def collect_plat_a_context(project, work):
    """Package current A working tables/registries read-only; do not select or edit one."""
    paths=set()
    for filename in ('working_data.json','association_registry.json'):
        for path in (project/'runs').rglob(filename):
            if not path.is_file():
                continue
            paths.add(path)
            for parent in (path.parent,path.parent.parent):
                if (parent/'summary.json').is_file():
                    paths.add(parent/'summary.json')
    manifest={str(p.relative_to(project)).replace('\\','/'):sha(p) for p in sorted(paths)}
    with zipfile.ZipFile(work/'Plat_A_Context_For_Appendix_001.zip','w',compression=zipfile.ZIP_DEFLATED) as archive:
        for p in sorted(paths):
            archive.write(p,str(p.relative_to(project)).replace('\\','/'))
        archive.writestr('context_manifest.json',json.dumps(dict(files=manifest,
            note='Read-only copies of available Plat A working tables/association registries. Multiple versions are intentional; establish the latest coherent snapshot before applying the appendix handoff.'),indent=2))
        archive.write(work/'plat_a_appendix_handoff.json','plat_a_appendix_handoff.json')
        archive.write(work/'appendix_chat_clarifications.json','appendix_chat_clarifications.json')
    for p in paths:
        if sha(p)!=manifest[str(p.relative_to(project)).replace('\\','/')]:
            raise ValueError('A Plat A context input changed while it was being packaged: '+str(p))
    return len([p for p in paths if p.name in ('working_data.json','association_registry.json')])


def run(project, check_only=False):
    project = Path(project).resolve()
    base, links = project/'runs/remaining_working_006', project/'runs/remaining_map_crosswalk_005'
    review = project/'reviews/appendix_review_001'
    out, linkout = project/'runs/remaining_working_007', project/'runs/remaining_map_crosswalk_006'
    if out.exists() or linkout.exists():
        raise ValueError('Output 007 or crosswalk 006 already exists. Preserve it; this script never overwrites snapshots.')
    qpath, jpath = review/'review_queue.json', review/'appendix_review_decisions.json'
    ppath, cpath = review/'appendix_proposals.json', review/'split_screen_001/page_comparisons.json'
    for path,key in [(qpath,'queue'),(ppath,'proposals'),(cpath,'comparisons')]:
        if sha(path) != EXPECTED[key]:
            raise ValueError('Installed review artifact differs: ' + str(path))
    for name, expected in EXPECTED['crosswalk'].items():
        if sha(links/name) != expected:
            raise ValueError('Crosswalk input differs: ' + name)
    frozen = {base:inventory(base), links:inventory(links)}
    review_hashes = {p:sha(p) for p in (qpath,jpath,ppath,cpath)}
    def unchanged():
        for folder, manifest in frozen.items():
            if inventory(folder) != manifest:
                raise ValueError('An input snapshot changed during the merge: ' + str(folder))
        for p, fingerprint in review_hashes.items():
            if sha(p) != fingerprint:
                raise ValueError('Review input changed during the merge; close the reviewer: ' + str(p))
    original = load(base/'working_records.json')
    queue,journal,proposals,comparisons = map(load,(qpath,jpath,ppath,cpath))
    records,changes,registry,conflicts,evidence = build_records(original,queue,journal,proposals,comparisons,sha(jpath))
    by = {r['candidate_id']:r for r in records}
    new_b = [x for x in registry if x['plat']=='B' and not x['target_id']]
    a_handoff = [x for x in registry if x['plat']=='A']
    findings = date_findings(records)
    approved = load(links/'approved_crosswalk.json')
    pending,_ = readcsv(links/'pending_map_entries.csv')
    if len(approved)!=114 or len(pending)!=40 or len(new_b)!=8 or len(a_handoff)!=20:
        raise ValueError('Unexpected crosswalk or reconciliation inventory.')
    result = dict(review_merge_version=VERSION,working_snapshot='runs/remaining_working_007',
        map_crosswalk_snapshot='runs/remaining_map_crosswalk_006',review_items_completed=56,
        reviewed_appendix_entries=50,confirmed_same_person_links=37,confirmed_additional_burials=13,
        accepted_transcription_proposals=6,working_value_changes=len(changes),
        main_book_missing_fields_filled=sum(x['reason']=='fill_missing_from_later_source' for x in changes),
        main_book_names_updated=sum(x['reason']=='confirmed_appendix_full_name' for x in changes),
        main_book_notes_normalized=sum(x['reason']=='confirmed_note_whitespace' for x in changes),
        evelyn_ford_site='11',additional_plat_b_burials_exported=8,
        plat_a_registry_handoff_entries=20,plat_a_linked_updates=15,plat_a_additional_entries=5,
        plat_a_workbook_modified=False,nonblank_source_differences_retained=len(conflicts),
        date_source_conflicts_retained=sum(x['is_date_conflict'] for x in conflicts),
        active_record_date_findings=len(findings),approved_crosswalk_entries_preserved=114,
        existing_pending_map_entries_preserved=40,appendix_entries_awaiting_new_map_review=8,
        original_files_modified=False,gis_joins_changed=0,targeted_appendix_review_complete=True,
        whole_records_validated=0,validation_complete=False)
    if check_only:
        unchanged()
        return dict(result,check_only=True)
    stage = Path(tempfile.mkdtemp(prefix='appendix_merge_stage_',dir=project/'runs'))
    published=[]
    try:
        work, cross = stage/'working', stage/'crosswalk'
        shutil.copytree(base,work);shutil.copytree(links,cross)
        save(work/'working_records.json',records)
        all_rows,fields = readcsv(base/'working_records.csv')
        burial_rows,_ = readcsv(base/'burial_related_working_records.csv')
        def update(row):
            r=by[row['candidate_id']]
            row.update(r['working_values'])
            for f in ('working_entry_type','exclude_from_burial_export','is_individual_person_entry'):
                if f in r:row[f]=r[f]
            return row
        all_rows=[update(row) for row in all_rows]
        full_by={r['candidate_id']:r for r in all_rows}
        burial_rows=[update(row) for row in burial_rows]+[copy.deepcopy(full_by[x['appendix_id']]) for x in new_b]
        if len(burial_rows)!=5595 or len({r['candidate_id'] for r in burial_rows})!=5595:
            raise ValueError('Burial export would contain missing/duplicate source IDs.')
        writecsv(work/'working_records.csv',all_rows,fields)
        writecsv(work/'burial_related_working_records.csv',burial_rows,fields)
        for src,name in [(jpath,'input_appendix_review_decisions.json'),(qpath,'input_appendix_review_queue.json'),
                         (ppath,'input_appendix_proposals.json'),(cpath,'input_appendix_page_comparisons.json')]:
            shutil.copyfile(src,work/name)
        save(work/'appendix_chat_clarifications.json',CLARIFICATIONS)
        save(work/'appendix_reconciliation.json',registry)
        registry_csv(work/'appendix_reconciliation.csv',registry)
        save(work/'plat_a_appendix_handoff.json',a_handoff)
        registry_csv(work/'plat_a_appendix_handoff.csv',a_handoff)
        save(work/'appendix_working_value_changes.json',changes)
        save(work/'appendix_field_conflicts.json',conflicts)
        save(work/'appendix_source_field_evidence.json',evidence)
        result['plat_a_context_tables_packaged']=collect_plat_a_context(project,work)
        result['plat_a_context_bundle']='runs/remaining_working_007/Plat_A_Context_For_Appendix_001.zip'
        save(work/'appendix_human_review_summary.json',result)
        prior=work/'prior_snapshot_diagnostics/appendix_merge';prior.mkdir(parents=True)
        for name in ('final_date_findings.json','summary.json'):
            shutil.copyfile(base/name,prior/name)
        save(work/'final_date_findings.json',findings)
        summary=load(base/'summary.json')
        summary.update(appendix_review=result,appendix_reconciled=True,appendix_reconciliation_file='appendix_reconciliation.json',
                       whole_records_validated=0,validation_complete=False)
        save(work/'summary.json',summary)
        # Only descriptive columns change on existing map candidate rows. No join decision changes.
        map_rows,map_fields=readcsv(links/'map_link_candidates.csv')
        for row in map_rows:
            r=by[row['candidate_id']]
            row['site']=r['working_values']['Site']
            row['name']=r['working_values']['Full name']
        writecsv(cross/'map_link_candidates.csv',map_rows,map_fields)
        save(cross/'appendix_burials_not_yet_mapped.json',new_b)
        linksummary=load(links/'summary.json')
        linksummary.update(appendix_review_merge_version=VERSION,working_snapshot='runs/remaining_working_007',
            appendix_new_burials_not_yet_mapped=8,existing_pending_map_entries_preserved=40,
            gis_joins_changed=0,validation_complete=False)
        linksummary['input_sha256']=dict(working_records=sha(work/'working_records.json'),
            prior_map_summary=sha(links/'summary.json'),appendix_review=sha(jpath),
            map_reference=load(links/'summary.json')['input_sha256']['map_reference'])
        save(cross/'summary.json',linksummary)
        for name in ('approved_crosswalk.json','pending_map_entries.csv'):
            if sha(cross/name)!=sha(links/name):raise ValueError('An existing join/pending decision changed.')
        before_rows,_=readcsv(links/'map_link_candidates.csv')
        for old,new in zip(before_rows,map_rows):
            if any(old[k]!=new[k] for k in map_fields if k not in ('site','name')):
                raise ValueError('An existing map association decision changed.')
        report=['# Completed appendix review merge','',
            '56 decisions on 50 appendix entries are complete. 37 entries supplement existing people; 13 are additional burials.',
            'Six accepted transcription proposals are applied to working values. All literal parser/source evidence and earlier review annotations remain intact.',
            'Evelyn L. Ford is linked to the existing person, with working site corrected to 11 by explicit user instruction. Jane Herndon and Helen G. Passapae are additional entries. The earlier Unknown evidence and Charles Odell Passapae remain unchanged.',
            '', '## Integration', '',
            'Plat B: 22 person links attached, missing nonblank appendix values filled, and 8 additional burial entries activated under their existing appendix IDs. Linked appendix assertions are excluded from the burial export to avoid duplicate people.',
            'Plat A: 15 linked updates and 5 additional entries are in plat_a_appendix_handoff.json / .csv. They are not applied to the current Plat A workbook/registry. The fresh OCR IDs are stable source references; match them through the CURRENT association registry before updating or creating people. Do not blindly append the five entries to the workbook.',
            'The confirmed appendix full names Mary E. Hall Lowe and Anne Rea Shiring are selected for their linked records; prior working names remain aliases. An equivalent US Army note is normalized for whitespace. Conflicting nonblank dates remain in appendix_field_conflicts.json: both printed birth dates for Earl E. McNealea and Lillian Brock survive, with the prior working date unchanged. A source-date conflict is not an unresolved OCR reading. Appendix blanks never erase earlier values or notes.',
            'Edna G. Carlisle retains the printed 1996 burial despite the 1993 death; its long-interval finding is retained rather than silently corrected.',
            '', '## GIS and remaining work', '',
            'The 114 approved crosswalk entries and existing 40 external location exceptions are preserved. Eight additional Plat B burial entries need a new map review and have no assigned GIS join. Existing map candidate site/name metadata follows the new working record; join fields are unchanged.',
            'No original books/workbooks, existing snapshots, earlier journals, need_validation notes or GIS layers are modified. Whole-record validation and Plat A registry integration remain incomplete.',
            'Plat_A_Context_For_Appendix_001.zip contains read-only copies of available working_data.json and association_registry.json files, related summaries, and the reviewed appendix handoff. Return it to reconcile the Plat A records against the correct current snapshot. It intentionally retains multiple available versions rather than guessing which one is current.',
            '', '## Counts', '', '```json',json.dumps(result,indent=2),'```','']
        (work/'appendix_human_review_report.md').write_text('\n'.join(report),encoding='utf-8')
        unchanged()
        if out.exists() or linkout.exists():raise ValueError('An output appeared during staging; existing outputs will not be overwritten.')
        work.rename(out);published.append(str(out))
        cross.rename(linkout);published.append(str(linkout))
    except Exception as exc:
        if published:raise RuntimeError('Stopped after publishing '+', '.join(published)+'. Preserve those snapshots. '+str(exc)) from exc
        raise
    finally:
        shutil.rmtree(stage,ignore_errors=True)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-root',type=Path,default=Path.cwd())
    parser.add_argument('--check',action='store_true',help='Verify and preview without creating snapshots.')
    args=parser.parse_args()
    try:
        print(json.dumps(run(args.project_root,args.check),indent=2))
    except (OSError,ValueError,KeyError,RuntimeError) as exc:
        parser.exit(1,'Appendix merge stopped: '+str(exc)+'\n')


if __name__=='__main__':
    main()
