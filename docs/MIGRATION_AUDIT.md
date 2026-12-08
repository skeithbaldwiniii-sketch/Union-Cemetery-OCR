# Union Cemetery — pre-migration file audit

Audit snapshot: 2026-12-08T01:19:11.055764+00:00 (UTC). Source: the read-only audit ZIP supplied from the Windows project root.

**Decision:** proceed with a separate, allowlisted source-code repository. Preserve the current research workspace as the restoration/archive source. An unchanged upload of the entire folder would mix installed dependencies, historical runs, transport archives and current data with the actual software.

No project files were moved, edited or deleted. No repository was created and nothing was published. The files under `proposed_repository/` are reviewable drafts, not changes applied to the project.

## Coverage and observed state

| Measure | Verified result |
|---|---:|
| Regular files inventoried and hashed | 6,796 |
| Directories | 582 |
| Total logical file bytes | 2,013,424,729 (2.01 GB / 1.88 GiB) |
| Read/stat errors / changing files / skipped links | 0 / 0 / 0 |
| Python paths / distinct Python contents | 68 / 65 |
| Bundled source/document paths / unique payloads | 243 / 223 |
| Source payload omitted by collector | 0 |
| Exact duplicate-content groups | 449 |
| Repeated logical bytes beyond one copy per group | 903,884,291 (44.9% of file bytes) |
| Potential credential-pattern flags in project-owned files | 0 |
| Flags in installed `.venv` files | 20 |
| CSV files with duplicate column headers | 10, including both current remaining CSVs |
| Current Git repository at this folder | None |

The full inventory is covered at metadata/hash level. Source-level review used the 68 Python files plus selected documentation/manifests. All 68 parsed in the user's Python environment. This is not a full code-correctness certification, fresh-install test or exhaustive proofread of every record/scan. No complete project/data backup was included in the small audit ZIP.

The 20 credential-pattern findings are confined to installed third-party code/certificate files. Their matches were not included as values; the dependencies themselves were not bundled. These are triage flags, not established leaked credentials. There is no basis here to claim a secret leak or a guarantee that a pattern scan detects every possible credential.

## Current state to protect

| Snapshot | Current result | Files / logical bytes |
|---|---|---:|
| `runs/plat_a_appendix_001` | 3,461 unique working record IDs; 20 appendix associations; five people without workbook rows | 122 / 38,738,251 |
| `runs/remaining_working_008` | 5,638 unique source IDs; 50 appendix sources; all 20 A integration receipts present | 57 / 73,528,252 |
| `runs/remaining_map_crosswalk_007` | 114 approved remaining crosswalk entries | 7 / 1,412,619 |

`current_checkpoint_manifest.json` records every file in those three snapshots, 186 files in total. Keep this checksum catalog with a full restoration archive. It is not a substitute for the actual files. The original source inputs under `data/` are the Book I PDF, Book II PDF and Plat A workbook.

The 40 existing external map exceptions, eight new B burial entries and five new A entries remain unresolved spatial work. No new GIS join is implied by migration.

## Findings and actions

### A01 — Replace outdated entrypoint documentation before first commit

`README.md` still introduces the original 3,307-candidate / 2,148-link Plat A baseline and says the structured-field work remains unimplemented. `README.txt` describes the v3 boundary patch. They are valuable history but misleading as current setup/status instructions. The proposed current README distinguishes the present snapshots, historical replay scripts, external data restoration and unfinished validation. Preserve the old documents as history; do not represent their baseline metrics as current.

### A02 — Add ignore rules and preserve checksum-bound bytes before first commit

There is no project-level `.gitignore` or `.gitattributes`; only the virtual environment has an internal ignore file. The new repository should begin with the supplied drafts and an explicit source-copy allowlist. Do not blanket-ignore `reviews/`: it contains Python tools that need to be retained.

JSON/CSV/TSV/OCR text and some manifests are SHA-256-bound to review decisions and scripts. Automatic line-ending conversion can invalidate those bindings without changing apparent table values. The initial `.gitattributes` draft preserves all bytes. Later normalization is a separate, reviewed change. This matters especially across Windows and Linux.

