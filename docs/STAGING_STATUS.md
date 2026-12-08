# Initial staging status

This is the source-only staging copy prepared from the completed file audit.

- 67 original OCR/Python source paths are preserved with their audited SHA-256 hashes.
- The earlier READMEs are retained under docs/history; the root README describes current checkpoints and limitations.
- Requirements include the observed Pillow dependency; Git policies preserve checksum-bound bytes.
- The original project, PDFs, workbook, records, run snapshots, journals and review images remain at their original location. They are not copied into this staging folder.
- Dataset paths/checksum-bound review inputs must be restored separately before replaying historical commands. Copying source code alone is not an operational migration of the complete research workspace.
- No project script was executed during copying. No commit, remote repository, push or ArcGIS action was performed.

The CSV duplicate-header cleanup and legacy nullable-Excel-row compatibility work are documented in MIGRATION_AUDIT.md. These are known limitations in this initial source import; this staging operation does not silently modify the audited implementations.

Code-license selection, GitHub repository name/visibility, and the verified companion GIS repository URL remain to be set before publication.
