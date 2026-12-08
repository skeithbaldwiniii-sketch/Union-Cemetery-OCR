"""Resumable fresh OCR collection for Book I, Plat A (PDF pages 9-192).
Usage: python cemetery_ocr_batch.py BOOK_I.pdf NEW_OR_RESUMED_OUTPUT_DIR --tesseract PATH
Optional test interval: --start-page 54 --end-page 55
Requires pymupdf and Tesseract with English data. No workbooks, working snapshots,
links, or review decisions are read or changed. OCR completion is not validation.
"""
import argparse
import contextlib
import csv
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import fitz

BOOK_SHA256 = '3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de'
TSV_READER_VERSION = '1.1-literal-quotation-marks'


def digest(path):
    value = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(chunk)
    return value.hexdigest()


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def atomic_json(path, value):
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(value, indent=2), encoding='utf-8')
    os.replace(temporary, path)


def command(args, timeout=180):
    result = subprocess.run(args, capture_output=True, text=True, encoding='utf-8',
                            errors='replace', timeout=timeout,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        raise ValueError((result.stderr or result.stdout).strip() or 'Tesseract failed without a message.')
    return result


def find_tesseract(explicit):
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_file():
            raise ValueError('Tesseract executable not found: ' + str(path))
        return path.resolve()
    located = shutil.which('tesseract')
    if located:
        return Path(located).resolve()
    root = os.environ.get('ProgramFiles')
    if root:
        path = Path(root) / 'Tesseract-OCR' / 'tesseract.exe'
        if path.is_file():
            return path.resolve()
    raise ValueError('Supply --tesseract "C:\\Program Files\\Tesseract-OCR\\tesseract.exe".')


def environment(executable):
    version_result = command([str(executable), '--version'], 30)
    version = (version_result.stdout + '\n' + version_result.stderr).strip()
    result = command([str(executable), '--list-langs'], 30)
    languages = result.stdout + '\n' + result.stderr
    if 'eng' not in [line.strip() for line in languages.splitlines()]:
        raise ValueError('English language data (eng) is missing.')
    match = re.search(r'in "([^"]+)"', languages)
    directory = Path(match[1]) if match else executable.parent / 'tessdata'
    model = directory / 'eng.traineddata'
    if not model.is_file():
        raise ValueError('Cannot locate the English model reported by Tesseract: ' + str(model))
    return version, directory.resolve(), model.resolve()


@contextlib.contextmanager
def run_lock(path):
    """OS releases this advisory lock after an interrupted or terminated process."""
    with path.open('a+b') as stream:
        if path.stat().st_size == 0:
            stream.write(b'0')
            stream.flush()
        stream.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise ValueError('Another OCR process is using this output folder.') from error
        try:
            yield
        finally:
            if os.name == 'nt':
                import msvcrt
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def text_statistics(txt, tsv):
    text = txt.read_text(encoding='utf-8-sig')
    words = []
    with tsv.open(encoding='utf-8-sig', newline='') as stream:
        # Tesseract TSV contains literal quotation marks, not CSV-escaped fields.
        # Default CSV quoting can consume multiple token rows as one field.
        reader = csv.DictReader(stream, delimiter='\t', quoting=csv.QUOTE_NONE)
        required = {'level', 'text', 'conf', 'left', 'top', 'width', 'height'}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError('Tesseract TSV output has unexpected columns.')
        for row in reader:
            if row['level'] == '5' and row['text'].strip():
                float(row['conf'])
                for key in ['left', 'top', 'width', 'height']:
                    if int(row[key]) < 0:
                        raise ValueError('Invalid OCR word coordinates.')
                words.append(row)
    if not text.strip() or not words:
        raise ValueError('OCR returned no recognized text or words.')
    if re.sub(r'\s+', ' ', text).strip() != re.sub(r'\s+', ' ', ' '.join(w['text'] for w in words)).strip():
        raise ValueError('Text and TSV word sequences disagree.')
    return dict(word_count=len(words), words_below_60_confidence=sum(float(w['conf']) < 60 for w in words),
                site_starting_lines=sum(bool(re.match(r'^Site(?=\s|[0-9OIl!])', line, re.I)) for line in text.splitlines()))


def cached_page(output, info, number):
    if info.get('status') != 'complete':
        return False
    required = {f'page_{number:03}_tesseract.txt', f'page_{number:03}_tesseract.tsv'}
    if info.get('pdf_page') != number or set(info.get('output_sha256', {})) != required:
        raise ValueError('Completed page cache has inconsistent metadata: ' + str(number))
    missing = False
    for name, expected in info['output_sha256'].items():
        if Path(name).name != name:
            raise ValueError('Unexpected path in page cache.')
        path = output / name
        if not path.exists():
            missing = True
            continue
        if digest(path) != expected:
            raise ValueError('Completed OCR output was changed: ' + name + '. Preserve this folder and use a new output folder to regenerate it.')
    return not missing


def process_page(document, number, output, executable, tessdata):
    start = time.monotonic()
    page = document[number - 1]
    prefix = f'page_{number:03}'
    with tempfile.TemporaryDirectory(prefix='cemetery_ocr_') as temporary:
        root = Path(temporary)
        image = root / 'page.png'
        stem = root / prefix
        page.get_pixmap(dpi=300, colorspace=fitz.csRGB, alpha=False).save(image)
        args = [str(executable), str(image), str(stem), '--tessdata-dir', str(tessdata),
                '-l', 'eng', '--psm', '6', '--dpi', '300', 'txt', 'tsv']
        result = command(args)
        statistics = text_statistics(stem.with_suffix('.txt'), stem.with_suffix('.tsv'))
        # Move a validated pair into place; the page is committed only when its
        # metadata is recorded in the atomic manifest after both files exist.
        hashes = {}
        for extension in ['.txt', '.tsv']:
            destination = output / (prefix + '_tesseract' + extension)
            staged = output / (destination.name + '.tmp')
            shutil.copyfile(stem.with_suffix(extension), staged)
            os.replace(staged, destination)
            hashes[destination.name] = digest(destination)
        (output / (prefix + '_tesseract.log')).write_text(result.stderr, encoding='utf-8')
    return dict(status='complete', pdf_page=number, tsv_reader_version=TSV_READER_VERSION, pdf_size_points=[page.rect.width, page.rect.height],
                processed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                elapsed_seconds=round(time.monotonic() - start, 2), output_sha256=hashes, **statistics)


def collect(pdf, output, executable=None, start_page=9, end_page=192):
    if not 9 <= start_page <= end_page <= 192:
        raise ValueError('This Plat A collector supports PDF pages 9-192 only.')
    source_hash = digest(pdf)
    if source_hash != BOOK_SHA256:
        raise ValueError('This is not the verified Book I PDF used by the project.')
    executable = find_tesseract(executable)
    version, tessdata, model = environment(executable)
    pages = list(range(start_page, end_page + 1))
    config = dict(collector_version='1.0-resumable-plat-a', source_pdf_sha256=source_hash,
                  pdf_page_range=[start_page, end_page], render_dpi=300, language='eng',
                  page_segmentation_mode=6, tesseract_version=version.splitlines()[0],
                  tesseract_binary_sha256=digest(executable), english_model_sha256=digest(model),
                  pymupdf_version=fitz.VersionBind)
    manifest_path = output / 'run_manifest.json'
    if output.exists() and not manifest_path.exists():
        unexpected = [p for p in output.iterdir() if p.name != 'ocr_run.lock']
        if unexpected:
            raise ValueError('This folder contains other work. Choose a new OCR output folder.')
    output.mkdir(parents=True, exist_ok=True)
    reused = processed = 0
    failed = []
    with run_lock(output / 'ocr_run.lock'):
        if manifest_path.exists():
            manifest = load(manifest_path)
            if manifest['config'] != config:
                raise ValueError('Source, OCR engine/model, page interval, or settings changed. Use a new output folder.')
        else:
            manifest = dict(config=config, pages={})
        # Verify all completed outputs before starting or replacing any page.
        reusable = {number: cached_page(output, manifest['pages'].get(str(number), {}), number) for number in pages}
        # Recheck existing pairs with the corrected reader without rerunning OCR.
        # Reader validation is separate from the immutable OCR configuration,
        # so existing 1.0 jobs can safely resume with all completed files intact.
        for number in pages:
            if reusable[number]:
                prefix = f'page_{number:03}_tesseract'
                stats = text_statistics(output / (prefix + '.txt'), output / (prefix + '.tsv'))
                manifest['pages'][str(number)].update(stats, tsv_reader_version=TSV_READER_VERSION)
        (output / 'environment.txt').write_text(version + '\n\nEnglish model: ' + str(model) + '\n', encoding='utf-8')
        atomic_json(manifest_path, manifest)
        completed = []
        atomic_json(output / 'run_status.json', dict(status='running', completed_pdf_pages=completed))
        try:
            with fitz.open(pdf) as document:
                if len(document) < end_page:
                    raise ValueError('PDF page range is unavailable.')
                for index, number in enumerate(pages, 1):
                    if reusable[number]:
                        reused += 1
                        completed.append(number)
                        print(f'[{index}/{len(pages)}] PDF page {number}: cached', file=sys.stderr, flush=True)
                        continue
                    print(f'[{index}/{len(pages)}] PDF page {number}: OCR...', file=sys.stderr, flush=True)
                    manifest['pages'][str(number)] = dict(status='running', pdf_page=number)
                    atomic_json(manifest_path, manifest)
                    try:
                        info = process_page(document, number, output, executable, tessdata)
                    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                        failed.append(number)
                        info = dict(status='failed', pdf_page=number, error=str(error))
                        print(f'PDF page {number} failed: {error}', file=sys.stderr, flush=True)
                    else:
                        processed += 1
                        completed.append(number)
                    manifest['pages'][str(number)] = info
                    atomic_json(manifest_path, manifest)
                    atomic_json(output / 'run_status.json', dict(status='running', completed_pdf_pages=completed, failed_pdf_pages=failed))
            if digest(pdf) != source_hash or digest(executable) != config['tesseract_binary_sha256'] or digest(model) != config['english_model_sha256']:
                raise ValueError('Source or OCR engine/model changed during the run. Use a new output folder.')
        except BaseException as error:
            atomic_json(output / 'run_status.json', dict(status='interrupted' if isinstance(error, KeyboardInterrupt) else 'stopped',
                                                        completed_pdf_pages=completed, failed_pdf_pages=failed, error=str(error)))
            raise
        complete = len(completed) == len(pages) and not failed
        state = 'complete' if complete else 'partial'
        atomic_json(output / 'run_status.json', dict(status=state, completed_pdf_pages=completed, failed_pdf_pages=failed))
        summary = dict(experiment='fresh-ocr-plat-a-collection-1.0', **config,
                       tsv_reader_version=TSV_READER_VERSION, pdf_pages=pages, pages_requested=len(pages), pages_complete=len(completed),
                       pages_processed_this_run=processed, pages_reused_this_run=reused,
                       failed_pdf_pages=failed, collection_complete=complete,
                       records_or_links_changed=0, original_files_modified=False,
                       accuracy_measured=False, validation_complete=False,
                       manifest=str(manifest_path),
                       review_bundle=str(output / 'ocr_plat_a_review.zip') if complete else None,
                       note='Fresh OCR text and word coordinates only. Existing records and review decisions are untouched. Resume the same command after an interruption; successful page outputs are hash-checked before reuse.')
        atomic_json(output / 'summary.json', summary)
        if complete:
            bundle = output / 'ocr_plat_a_review.zip'
            staged_bundle = output / 'ocr_plat_a_review.zip.tmp'
            with zipfile.ZipFile(staged_bundle, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
                for name in ['summary.json', 'run_manifest.json', 'run_status.json', 'environment.txt']:
                    archive.write(output / name, name)
                for number in pages:
                    for extension in ['.txt', '.tsv', '.log']:
                        path = output / f'page_{number:03}_tesseract{extension}'
                        if path.exists():
                            archive.write(path, path.name)
            os.replace(staged_bundle, bundle)
        return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pdf', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--tesseract')
    parser.add_argument('--start-page', type=int, default=9)
    parser.add_argument('--end-page', type=int, default=192)
    args = parser.parse_args()
    try:
        summary = collect(args.pdf, args.output, args.tesseract, args.start_page, args.end_page)
        # Full page inventory is in the files; keep the terminal summary concise.
        print(json.dumps({k: v for k, v in summary.items() if k != 'pdf_pages'}, indent=2))
        if not summary['collection_complete']:
            parser.exit(1, 'Some pages failed. Run the same command again to retry them.\n')
    except KeyboardInterrupt:
        parser.exit(130, 'OCR interrupted. Run the same command to resume.\n')
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f'OCR collection stopped: {error}\n')


if __name__ == '__main__':
    main()
