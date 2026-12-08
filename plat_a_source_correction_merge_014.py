"""Apply exported Plat A field decisions to a new checkpoint and regenerate diagnostics."""

from collections import Counter
import csv
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
import unicodedata

DATE_FIELDS = ("Birthday", "Death Day", "Burial")
NAME_FIELDS = ("First Name/Initial", "Middle Name/Initial", "Last Name")
DEATH_DETAIL_FIELDS = ("Place of Death", "Cause of Death", "# Age", "Unit of time")
AUDIT_FIELDS = DATE_FIELDS + ("Cause of Death", "Place of Death", "# Age", "Unit of time")
CHECKPOINT_FILES = {
    "checkpoint_summary_sha256": "summary.json",
    "working_data_sha256": "working/working_data.json",
    "registry_sha256": "working/association_registry.json",
    "source_entries_sha256": "working/fresh_source_entries.json",
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, payload):
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def text(value):
    return "" if value is None else str(value)


def write_csv(path, rows, columns):
    def excel_safe(value):
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows({key: excel_safe(value) for key, value in row.items()} for row in rows)


def latest_events(export):
    latest = {}
    for event in sorted(export["history"], key=lambda item: item["sequence"]):
        latest[event["item_id"]] = event
    summarized = {
        key: {field: event[field] for field in ("action", "value", "note", "created_utc")}
        for key, event in latest.items()
    }
    if summarized != export["latest"]:
        raise ValueError("The decision history and latest decisions disagree.")
    return latest


def normalize_reviewed_date(value):
    if value == "":
        return {"value": None, "precision": None, "status": "blank"}
    if re.fullmatch(r"[0-9]{4}", value):
        date(int(value), 1, 1)
        precision = "year"
    elif re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
        date.fromisoformat(value + "-01")
        precision = "month"
    elif re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        date.fromisoformat(value)
        precision = "day"
    else:
        raise ValueError(f"Invalid reviewed date: {value!r}.")
    return {"value": value, "precision": precision, "status": "valid"}


