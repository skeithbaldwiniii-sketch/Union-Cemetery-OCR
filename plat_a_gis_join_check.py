"""Export Plat A lot join keys and optionally compare a Plat A map inventory."""

import argparse
from collections import Counter
import csv
from decimal import Decimal
import json
from pathlib import Path
import re


def lot_key(value):
    label = str(value).strip()
    half = re.fullmatch(r"([0-9]+)\s+1\s*/\s*2", label)
    if half:
        label = half[1] + ".5"
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", label):
        return None
    number = Decimal(label)
    if number <= 0 or number % 1 not in (0, Decimal(".5")):
        return None
    return "A-" + format(number.normalize(), "f")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_table(path, fields, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(fields)
        writer.writerows(rows)


def read_map(path, column):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if column not in (reader.fieldnames or ()):
            raise ValueError(f"Map lot column {column!r} is missing.")
        values = [lot_key(row[column]) for row in reader]
    return Counter(value for value in values if value), values.count(None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, default=Path("runs/reviewed_fields_014"))
    parser.add_argument("--output", type=Path, default=Path("runs/plat_a_gis_join_014"))
    parser.add_argument("--map-csv", type=Path, help="Attribute CSV for Plat A polygons only")
    parser.add_argument("--map-lot-column", default="Lot")
    args = parser.parse_args()

    working = args.checkpoint / "working"
    people = read_json(working / "working_data.json")["people"]
    links = read_json(working / "association_registry.json")
    by_row = {link["excel_row"]: link for link in links}
    if len(by_row) != len(links) or len({p["record_id"] for p in people}) != len(people):
        raise ValueError("Duplicate source association rows or workbook record IDs.")

    lot_counts = Counter()
    site_counts = Counter()
    records = []
    for person in people:
        selected = person["selected"]
        key = lot_key(selected["Lot"])
        if selected["Plat"] != "A" or not key or key != person["gis_lot_key"]:
            raise ValueError(f"Invalid Plat A lot key at Excel row {person['excel_row']}.")
        link = by_row.get(person["excel_row"])
        lot_counts[key] += 1
        if selected["Site"] is not None:
            site_counts[key, selected["Site"]] += 1
        records.append((person["record_id"], person["excel_row"], "A", selected["Lot"], key,
                        selected["Site"], link["lot_division"] if link else "",
                        link["source_candidate_id"] if link else "",
                        link["pdf_page"] if link else "", link["site"] if link else ""))

    summary = {
        "workbook_records": len(records), "unique_workbook_lots": len(lot_counts),
        "half_lot_keys": sum(key.endswith(".5") for key in lot_counts),
        "records_on_half_lots": sum(n for key, n in lot_counts.items() if key.endswith(".5")),
        "source_linked_records": sum(bool(row[7]) for row in records),
        "blank_workbook_sites": sum(row[5] is None for row in records),
        "repeated_lot_site_keys": sum(n > 1 for n in site_counts.values()),
        "records_on_repeated_lot_site_keys": sum(n for n in site_counts.values() if n > 1),
        "workbook_source_site_differences": sum(bool(row[7]) and
            ("" if row[5] is None else str(row[5])) != str(row[9] or "") for row in records),
        "map_checked": args.map_csv is not None,
    }

    map_counts = None
    if args.map_csv is not None:
        map_counts, invalid = read_map(args.map_csv, args.map_lot_column)
        summary.update(
            map_rows_with_invalid_or_blank_lot=invalid,
            workbook_lots_missing_from_map=len(lot_counts.keys() - map_counts.keys()),
            map_lots_without_workbook_records=len(map_counts.keys() - lot_counts.keys()),
            repeated_map_lot_keys=sum(n > 1 for n in map_counts.values()),
            workbook_records_with_one_map_row=sum(n for key, n in lot_counts.items() if map_counts[key] == 1),
        )

    args.output.mkdir(parents=True, exist_ok=False)
    write_table(args.output / "plat_a_lot_keys.csv",
                ("record_id", "excel_row", "plat", "workbook_lot", "gis_lot_key", "workbook_site",
                 "source_lot_division", "source_candidate_id", "pdf_page", "source_site"),
                records)
    if map_counts is not None:
        keys = sorted(lot_counts.keys() | map_counts.keys(), key=lambda key: Decimal(key[2:]))
        write_table(args.output / "plat_a_map_comparison.csv",
                    ("gis_lot_key", "workbook_records", "map_rows"),
                    ((key, lot_counts[key], map_counts[key]) for key in keys))
    summary_text = json.dumps(summary, indent=2)
    (args.output / "summary.json").write_text(summary_text + "\n", encoding="utf-8")
    print(summary_text)


if __name__ == "__main__":
    main()
