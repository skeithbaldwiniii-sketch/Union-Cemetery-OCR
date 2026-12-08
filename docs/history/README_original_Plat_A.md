# Union Cemetery: Plat A Python project

This project extracts candidate records from the existing PDF text layer and compares three date fields against the manual workbook. It does not modify the PDF or workbook. Plat A is not yet fully validated. Source PDF pages 9-192 cover printed Plat A pages 1-184; Plat B starts on PDF page 193.

## Windows setup

Extract this folder to a convenient project location, then open the folder in your editor. Use a PowerShell terminal. These commands use the virtual-environment interpreter directly, so activation and PowerShell execution-policy changes are unnecessary.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
New-Item -ItemType Directory -Force data
```

Copy the original Book I PDF into `data` and name the copy `book_i.pdf`. Copy the unchanged Plat A workbook into `data` and name the copy `plat_a.xlsx`.

```powershell
.\.venv\Scripts\python.exe cemetery.py data\book_i.pdf data\plat_a.xlsx runs\plat_a_001
```

For later runs change the output name to `plat_a_002`, etc. Nonempty output directories are refused. This preserves earlier runs. Results shipped in `results` were produced here, not on your Windows computer. Windows installation has not been tested. Python 3.11 or newer is recommended. No Tesseract installation is needed for this baseline because it reads the existing OCR layer.

If `py` is unavailable, install Python with its Windows launcher, reopen the terminal, then retry. Select `.venv\Scripts\python.exe` as the editor's interpreter.

## Latest full baseline

- 184 PDF pages processed.
- 3,307 detected candidate entries.
- 2,148 provisional workbook links.
- 1,159 candidates without accepted links.
- 1,308 workbook rows without accepted links.
- No workbook row accepted twice.
- 47 differing date comparisons; these are review candidates, not 47 confirmed errors.

Do not subtract 3,307 from 3,456 and label the difference missing graves: detections can be missed, split or misassigned, and workbook rows can differ from source entries. We do not yet have an independently counted reference set.

## What to open first

1. `results/page_coverage.csv`: page-by-page detections and links. All pages remain unreviewed.
2. `results/date_review_queue.csv`: conflicting, missing/unparsed, invalid, or workbook-blank date comparisons.
3. `results/location_review_queue.csv`: similar names/sites whose printed lot has a directional suffix absent from the numeric workbook lot. These are suggestions only; they are not accepted links.
4. `results/unlinked_workbook_rows.csv`: every original row without an accepted link. These are not presumed absent from the book.
5. `confirmed_decisions.json`: the two corrections explicitly confirmed by you, stored separately and not applied to the workbook.

Other outputs preserve provisional links, extracted raw text and word-region boxes, detected lot headings, source checksums and result totals. Source page numbers are PDF positions (one-based), not printed book labels. Bounding boxes use PDF points with a top-left origin and approximate detection regions, not guaranteed exact record crops.

## Code approach

`cemetery.py` detects left-margin lot/site anchors from word coordinates, uses Owner labels as additional lot-heading evidence, groups text within candidate record regions, and parses strict date labels. It scans pages before matching anything to Excel. Matching requires the same literal lot/site and sufficient name similarity. Numeric OCR substitutions are permitted only for identifiers and retained in raw source text. Half-lots and direction suffixes remain distinct. A workbook row cannot receive two accepted links; a later duplicate becomes a review item. A provisional link is not a reviewer decision.

## Limitations and next implementation

The original PDF OCR has substantial recognition errors. Lot recognition, names and damaged date labels still require work. Missing parsed values are not evidence that the scan lacks a value. Page-top continuations and multiline inscriptions need separate handling. Current comparisons cover birth, death and burial dates only. The 15-column workbook format remains the target; name splitting, causes/places, ages, notes and review-flag integration are not complete. No independent accuracy or recall metric is claimed.

The next code change should improve layout/OCR on a manually enumerated development sample and preserve a separate set of unseen evaluation pages. We should then compare the remaining fields, inspect conflicts against page images, and spot-check agreements. After every workbook row is accounted for and remaining uncertainties explicitly recorded, Plat A can become the baseline for Plat B. Do not collapse E/W/N/S lots or half-lots to increase link counts.

## Confirmed corrections

Row 628: Dr. Edgar L. Smith, death 1874-01-20 (workbook 1871-07-11), PDF page 41.

Row 1761: Helen Carruthers Barrett, burial 1981-10-03 (workbook 1975-10-03), PDF page 99.

These decisions match the printed book, not independently checked historical records. They are bound to the source workbook checksum recorded in `confirmed_decisions.json`. No automated correction command is provided yet.