def apply_batch(working, registry, records, batch_path, export,
                batch_name="plat_a_field_corrections_001"):
    people = {int(person["excel_row"]): person for person in working["people"]}
    links = {int(link["excel_row"]): link for link in registry}
    if len(people) != len(working["people"]) or len(links) != len(registry):
        raise ValueError("The checkpoint contains duplicate workbook row IDs.")
    decisions = latest_events(export)
    with batch_path.open(encoding="utf-8-sig", newline="") as file:
        batch = list(csv.DictReader(file))
    ids = {f"plat-a:{int(row['excel_row'])}:{row['field']}" for row in batch}
    if not batch or len(ids) != len(batch) or ids != decisions.keys():
        raise ValueError("The export must cover every correction exactly once in its latest decisions.")

    for correction in batch:
        if correction["field"] != "Unit of time":
            continue
        row = int(correction["excel_row"])
        age_id = f"plat-a:{row}:# Age"
        unit_id = f"plat-a:{row}:Unit of time"
        if not people[row]["selected"]["Unit of time"] and people[row]["selected"]["# Age"] in (None, ""):
            if age_id not in decisions:
                raise ValueError(f"Missing the paired age review on row {row}.")
            accepted = {"accept_proposed", "custom"}
            if (decisions[age_id]["action"] in accepted) != (decisions[unit_id]["action"] in accepted):
                raise ValueError(f"Review the age and unit together on row {row}.")

    accepted = {"accept_proposed", "custom"}
    for event in decisions.values():
        row = event["item"]["scope"]["excel_row"]
        field = event["item"]["field"]
        if field not in {"# Age", "Unit of time"} or event["action"] not in accepted or event["value"] != "":
            continue
        paired_field = "Unit of time" if field == "# Age" else "# Age"
        paired = decisions.get(f"plat-a:{row}:{paired_field}")
        if not paired or paired["action"] not in accepted or paired["value"] != "":
            raise ValueError(f"Clear the age and unit together on row {row}.")

    updates = []
    for correction in batch:
        row = int(correction["excel_row"])
        field = correction["field"]
        page = int(correction["pdf_page"])
        candidate = correction["source_candidate_id"]
        person = people[row]
        link = links[row]
        source = records[candidate]
        event = decisions[f"plat-a:{row}:{field}"]
        item = event["item"]
        expected_scope = {"excel_row": row, "candidate_id": candidate, "sheet": person["sheet"]}
        if (field not in DATE_FIELDS + NAME_FIELDS + DEATH_DETAIL_FIELDS
                or link["source_candidate_id"] != candidate
                or link["sheet"] != person["sheet"]
                or link["pdf_page"] != page
                or source["pdf_page"] != page
                or item["page"] != page
                or item["scope"] != expected_scope
                or item["field"] != field
                or item["id"] != event["item_id"]
                or item["original_value"] != correction["working_selected"]
                or item["proposed_value"] != correction["proposed_value"]):
            raise ValueError(f"The batch and source evidence disagree at row {row}, {field}.")
        before = person["selected"][field]
        if text(before) != correction["working_selected"]:
            raise ValueError(f"The working value changed at row {row}, {field}.")
        action, after = event["action"], event["value"]
        if action in {"keep_current", "deferred"}:
            continue
        if action == "accept_proposed":
            if after != correction["proposed_value"]:
                raise ValueError(f"The accepted value differs from the proposal at row {row}, {field}.")
        elif action != "custom":
            raise ValueError(f"Unsupported decision at row {row}, {field}: {action}.")
        if field == "Unit of time" and after and after not in {"years", "months", "weeks", "days", "hours", "minutes"}:
            raise ValueError(f"Enter a plural age unit at row {row}, {field}.")
        if text(before) == after:
            raise ValueError(f"Invalid correction at row {row}, {field}.")

        previous_review = person["reviews"].get(field)
        review = dict(decision_id=event["item_id"], batch=batch_name,
                      action=action, note=event["note"], reviewed_at=event["created_utc"],
                      selected_raw=after, status="reviewed_selection", candidate_id=candidate,
                      pdf_page=page, bbox=source["bbox"])
        change = dict(target="working_person", excel_row=row, sheet=person["sheet"], field=field,
                      before=before, after=after, decision_id=event["item_id"],
                      source_candidate_id=candidate, pdf_page=page, note=event["note"],
                      superseded_decision_id=previous_review["decision_id"] if previous_review else "")
        if field in DATE_FIELDS:
            normalized = normalize_reviewed_date(after)
            change["normalized_before"] = person["normalized_dates"][field]
            change["normalized_after"] = normalized
            person["normalized_dates"][field] = normalized
            review["normalized"] = normalized
        if field == "# Age":
            if not person["selected"]["Unit of time"] and f"plat-a:{row}:Unit of time" not in decisions:
                raise ValueError(f"Missing the paired age-unit review on row {row}.")
            if after and not re.fullmatch(r"[0-9]+", after):
                raise ValueError(f"The age must be a nonnegative whole number on row {row}.")
            if (correction.get("working_age_unit") or "") != (person["selected"]["Unit of time"] or ""):
                raise ValueError(f"The working age unit changed on row {row}.")
            if after:
                after = int(after)
                change["after"] = after
        if after == "":
            after = None
            change["after"] = None
            review["selected_raw"] = None
        if previous_review:
            review["previous_review"] = previous_review
        person["selected"][field] = after
        person["reviews"][field] = review
        person["record_status"] = "partially_reviewed"
        working["review_history"].append({"batch": review["batch"], "event": event})
        working["changes"].append(change)
        updates.append(change)
    working["flags"] = [
        flag for flag in working["flags"]
        if (flag.get("excel_row"), flag.get("field"))
        not in {(change["excel_row"], change["field"]) for change in updates}
    ]
    return people, updates


def comparison_key(value):
    normalized = unicodedata.normalize("NFKC", str(value)).casefold()
    return " ".join(re.findall(r"[^\W_]+", normalized))


