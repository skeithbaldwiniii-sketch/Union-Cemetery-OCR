"""Apply the three burial transcriptions approved for Plat A batch 8."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from cemetery_apply_field_corrections import run
from cemetery_review_corrections import CorrectionDecisions, load_queue

APPROVED = {
    "plat-a:313:Burial": (26, "1930-10-13"),
    "plat-a:885:Burial": (54, "1906-02-13"),
    "plat-a:1019:Burial": (60, "1896-08-27"),
}
NOTE = (
    "User approved the burial date as printed in Book I. The original "
    "interment date and reason for the gap after death are unverified. "
    "Revisit if a contemporary record establishes a different date."
)


def main():
    checkpoint = Path("runs/reviewed_fields_007")
    batch = Path(__file__).with_name("Plat_A_Printed_Burial_Corrections_008.csv")
    queue, provenance = load_queue(Path("data/book_i.pdf"), checkpoint, batch)
    proposed = {item["id"]: (item["page"], item["proposed_value"]) for item in queue}
    if len(queue) != len(APPROVED) or proposed != APPROVED:
        raise ValueError("The batch must contain exactly the three approved burial dates.")

    with TemporaryDirectory() as folder:
        decision_store = CorrectionDecisions(Path(folder), provenance)
        try:
            for item in queue:
                decision_store.save(item, "accept_proposed", item["proposed_value"], NOTE)
        finally:
            decision_store.db.close()
        summary = run(checkpoint, batch, decision_store.export_path,
                      Path("runs/reviewed_fields_008"), batch_number=8)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