### A03 — Separate code history from data/archive duplication

`.venv` and caches account for 1,622 files / 81,117,291 bytes. Historical run folders account for 4,022 files / 1,512,618,321 bytes. They should not enter the first source-code import.

Most repeated bytes are legitimate provenance copies. For example, the same 17,485,000-byte fresh source-entry JSON occurs 22 times; a 14,423,403-byte field-review journal occurs 10 times; a 5,767,773-byte working OCR file occurs 22 times. Those aliases can be represented in a future content-addressed archive with exact path restoration, but removing them from the current workspace now would break historical checksums and replay inputs.

The 449 duplicate groups do not authorize deletion. All archive/checkpoint labels in the CSV mean preserve the data separately, not discard it.

### A04 — Fix a real CSV schema defect in new derivatives

Both current remaining-record CSVs repeat `working_entry_type` at column positions 25 and 30 (one-based). Ten total copies across current, historical and installer-payload locations have that header issue.

Using local copies whose complete SHA-256 hashes match your inventoried current files, I checked all 5,638 rows in `working_records.csv` and all 5,595 rows in `burial_related_working_records.csv`. The repeated columns agree on every row. A clean derivative can remove the redundant column without losing values. The repair plan records original and expected derivative hashes. Leave the original snapshots and recovery manifests unchanged.

### A05 — Gate legacy workbook-row consumers before using current Plat A data

The new five A records deliberately have `excel_row = null`. Several older tools convert every person's `excel_row` to `int`. Concrete examples are `cemetery_apply_field_corrections.py:70`, `cemetery_review_corrections.py:62`, `cemetery_audit_registry.py:26`, and `plat_a_build_gis_links.py:70`. These programs are valid historical/replay assets; they are not automatically compatible with the appendix-inclusive schema.

Use stable `record_id` as the primary key and treat workbook row as optional provenance when adapting them. Keep the 3,325 main-book associations separate from the 20 supplemental appendix associations; the original one-source-per-workbook-row assumptions must not be silently stretched. The static workbook-row reference CSV records the inspected call sites. Not every listed `int(excel_row)` is a bug; conversions of known existing association rows are legitimate.

The older GIS helpers still default to `reviewed_fields_014`. `plat_a_create_join_table.py` additionally has an absolute personal project path, a historical 3,456-record assertion and an ArcPy dependency. Put that adapter on the companion GIS side, update it before reuse, and keep the ordinary OCR environment independent of ArcPy.

### A06 — Declare the full observed reviewer environment

The original requirements list only PyMuPDF 1.26.6 and openpyxl 3.1.5. The remaining-record reviewer imports Pillow at module level. Pillow 13.0.0 is installed in the audited Windows Python 3.13.7 environment and is included in the proposed requirements. Six source paths reference `PIL`; one source path references `arcpy`. Tkinter is a Python/Tcl/Tk installation capability, while Tesseract and its English model are external OCR prerequisites, not packages supplied by this requirements file.

The draft pins reproduce the observed Python packages. A clean-environment installation and Windows GUI/OCR smoke test are still needed before claiming a reproducible release. No dependency upgrade is proposed by this audit.

### A07 — Preserve distinct versions and local imports

There are 68 Python paths with 65 unique byte contents. Three repeated Python payloads are exact path copies. The differently named v2/v3/v4 and review variants are not interchangeable, and the root versus nested approved-correction merger copies differ. Keep all non-ArcPy Python paths at their existing relative locations for the initial source import, with legacy labels.

The local dependency index shows the correction wrappers importing neighboring modules such as `cemetery_review_new`, `cemetery_apply_field_corrections`, and the `_012`/`_014` source-correction mergers. Moving everything into `src/` tonight without adapting imports and adjacent CSV lookups would break them. Path cleanup should follow a test-backed import, rather than be combined with archival cleanup.

The nonresumable appendix integration installer and the verified recovery script are distinct historical artifacts. The original installer can partially publish and remove its staging files after a Windows rename failure. The recovery implementation preserves matching outputs and copies verified files individually. Mark that difference in the workflow catalog; do not delete the earlier script as if it never existed.