def diagnose(people, registry, records):
    discrepancies = []
    chronology = []
    for link in sorted(registry, key=lambda r: (r["pdf_page"], r["excel_row"])):
        row = int(link["excel_row"])
        person = people[row]
        candidate = link["source_candidate_id"]
        fields = records[candidate]["fields"]
        ref = dict(excel_row=row, pdf_page=link["pdf_page"], source_candidate_id=candidate)
        for field in AUDIT_FIELDS:
            selected = person["selected"][field]
            value = fields[field]["value"]
            assertions = fields[field].get("assertions", [])
            is_date = field in DATE_FIELDS
            normalized = person["normalized_dates"][field]["value"] if is_date else selected
            if selected in (None, "") and value in (None, ""):
                if not is_date or not assertions:
                    continue
                reason = "unresolved_source_date_assertion"
            elif value in (None, ""):
                reason = "ocr_missing_or_unparsed"
            elif selected in (None, ""):
                reason = "working_value_blank"
            elif is_date and normalized is None:
                reason = "working_date_unparsed"
            elif comparison_key(value) != comparison_key(normalized):
                reason = "values_differ"
            else:
                continue
            review = person["reviews"].get(field, {})
            discrepancies.append(dict(**ref, field=field, reason=reason, working_selected=selected,
                                      working_normalized=normalized, ocr_candidate=value,
                                      ocr_status=fields[field]["status"],
                                      previous_review_action=review.get("action", ""),
                                      association_status=link["association_status"],
                                      ocr_assertions_json=json.dumps(assertions, ensure_ascii=False)))

        for origin, values in (
            ("working", {field: person["normalized_dates"][field]["value"] for field in DATE_FIELDS}),
            ("ocr_candidate", {field: fields[field]["value"] for field in DATE_FIELDS}),
        ):
            for earlier, later in zip(DATE_FIELDS, DATE_FIELDS[1:]):
                a, b = values[earlier], values[later]
                if (all(isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) for v in (a, b))
                        and a > b):
                    chronology.append(dict(**ref, comparison_basis=origin, earlier_event=earlier,
                                           earlier_value=a, later_event=later, later_value=b,
                                           review_status="check_dates_against_scan"))
    return discrepancies, chronology


