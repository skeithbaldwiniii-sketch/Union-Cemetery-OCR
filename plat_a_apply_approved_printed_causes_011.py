"""Apply the eight cause-of-death transcriptions approved for Plat A batch 11."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from cemetery_apply_field_corrections import run
from cemetery_review_corrections import CorrectionDecisions, load_queue

APPROVED = {
    "plat-a:9:Cause of Death": (9, 'C. of Stomach'),
    "plat-a:332:Cause of Death": (27, 'C. Hemorrhage'),
    "plat-a:334:Cause of Death": (27, 'C. of Tonsils'),
    "plat-a:929:Cause of Death": (56, 'Cardiac Artitition'),
    "plat-a:1478:Cause of Death": (84, 'Valvelar disease of heart'),
    "plat-a:2437:Cause of Death": (136, 'Chalccystitis'),
    "plat-a:2762:Cause of Death": (153, 'Nucardititis'),
    "plat-a:3112:Cause of Death": (172, 'Co? Brain'),
}
NOTE = (
    "User approved the cause-of-death wording as printed in Book I. "
    "Abbreviations, spelling and uncertainty are preserved as source text."
)


def main():
    checkpoint = Path("runs/reviewed_fields_010")
    batch = Path(__file__).with_name("Plat_A_Printed_Cause_Corrections_011.csv")
    queue, provenance = load_queue(Path("data/book_i.pdf"), checkpoint, batch)
    proposed = {item["id"]: (item["page"], item["proposed_value"]) for item in queue}
    if len(queue) != len(APPROVED) or proposed != APPROVED:
        raise ValueError("The batch must contain exactly exactly the eight approved cause-of-death values.")

    with TemporaryDirectory() as folder:
        decision_store = CorrectionDecisions(Path(folder), provenance)
        try:
            for item in queue:
                decision_store.save(item, "accept_proposed", item["proposed_value"], NOTE)
        finally:
            decision_store.db.close()
        summary = run(checkpoint, batch, decision_store.export_path,
                      Path("runs/reviewed_fields_011"), batch_number=11)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
