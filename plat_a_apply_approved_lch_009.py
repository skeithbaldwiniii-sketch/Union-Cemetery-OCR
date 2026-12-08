"""Apply the four place-of-death transcriptions approved for Plat A batch 9."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from cemetery_apply_field_corrections import run
from cemetery_review_corrections import CorrectionDecisions, load_queue

APPROVED = {
    "plat-a:288:Place of Death": (24, "L.C.H. Leesburg, VA"),
    "plat-a:1720:Place of Death": (97, "L.C.H. Leesburg, VA"),
    "plat-a:3062:Place of Death": (170, "L.C.H. Leesburg, VA"),
    "plat-a:3383:Place of Death": (188, "L.C.H. Leesburg, VA"),
}
NOTE = (
    "User approved retaining the L.C.H. abbreviation printed in the Book I "
    "place-of-death entry. Location punctuation is standardized."
)


def main():
    checkpoint = Path("runs/reviewed_fields_008")
    batch = Path(__file__).with_name("Plat_A_LCH_Place_Corrections_009.csv")
    queue, provenance = load_queue(Path("data/book_i.pdf"), checkpoint, batch)
    proposed = {item["id"]: (item["page"], item["proposed_value"]) for item in queue}
    if len(queue) != len(APPROVED) or proposed != APPROVED:
        raise ValueError("The batch must contain exactly the four approved place-of-death values.")

    with TemporaryDirectory() as folder:
        decision_store = CorrectionDecisions(Path(folder), provenance)
        try:
            for item in queue:
                decision_store.save(item, "accept_proposed", item["proposed_value"], NOTE)
        finally:
            decision_store.db.close()
        summary = run(checkpoint, batch, decision_store.export_path,
                      Path("runs/reviewed_fields_009"), batch_number=9)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
