Record-boundary fix, version 3

Place both Python files beside cemetery_v2.py. No new dependencies.

Run on Windows:
.\.venv\Scripts\python.exe cemetery_v3.py data\book_i.pdf data\plat_a.xlsx runs\plat_a_003
.\.venv\Scripts\python.exe cemetery_inspect_fit.py data\book_i.pdf data\plat_a.xlsx runs\plat_a_003

The existing OCR misreads Mary's Site label as Sir followed by the euro symbol. Version 2 misses that label and joins Mary to Laura. Version 3 recognizes this specific variant as a record boundary. Laura's malformed 1932 date remains unparsed; it no longer takes Mary's 1975 burial. This fix does not claim to solve other OCR variants or complete structured extraction.

The inspector starts in fit-to-width mode. Fit width recalculates for the current pane; use it again after resizing. Zoom buttons allow larger images with horizontal scrolling. Windows visual testing remains necessary.

Keep runs/plat_a_002, review.sqlite and review_decisions.json. Version 3 inserts a newly detected record, so later candidate IDs shift. Old decisions must be reconciled using source page/record evidence and workbook row, never copied onto new candidate IDs. No decisions are applied by this update. Do not open the old reviewer against the version 3 run.

Checked here: full run 3308 candidates, 2609 provisional links, 847 unlinked workbook rows; no duplicate accepted links. Laura/Mary separation and burial isolation assertions passed. Original source files unchanged.