def run(checkpoint, batch, review_path, output, batch_number=1):
    if batch_number < 1:
        raise ValueError("Batch number must be positive.")
    batch_name = f"plat_a_field_corrections_{batch_number:03d}"
    if (checkpoint / "reviews" / batch_name).exists():
        raise ValueError(f"Review batch {batch_number} already exists in the checkpoint.")
    if output.exists() or output.resolve().is_relative_to(checkpoint.resolve()):
        raise ValueError("Choose a new output directory outside the input checkpoint.")
    export = read_json(review_path)
    provenance = export["provenance"]
    if provenance["review_type"] != "plat_a_field_corrections":
        raise ValueError("Select the Tkinter export for the Plat A correction batch.")
    inputs = {key: checkpoint / relative for key, relative in CHECKPOINT_FILES.items()}
    inputs["correction_batch_sha256"] = batch
    for key, path in inputs.items():
        if digest(path) != provenance[key]:
            raise ValueError(f"The file differs from the reviewed input: {path}")
    summary = read_json(inputs["checkpoint_summary_sha256"])
    if summary["source_pdf_sha256"] != provenance["pdf_sha256"]:
        raise ValueError("The checkpoint and review refer to different source scans.")
    review_hash = digest(review_path)
    working = read_json(inputs["working_data_sha256"])
    registry = read_json(inputs["registry_sha256"])
    records = {entry["candidate_id"]: entry for entry in read_json(inputs["source_entries_sha256"])}
    people, changes = apply_batch(working, registry, records, batch, export, batch_name)
    discrepancy, chronology = diagnose(people, registry, records)

    date_count = sum(change["field"] in DATE_FIELDS for change in changes)
    stats = dict(field_correction_base=checkpoint.name, working_values_changed=len(changes),
                 date_fields_changed=date_count, name_fields_changed=sum(change["field"] in NAME_FIELDS for change in changes),
                 workbook_rows_changed=len({change["excel_row"] for change in changes}),
                 previous_field_decisions_superseded=sum(bool(c["superseded_decision_id"]) for c in changes),
                 field_discrepancy_flags=len(discrepancy),
                 field_discrepancy_rows=len({row["excel_row"] for row in discrepancy}),
                 field_discrepancies_by_reason=dict(Counter(row["reason"] for row in discrepancy)),
                 chronology_flags=len(chronology),
                 chronology_working_flags=sum(row["comparison_basis"] == "working" for row in chronology),
                 review_export_sha256=review_hash)
    for field, count_key in (("Place of Death", "place_fields_changed"),
                             ("Cause of Death", "cause_fields_changed"),
                             ("# Age", "age_fields_changed"),
                             ("Unit of time", "age_unit_fields_changed")):
        summary.pop(count_key, None)
        count = sum(change["field"] == field for change in changes)
        if count:
            stats[count_key] = count
    summary.update(stats)
    summary["note"] = ("Applied the exported field decisions to working selections. "
                       "Association counts and scan-based chronology evidence are independent of those edits.")
    info = working["summary"]
    info["reviewed_date_fields"] = sum(field in p["reviews"] for p in people.values() for field in DATE_FIELDS)
    info["people_with_reviewed_fields"] = sum(bool(p["reviews"]) for p in people.values())
    info["working_person_changes"] = sum(change["target"] == "working_person" for change in working["changes"])
    info["date_value_changes"] += sum(c.get("normalized_before") != c.get("normalized_after") for c in changes)
    info["flagged_reviewed_fields"] = len(working["flags"])
    info["field_correction_batch"] = stats

    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=output.name + "-staging-", dir=output.parent))
    try:
        shutil.copytree(checkpoint, stage, dirs_exist_ok=True)
        write_json(stage / CHECKPOINT_FILES["working_data_sha256"], working)
        write_json(stage / "summary.json", summary)
        review_dir = stage / "reviews" / batch_name
        review_dir.mkdir(parents=True)
        shutil.copyfile(review_path, review_dir / "decisions.json")
        shutil.copyfile(batch, review_dir / "proposed_corrections.csv")
        change_columns = ("excel_row", "sheet", "field", "before", "after", "source_candidate_id",
                          "pdf_page", "decision_id", "superseded_decision_id", "note")
        write_csv(review_dir / "applied_changes.csv",
                  [{key: c[key] for key in change_columns} for c in changes], change_columns)
        write_csv(review_dir / "field_discrepancy_queue.csv", discrepancy,
                  ("excel_row", "pdf_page", "source_candidate_id", "field", "reason",
                   "working_selected", "working_normalized", "ocr_candidate", "ocr_status",
                   "previous_review_action", "association_status", "ocr_assertions_json"))
        write_csv(review_dir / "chronology_checks.csv", chronology,
                  ("excel_row", "pdf_page", "source_candidate_id", "comparison_basis", "earlier_event",
                   "earlier_value", "later_event", "later_value", "review_status"))
        (stage / "README.txt").write_text(
            "Plat A checkpoint with the reviewed field corrections.\n"
            "Working selections are in working/working_data.json.\n"
            "The decision history, change log and refreshed diagnostics are in "
            f"reviews/{batch_name}.\n",
            encoding="utf-8")
        for key, path in inputs.items():
            if digest(path) != provenance[key]:
                raise ValueError(f"Input changed during application: {path}")
        for key in ("registry_sha256", "source_entries_sha256"):
            if digest(stage / CHECKPOINT_FILES[key]) != provenance[key]:
                raise ValueError(f"Copied input does not match the reviewed file: {key}")
        if digest(review_dir / "decisions.json") != review_hash or digest(review_path) != review_hash:
            raise ValueError("Review export changed during application.")
        if output.exists():
            raise ValueError("The output directory appeared during application.")
        stage.rename(output)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    return stats