### A08 — Keep review evidence and validation notes

Preserve root review JSON/approved CSVs, `reviews/` journals/queues/manifests, source observations, and the three `need_validation/` Markdown files. Several duplicates are byte-identical, but hashes and paths bind them to specific runs. Root `link_review_decisions_batch_014.json` and `_016.json` are absent; the numbered batch files do exist under `reviews/new_links_381/` and the preserved checkpoint evidence. This is a placement difference, not evidence that those reviews were lost.

Full scans, record tables, review images and journals are publication-scope decisions. The proposed first import covers code and metadata; external restoration must remain documented so the source repository does not falsely claim to run the entire approved history from code alone.

### A09 — Test suite and release policy remain to be established

The project folder contains `test_results.txt` and `verification.txt`, but no discovered runnable project test suite. Past verification work was performed separately; those reports are not an executable regression suite in this folder. Meaningful first tests should cover nullable workbook rows, source-versus-person identity, equal duplicate CSV columns, half-lot identity, preserved source disagreements, and interrupted publication/recovery.

No project LICENSE, package metadata or project-wide CI configuration was found. Decide the code license and public/private/data scope explicitly before publishing; this report does not assign a license or claim rights to distribute the scanned books.

### A10 — Empty transport ZIP

`Plat_A_Apply_Approved_Corrections_002.zip` has 22 bytes and its SHA-256 matches a standard empty ZIP exactly. It contains no payload. The extracted folder contains an actual approved-correction script, and its bytes differ from the later root merger. Exclude the empty transport ZIP from the new repository, while retaining its inventory entry and the actual source/evidence files.

## Proposed migration split

| Material | Initial source repository | Research archive/local workspace |
|---|---|---|
| Non-ArcPy Python code | Preserve 67 paths, including distinct historical tools | Preserve originals |
| Current README, observed requirements, ignore and byte-preservation policy | Use proposed drafts after review | Keep prior documentation |
| Current-checkpoint checksum catalog | Include metadata-only catalog | Keep all 186 actual current files |
| Original PDFs/workbook and full record tables | Hold pending data-sharing decision | Preserve exact bytes |
| Review decisions, approved correction inputs, queues and image evidence | Curate deliberately; do not lose their restoration paths | Preserve all originals |
| Historical runs and transport ZIPs | Exclude from first code import | Preserve for replay/restore |
| `.venv` and caches | Ignore/recreate | Existing workspace may retain them |
| ArcPy join adapter | Companion GIS repository after compatibility update | Preserve original code |

The file-by-file CSV/JSON assigns an action to every one of the 6,796 inventoried files. The source copy allowlist has exact original paths and hashes; it is not an executed copy/commit plan. Proposed ignore rules intentionally omit some private/research inputs required for historical commands. That is acceptable only with an honest restoration/archive contract in the README.

## Hosting facts checked

No inventoried file exceeds 50 MiB or 100 MiB; the largest is 41,910,554 bytes. The reason to keep the 2.01 GB working folder out of the initial import is duplicated/generated research state and separation of responsibilities, not an assertion that an individual file already violates GitHub's 100 MiB limit.

GitHub documents warnings above 50 MiB, blocking above 100 MiB for ordinary Git files, and recommends keeping repositories small. GitHub also documents committing a project ignore file before adding unwanted files; ignores do not remove already tracked content. Primary references:

- [GitHub: about large files](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github)
- [GitHub: ignoring files](https://docs.github.com/en/get-started/git-basics/ignoring-files)

## What can proceed tonight

Create a separate staging copy from the allowlist and proposed documentation, keeping the original workspace intact. Verify copied hashes and inspect the resulting diff before creating/pushing the new repository. Choose its name/visibility and provide the verified companion GIS repository URL for reciprocal links. Do not combine migration with unreviewed deletion or a mass source-code relocation.

The CSV schema and legacy consumer issues can be recorded explicitly in the first import; they must be resolved before presenting the latest datasets as drop-in inputs to those old tools. This audit does not claim that GitHub migration completes whole-record or spatial validation.
