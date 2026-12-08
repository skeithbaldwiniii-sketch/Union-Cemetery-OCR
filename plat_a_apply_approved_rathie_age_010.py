"""Apply the age transcription approved for Plat A batch 10."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from cemetery_apply_field_corrections import run
from cemetery_review_corrections import CorrectionDecisions, load_queue

APPROVED = {"plat-a:696:# Age": (44, "41")}
NOTE = (
    "User approved 41 years as printed in the age field in Book I. "
    "The printed birth date (1871-06-27) and death date (1916-03-08) "
    "imply 44 completed years. The historical age remains unverified."
)


def main():
    checkpoint = Path("runs/reviewed_fields_009")
    batch = Path(__file__).with_name("Plat_A_Rathie_Age_Correction_010.csv")
    queue, provenance = load_queue(Path("data/book_i.pdf"), checkpoint, batch)
    proposed = {item["id"]: (item["page"], item["proposed_value"]) for item in queue}
    if len(queue) != len(APPROVED) or proposed != APPROVED:
        raise ValueError("The batch must contain exactly the approved age for Joseph L. Rathie.")

    with TemporaryDirectory() as folder:
        decision_store = CorrectionDecisions(Path(folder), provenance)
        try:
            for item in queue:
                decision_store.save(item, "accept_proposed", item["proposed_value"], NOTE)
        finally:
            decision_store.db.close()
        summary = run(checkpoint, batch, decision_store.export_path,
                      Path("runs/reviewed_fields_010"), batch_number=10)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
