"""Export Plat A records and feature counts using the reviewed lot crosswalk."""

import argparse
from collections import Counter, defaultdict
import csv
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

CROSSWALK_SHA256 = "9722a828c6dea8f8769e1b0f5f591b43fc5083b26fbdc4649ef6c056a07a280a"
MAP_EXPORT_SHA256 = "0966f282376b144b7ec2e6da64ee6a9650e543a630fbdd8993a7b16872173118"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def key(plat, lot):
    return f"{plat}-" + format(Decimal(str(lot)).normalize(), "f")


def write_csv(path, columns, records):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for record in records:
            writer.writerow({
                column: "'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")) else value
                for column, value in record.items()
            })


def run(checkpoint, output):
    crosswalk = Path(__file__).with_name("Plat_A_Lot_Crosswalk_001.csv")
    if digest(crosswalk) != CROSSWALK_SHA256:
        raise ValueError("Use the reviewed crosswalk CSV supplied with this script.")
    if output.exists():
        raise ValueError("Choose a new output directory. Existing exports are preserved.")
    if output.resolve().is_relative_to(checkpoint.resolve()):
        raise ValueError("Choose an output directory outside the working checkpoint.")

    working_path = checkpoint / "working/working_data.json"
    registry_path = checkpoint / "working/association_registry.json"
    fingerprints = {str(path): digest(path) for path in (working_path, registry_path)}
    working = json.loads(working_path.read_text(encoding="utf-8-sig"))
    registry = json.loads(registry_path.read_text(encoding="utf-8-sig"))
    links = {int(link["excel_row"]): link for link in registry}
    if len(links) != len(registry):
        raise ValueError("Duplicate workbook row IDs in the source registry.")

    with crosswalk.open(encoding="utf-8-sig", newline="") as handle:
        locations = list(csv.DictReader(handle))
    by_lot = {row["book_lot_key"]: row for row in locations}
    if len(by_lot) != len(locations):
        raise ValueError("Duplicate book lots in the crosswalk.")

    people = working["people"]
    if len({person["record_id"] for person in people}) != len(people):
        raise ValueError("Duplicate workbook record IDs.")
    if {key(p["selected"]["Plat"], p["selected"]["Lot"]) for p in people} != set(by_lot):
        raise ValueError("Checkpoint lots differ from this reviewed crosswalk.")
    records = []
    counts = defaultdict(list)
    for person in people:
        selected = person["selected"]
        location = by_lot[key(selected["Plat"], selected["Lot"])]
        source = links.get(int(person["excel_row"]), {})
        record = dict(selected)
        record.update(
            record_id=person["record_id"], excel_row=person["excel_row"],
            book_lot_key=location["book_lot_key"], map_objectid=int(location["map_objectid"]),
            owner_plat=location["owner_plat"], owner_lot=location["owner_lot"],
            project_plat=location["project_plat"], project_lot=location["project_lot"],
            location_id=location["location_id"], location_precision="lot",
            map_association_status=location["association_status"],
            map_association_note=location["note"],
            source_candidate_id=source.get("source_candidate_id", ""),
            pdf_page=source.get("pdf_page", ""),
            source_lot_division=source.get("lot_division", ""),
            whole_record_validated=False,
        )
        records.append(record)
        counts[record["map_objectid"]].append(record)

    features = []
    for objectid, entries in sorted(counts.items()):
        first = entries[0]
        features.append(dict(
            map_objectid=objectid, owner_plat=first["owner_plat"], owner_lot=first["owner_lot"],
            project_plat=first["project_plat"], project_lot=first["project_lot"],
            location_id=first["location_id"], workbook_record_count=len(entries),
            book_lot_keys=" | ".join(sorted({r["book_lot_key"] for r in entries})),
            provisional_record_count=sum(r["map_association_status"] == "user_provisional_half_lot" for r in entries),
        ))
    summary = dict(
        workbook_records=len(records), book_lots=len(locations), mapped_features=len(features),
        records_with_map_association=len(records),
        association_status_counts=dict(Counter(r["map_association_status"] for r in records)),
        source_linked_records=sum(bool(r["source_candidate_id"]) for r in records),
        whole_records_validated=0,
        map_reference_filename="grave_plots_TableToExcel_1.xlsx",
        map_reference_sha256=MAP_EXPORT_SHA256,
        crosswalk_sha256=CROSSWALK_SHA256,
        input_sha256=fingerprints,
        note="Lot associations use the supplied map export OBJECTIDs. Geometry and exact grave positions were not evaluated. Record counts include grouped and memorial entries.",
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="plat-a-gis-", dir=output.parent) as temp:
        stage = Path(temp) / "result"
        stage.mkdir()
        write_csv(stage / "plat_a_records_for_gis.csv", list(records[0]), records)
        write_csv(stage / "plat_a_feature_counts.csv", list(features[0]), features)
        shutil.copyfile(crosswalk, stage / crosswalk.name)
        (stage / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        if any(digest(Path(path)) != fingerprint for path, fingerprint in fingerprints.items()):
            raise ValueError("The working checkpoint changed during export.")
        if output.exists():
            raise ValueError("The output directory appeared during export.")
        stage.rename(output)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, default=Path("runs/reviewed_fields_014"))
    parser.add_argument("--output", type=Path, default=Path("runs/plat_a_gis_links_001"))
    args = parser.parse_args()
    print(json.dumps(run(args.checkpoint, args.output), indent=2))


if __name__ == "__main__":
    main()
