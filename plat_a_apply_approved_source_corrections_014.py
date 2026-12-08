"""Apply the four Book I corrections approved for Plat A batch 14."""

import csv
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from plat_a_source_correction_merge_014 import (
    CHECKPOINT_FILES, digest, read_json, run, write_json,
)

APPROVED_BATCH_SHA256 = "72cf7bc5250cfec0acff7e20e4778762b77ca1c1eac54da194e23d818683b93c"


def main():
    checkpoint = Path("runs/reviewed_fields_013")
    output = Path("runs/reviewed_fields_014")
    batch = Path(__file__).with_name("Plat_A_Approved_Source_Corrections_014.csv")
    provenance = {key: digest(checkpoint / relative) for key, relative in CHECKPOINT_FILES.items()}
    provenance["correction_batch_sha256"] = digest(batch)
    if provenance["correction_batch_sha256"] != APPROVED_BATCH_SHA256:
        raise ValueError("Use the original approved batch CSV from the ZIP.")
    provenance["pdf_sha256"] = digest(Path("data/book_i.pdf"))
    provenance["review_type"] = "plat_a_field_corrections"

    registry = read_json(checkpoint / CHECKPOINT_FILES["registry_sha256"])
    sheets = {int(link["excel_row"]): link["sheet"] for link in registry}
    approved_at = datetime.now(timezone.utc).isoformat()
    latest = {}
    history = []
    with batch.open(encoding="utf-8-sig", newline="") as handle:
        for sequence, correction in enumerate(csv.DictReader(handle), start=1):
            row = int(correction["excel_row"])
            field = correction["field"]
            item_id = f"plat-a:{row}:{field}"
            value = correction["proposed_value"]
            decision = {
                "action": "accept_proposed",
                "value": value,
                "note": f"Approved by user in chat. {correction['note']}",
                "created_utc": approved_at,
            }
            item = {
                "id": item_id, "field": field, "page": int(correction["pdf_page"]),
                "scope": {"excel_row": row, "candidate_id": correction["source_candidate_id"],
                          "sheet": sheets[row]},
                "original_value": correction["working_selected"], "proposed_value": value,
            }
            latest[item_id] = decision
            history.append(dict(decision, sequence=sequence, item_id=item_id, item=item))
    with TemporaryDirectory() as folder:
        review = Path(folder) / "decisions.json"
        write_json(review, {"provenance": provenance, "latest": latest, "history": history})
        summary = run(checkpoint, batch, review, output, batch_number=14)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
