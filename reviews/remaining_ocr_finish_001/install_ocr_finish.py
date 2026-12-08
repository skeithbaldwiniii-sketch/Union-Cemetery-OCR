r"""Install the scan-checked OCR snapshot into new directories only.

Run from the cemetery project root:
    .\.venv\Scripts\python.exe .\reviews\remaining_ocr_finish_001\install_ocr_finish.py
Only the Python standard library is required. Existing snapshots and GIS are not edited.
"""
import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_hashes(root, expected):
    for relative, wanted in expected.items():
        path = root / relative
        if not path.is_file() or digest(path) != wanted:
            raise ValueError('File differs or is missing: ' + relative)


def run(project, package):
    manifest = json.loads((package / 'install_manifest.json').read_text(encoding='utf-8'))
    project = project.resolve()
    verify_hashes(project, manifest['input_files'])
    verify_hashes(package, manifest['package_files'])
    targets = [project / item['destination'] for item in manifest['install_items']]
    if any(path.exists() for path in targets):
        raise ValueError('New output already exists; nothing installed. Preserve it and do not overwrite: '
                         + ', '.join(str(path) for path in targets if path.exists()))
    (project / 'runs').mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='ocr_finish_stage_', dir=project / 'runs'))
    installed = []
    try:
        for index, item in enumerate(manifest['install_items']):
            source = package / item['source']
            staged = stage / str(index)
            if source.is_dir():
                shutil.copytree(source, staged)
            else:
                shutil.copyfile(source, staged)
        verify_hashes(project, manifest['input_files'])
        # Recheck all destinations before exposing any staged results.
        if any(path.exists() for path in targets):
            raise ValueError('An output appeared during staging; nothing installed.')
        for index, target in enumerate(targets):
            target.parent.mkdir(parents=True, exist_ok=True)
            (stage / str(index)).rename(target)
            installed.append(str(target.relative_to(project)))
        verify_hashes(project, manifest['installed_files'])
        verify_hashes(project, manifest['input_files'])
    except Exception as exc:
        if installed:
            raise RuntimeError('Installation stopped after creating: ' + ', '.join(installed)
                               + '. Existing inputs were not intentionally modified. Do not rerun blindly. '
                               + str(exc)) from exc
        raise
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return dict(working_snapshot='runs/remaining_working_005',
                map_crosswalk_snapshot='runs/remaining_map_crosswalk_004',
                visual_validation_list='need_validation/Cemetery_Visual_Lot_Validation_002.md',
                recovered_entries=4,field_value_changes=manifest['summary']['field_values_changed'],
                approved_crosswalk_entries_preserved=114,pending_map_entries=40,
                pending_lot_cases=10,original_files_modified=False,
                gis_joins_changed=0,validation_complete=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-root', type=Path, default=Path.cwd())
    args = parser.parse_args()
    try:
        result = run(args.project_root, Path(__file__).resolve().parent)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        parser.exit(1, 'Installation stopped: ' + str(exc) + '\n')


if __name__ == '__main__':
    main()
