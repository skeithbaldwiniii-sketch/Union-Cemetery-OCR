# Union Cemetery OCR and reconciliation

Python tooling for extracting, reviewing and reconciling the Union Cemetery books for Leesburg, Virginia, before spatial integration.

This repository is intended to hold source code and provenance metadata. Original scans, full record datasets, generated runs and review-image bundles require separate restoration from the research archive. The migration audit does not itself contain that archive.

## Current checkpoint set

| Component | Current local snapshot |
|---|---|
| Plat A working people | `runs/plat_a_appendix_001` |
| Remaining book records | `runs/remaining_working_008` |
| Remaining map crosswalk | `runs/remaining_map_crosswalk_007` |

The targeted appendix review has been integrated: 37 links to existing people and 13 additional burial entries across A/B. Plat A has 3,461 working records, including five appendix additions without source-workbook row numbers. The remaining snapshot contains 5,638 source records, including linked appendix assertions; these counts are not a unique-burial total.

All 114 approved remaining crosswalk entries are preserved. Forty earlier map exceptions and thirteen additional burial entries still need spatial review. Whole-record validation is incomplete; no overall OCR accuracy percentage is claimed.

## Setup

The audited environment used Windows Python 3.13.7, PyMuPDF 1.26.6, openpyxl 3.1.5 and Pillow 13.0.0. The requirements reproduce those observed Python package versions, rather than recommending untested upgrades.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Tkinter/Tcl/Tk support is required for desktop review tools. OCR collection also requires a separately installed Tesseract executable and language data. Their availability/version must be verified on the target machine; pip requirements alone do not install them.

## Workflow and compatibility

- OCR collectors: `cemetery_ocr_batch.py` and `cemetery_ocr_remaining.py`.
- Source parsers: `cemetery_parse_plat_a.py` and `cemetery_parse_remaining.py`.
- Candidate review: `cemetery_review_remaining_safe.py`; checkpoint-specific reviewers remain under `reviews/`.
- Historical merges and approved-correction wrappers are retained as replay/provenance tools. They are bound to particular input checkpoints, decisions and checksums.
- `cemetery_recover_plat_a_appendix.py` is the verified recovery path for the completed A/remaining appendix integration. It is not a generic migration command.

Keep the original relative script layout for the first import. Some wrappers import neighboring modules and locate approved CSVs next to themselves. Restoring only the code will not supply the historical data required to replay those commands.

Older workbook-row tools must not be used blindly on the new appendix-inclusive Plat A schema. They can assume a numeric `excel_row`, while the five new people correctly have no source-workbook row. Adapt consumers to stable record IDs and the supplemental appendix association registry before using them on the new snapshot.

The current remaining-record CSV snapshots have a duplicated `working_entry_type` header. The duplicated values match on every row in hash-verified copies. Create clean derivative exports after validating equality; do not alter immutable snapshots or their stored manifests.

## Companion GIS repository

The GIS repository owns ArcGIS project files, geometry, symbology and ArcPy-specific adapters. The OCR repository owns extraction, review, reconciliation and exchange-table preparation. Companion project: [Union Cemetery Spatial Mapping](https://github.com/skeithbaldwiniii-sketch/Union-Cemetery-Spatial-Mapping).

The existing `plat_a_create_join_table.py` ArcPy adapter is intended for the GIS side and requires updating its local path and historical row-count assumptions before reuse.

## Preservation and tests

Retain the complete working directory or a verified archive separately before creating a clean repository copy. Duplicate hashes are not deletion authorization. Preserve all reviewer decisions, approved correction inputs, scan fingerprints and immutable checkpoint paths.

The first import should preserve checksum-bound bytes. The proposed `.gitattributes` disables automatic text conversion; any later line-ending normalization requires a deliberate provenance update.

The audited project folder has saved verification reports but no discovered runnable project test suite. Before a release, add synthetic regression tests for nullable workbook rows, source/person distinction, duplicate CSV headers, half lots, retained source contradictions, and interrupted publication/recovery.

Code-license selection and publication of data/review artifacts remain explicit migration decisions. No existing project LICENSE file was found in the inventory.
