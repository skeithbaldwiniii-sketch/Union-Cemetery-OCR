"""Review the Plat A correction batch in the existing cemetery Tkinter reviewer."""

import argparse
import csv
from datetime import date
import json
from pathlib import Path
import re
import sqlite3

from cemetery_review_new import Decisions, digest, launch

DATE_FIELDS = {"Birthday", "Death Day", "Burial"}
NAME_FIELDS = {"First Name/Initial", "Middle Name/Initial", "Last Name"}
DEATH_DETAIL_FIELDS = {"Place of Death", "Cause of Death", "# Age", "Unit of time"}
FIELD_LABELS = {
    "Place of Death": "Place of death",
    "Cause of Death": "Cause of death",
    "# Age": "Age at death",
    "Unit of time": "Age unit",
    "Birthday": "Birth date",
    "Death Day": "Death date",
    "Burial": "Burial date",
    "First Name/Initial": "First name or initial",
    "Middle Name/Initial": "Middle name or initial",
    "Last Name": "Last name",
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def display_value(value):
    return "(blank)" if value in (None, "") else str(value)


def validate_date(value):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Enter a full date as YYYY-MM-DD.")
    date.fromisoformat(value)


def load_queue(pdf, checkpoint, batch):
    paths = {
        "checkpoint_summary_sha256": checkpoint / "summary.json",
        "working_data_sha256": checkpoint / "working" / "working_data.json",
        "registry_sha256": checkpoint / "working" / "association_registry.json",
        "source_entries_sha256": checkpoint / "working" / "fresh_source_entries.json",
        "correction_batch_sha256": batch,
        "pdf_sha256": pdf,
    }
    provenance = {key: digest(path) for key, path in paths.items()}
    provenance["review_type"] = "plat_a_field_corrections"
    summary = read_json(paths["checkpoint_summary_sha256"])
    if summary.get("association_registry_schema") != "fresh-source-entry-registry-1.0":
        raise ValueError("Select the reviewed Plat A checkpoint, such as reviewed_merge_006.")
    if summary.get("source_pdf_sha256") != provenance["pdf_sha256"]:
        raise ValueError("The PDF differs from Book I used for this checkpoint.")

    working = read_json(paths["working_data_sha256"])
    people = {int(person["excel_row"]): person for person in working["people"]}
    links = read_json(paths["registry_sha256"])
    registry = {int(link["excel_row"]): link for link in links}
    entries = read_json(paths["source_entries_sha256"])
    records = {record["candidate_id"]: record for record in entries}
    if len(registry) != len(links) or len(records) != len(entries) or len(people) != len(working["people"]):
        raise ValueError("The checkpoint contains duplicate row or source IDs.")

    queue = []
    seen = set()
    with batch.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        required = {"excel_row", "pdf_page", "source_candidate_id", "field",
                    "working_selected", "proposed_value", "note"}
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError("Select the original Plat_A_Proposed_Corrections.csv.")
        for change in reader:
            row = int(change["excel_row"])
            field = change["field"]
            candidate = change["source_candidate_id"]
            page = int(change["pdf_page"])
            item_id = f"plat-a:{row}:{field}"
            if item_id in seen or field not in DATE_FIELDS | NAME_FIELDS | DEATH_DETAIL_FIELDS:
                raise ValueError(f"Duplicate or unsupported correction on row {row}: {field}.")
            seen.add(item_id)
            person = people[row]
            link = registry[row]
            record = records[candidate]
            if link["source_candidate_id"] != candidate or link["pdf_page"] != page or record["pdf_page"] != page:
                raise ValueError(f"The source entry or page differs from the batch on row {row}.")
            current = person["selected"][field]
            current_text = "" if current is None else str(current)
            proposed = change["proposed_value"]
            if current_text != change["working_selected"]:
                raise ValueError(f"The working value changed on row {row}, {field}.")
            if not proposed or proposed == current_text:
                raise ValueError(f"The proposed change is blank or identical on row {row}, {field}.")
            if field in DATE_FIELDS:
                validate_date(proposed)
            if field == "# Age":
                if not re.fullmatch(r"[0-9]+", proposed):
                    raise ValueError(f"The age must be a nonnegative whole number on row {row}.")
                if (change.get("working_age_unit") or "") != (person["selected"]["Unit of time"] or ""):
                    raise ValueError(f"The working age unit changed on row {row}.")

            selected = person["selected"]
            full_name = " ".join(str(selected[key]) for key in
                                 ("First Name/Initial", "Middle Name/Initial", "Last Name")
                                 if selected.get(key))
            location = f"Excel row {row} | Lot {selected.get('Lot')} | Site {display_value(selected.get('Site'))}"
            detail = (
                f"{location}\n\nWhat you are deciding\n"
                f"{FIELD_LABELS[field]}: {display_value(current)} → {proposed}\n"
                f"Scan review: {change['note']}\n\n"
                "Accept records the proposed value for this field. Keep records the current value. "
                "Defer leaves the field pending. Each decision is saved separately.\n"
            )
            previous = person.get("reviews", {}).get(field)
            if previous:
                detail += (
                    "\nEarlier decision for this field\n"
                    f"{previous.get('action', 'reviewed')}: {display_value(previous.get('selected_raw'))}\n"
                    f"{previous.get('note') or ''}\n"
                )
            detail += f"\nOCR context (may differ from the scan)\n{record['raw_text']}"
            queue.append({
                "id": item_id,
                "kind": "Date comparison" if field in DATE_FIELDS else "Field comparison",
                "page": page,
                "title": full_name,
                "field": field,
                "original": display_value(current),
                "original_value": current_text,
                "proposed": proposed,
                "proposed_value": proposed,
                "scope": {"excel_row": row, "candidate_id": candidate, "sheet": link["sheet"]},
                "detail": detail,
                "bbox": record["bbox"],
            })
    if not queue:
        raise ValueError("The corrections CSV has no review items.")
    return queue, provenance


class CorrectionDecisions(Decisions):
    """Use the existing decision history and keep a ready-to-send JSON export."""

    def __init__(self, folder, provenance):
        self.export_path = folder / "decisions.json"
        super().__init__(folder / "decisions.sqlite", provenance)

    def save(self, item, action, value, note):
        if action == "custom" and item["field"] in DATE_FIELDS and value:
            try:
                validate_date(value)
            except ValueError as exc:
                raise sqlite3.OperationalError(str(exc)) from exc
        super().save(item, action, value, note)
        try:
            self.export(self.export_path)
        except OSError as exc:
            raise sqlite3.OperationalError(
                f"Decision saved in SQLite, but JSON export failed: {exc}"
            ) from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("batch", type=Path)
    parser.add_argument("--decisions-dir", type=Path,
                        default=Path("reviews/plat_a_field_corrections_001"))
    parser.add_argument("--check", action="store_true", help="Check the inputs without opening Tkinter.")
    args = parser.parse_args()
    try:
        queue, provenance = load_queue(args.pdf, args.checkpoint, args.batch)
        if args.check:
            print(f"{len(queue)} review items ready.")
            return
        args.decisions_dir.mkdir(parents=True, exist_ok=True)
        store = CorrectionDecisions(args.decisions_dir, provenance)
        if store.latest():
            store.export(store.export_path)
        launch(args.pdf, args.decisions_dir, queue, store)
    except (OSError, ValueError, sqlite3.Error, KeyError) as exc:
        parser.exit(1, f"Review could not start: {exc}\n")


if __name__ == "__main__":
    main()
