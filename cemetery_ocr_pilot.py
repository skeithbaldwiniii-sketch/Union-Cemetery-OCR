"""Compare existing PDF OCR with fresh Tesseract OCR on three difficult pages.

Usage: python cemetery_ocr_pilot.py BOOK_I.pdf V4_RUN NEW_OUTPUT_DIR
Optional: --tesseract PATH --pages 54 106 150 --dpi 300
Requires pymupdf and an installed Tesseract executable with English data.
This experiment reads sources and writes only a new report directory. It never
updates records, links, workbooks, working snapshots, or review decisions.
"""
import argparse
import csv
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import fitz


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def find_tesseract(explicit=None):
    if explicit:
        executable = Path(explicit).expanduser()
        if not executable.is_file():
            raise ValueError('Tesseract executable does not exist: ' + str(executable))
        return str(executable.resolve())
    located = shutil.which('tesseract')
    if located:
        return located
    for variable in ['ProgramFiles', 'LOCALAPPDATA']:
        root = os.environ.get(variable)
        if root:
            executable = Path(root) / 'Tesseract-OCR' / 'tesseract.exe'
            if executable.is_file():
                return str(executable)
    raise ValueError('Tesseract was not found. Supply --tesseract "C:\\Program Files\\Tesseract-OCR\\tesseract.exe".')


def run_command(command, timeout=180):
    result = subprocess.run(command, capture_output=True, text=True,
                            encoding='utf-8', errors='replace', timeout=timeout,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        raise ValueError('Tesseract failed: ' + (result.stderr or result.stdout).strip())
    return result


def physical_lines(words):
    """Use the same physical-line grouping as v4, not PDF text block order."""
    groups = []
    for word in sorted(words, key=lambda w: w[3]):
        if not groups or abs(word[3] - groups[-1][0]) > 3.4:
            groups.append([word[3], [word]])
        else:
            groups[-1][1].append(word)
    return '\n'.join(' '.join(word[4] for word in sorted(group[1], key=lambda w: w[0]))
                     for group in groups)


def read_tsv(path, dpi):
    words = []
    with path.open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream, delimiter='\t'):
            if row['level'] != '5' or not row['text'].strip():
                continue
            left, top, width, height = [int(row[key]) for key in ['left', 'top', 'width', 'height']]
            words.append(dict(text=row['text'], confidence=float(row['conf']),
                              pixel_bbox=[left, top, left + width, top + height],
                              pdf_bbox=[round(value * 72 / dpi, 3) for value in
                                        [left, top, left + width, top + height]],
                              block=int(row['block_num']), paragraph=int(row['par_num']),
                              line=int(row['line_num']), word=int(row['word_num'])))
    return words


def write_report(output, pages, summary):
    sections = []
    for page in pages:
        prefix = f"page_{page['pdf_page']:03}"
        existing = (output / (prefix + '_existing_layout.txt')).read_text(encoding='utf-8')
        fresh = (output / (prefix + '_tesseract.txt')).read_text(encoding='utf-8')
        sections.append(f'''<section id="page-{page['pdf_page']}">
<h2>PDF page {page['pdf_page']}</h2>
<p>Compare headings, names, site numbers, and dates with the scan. Both OCR versions can be wrong.</p>
<div class="comparison">
<article><h3>Source scan</h3><div class="pane image"><a href="{prefix}.png" target="_blank"><img src="{prefix}.png" alt="Scan of PDF page {page['pdf_page']}"></a></div><p>Click the image to open it at full size.</p></article>
<article><h3>Existing OCR</h3><div class="pane"><pre>{html.escape(existing)}</pre></div><p>Words grouped into physical lines using the v4 rule.</p></article>
<article><h3>Fresh Tesseract OCR</h3><div class="pane"><pre>{html.escape(fresh)}</pre></div><p><a href="{prefix}_tesseract.tsv">Word coordinates and confidence</a> · <a href="{prefix}_tokens.json">Tokens in PDF coordinates</a></p></article>
</div><details><summary>Processing details</summary><pre>{html.escape(json.dumps(page, indent=2))}</pre></details>
</section>''')
    navigation = ' '.join(f'<a href="#page-{p["pdf_page"]}">PDF {p["pdf_page"]}</a>' for p in pages)
    document = '''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Union Cemetery — OCR comparison</title><style>
*{box-sizing:border-box}body{margin:0;background:#f4f5f7;color:#17202a;font:16px/1.5 system-ui,sans-serif}
header{padding:24px 28px;background:#163c35;color:white}header p{max-width:950px}
nav{position:sticky;top:0;background:#fff;border-bottom:1px solid #ccc;padding:12px 28px;z-index:1}
nav a{display:inline-block;margin-right:24px;color:#184b43}main{padding:0 24px 30px}
section{padding-top:20px;scroll-margin-top:60px}h2{margin-bottom:4px}h3{font-size:17px;margin:0;padding:12px 14px;background:#e8eeeb}
.comparison{display:grid;grid-template-columns:1fr 1fr 1fr;gap:16px}article{min-width:0;background:#fff;border:1px solid #cbd3ce;border-radius:6px;overflow:hidden}
.pane{height:72vh;min-height:360px;overflow:auto;padding:14px;resize:vertical}.image{padding:0}.image img{display:block;width:100%;height:auto}
pre{font:14px/1.65 ui-monospace,Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere;margin:0}
article p{padding:0 14px;font-size:13px}details{margin:12px 0 24px}details pre{background:#fff;padding:16px}
.notice{padding:14px 18px;background:#fff5d7;border-left:4px solid #a97710;margin:20px 0}
@media(max-width:1050px){.comparison{grid-template-columns:1fr}.pane{height:65vh}main{padding:0 12px 24px}}
</style></head><body><header><h1>Union Cemetery — OCR comparison</h1>
<p>Read-only source experiment. Existing records, matches, and saved review decisions are unchanged.</p>
<p>300 DPI rendering does not add detail that was absent from the original scan.</p></header>
<nav>NAVIGATION</nav><main><div class="notice">These pages were chosen because they had many unresolved matches. This is a diagnostic experiment, not an unbiased accuracy evaluation. Confidence scores are OCR diagnostics, not correctness probabilities.</div>
SECTIONS<details><summary>Full run summary</summary><pre>SUMMARY</pre></details>
</main></body></html>'''
    document = document.replace('300 DPI', str(summary['render_dpi']) + ' DPI')
    document = document.replace('NAVIGATION', navigation).replace('SECTIONS', '\n'.join(sections))
    document = document.replace('SUMMARY', html.escape(json.dumps(summary, indent=2)))
    (output / 'comparison.html').write_text(document, encoding='utf-8')


def pilot(pdf, baseline, output, executable=None, page_numbers=(54, 106, 150), dpi=300):
    if output.exists() and any(output.iterdir()):
        raise ValueError('Choose a new or empty output directory; prior experiments are preserved.')
    if output.resolve() == baseline.resolve():
        raise ValueError('The report directory must differ from the baseline run.')
    if not 150 <= dpi <= 600:
        raise ValueError('Choose a rendering DPI from 150 to 600.')
    page_numbers = list(dict.fromkeys(page_numbers))
    if not page_numbers:
        raise ValueError('Select at least one PDF page.')
    baseline_summary = read_json(baseline / 'summary.json')
    if baseline_summary.get('parser_version') != '4.0-date-candidates':
        raise ValueError('Supply the original v4 extraction run, such as runs\\plat_a_004.')
    source_hash = sha256(pdf)
    if source_hash not in baseline_summary['source_sha256'].values():
        raise ValueError('Source PDF hash differs from the baseline extraction.')
    baseline_hash = sha256(baseline / 'summary.json')
    tesseract = find_tesseract(executable)
    version_result = run_command([tesseract, '--version'], timeout=30)
    version = (version_result.stdout or version_result.stderr).strip()
    language_result = run_command([tesseract, '--list-langs'], timeout=30)
    languages = language_result.stdout + '\n' + language_result.stderr
    if 'eng' not in [line.strip() for line in languages.splitlines()]:
        raise ValueError('English language data (eng) is not installed.')
    details = []
    with fitz.open(pdf) as document:
        if any(page < 1 or page > len(document) for page in page_numbers):
            raise ValueError('A selected PDF page is out of range; numbering starts at 1.')
        output.mkdir(parents=True, exist_ok=True)
        (output / 'run_status.json').write_text(json.dumps({'status': 'running', 'completed_pdf_pages': []}), encoding='utf-8')
        try:
            for number in page_numbers:
                print(f'OCR comparison: PDF page {number}...', file=sys.stderr, flush=True)
                start = time.monotonic()
                page = document[number - 1]
                prefix = f'page_{number:03}'
                image = output / (prefix + '.png')
                stem = output / (prefix + '_tesseract')
                page.get_pixmap(dpi=dpi, colorspace=fitz.csRGB, alpha=False).save(image)
                raw_existing = page.get_text()
                existing = physical_lines(page.get_text('words'))
                (output / (prefix + '_existing_raw.txt')).write_text(raw_existing, encoding='utf-8')
                (output / (prefix + '_existing_layout.txt')).write_text(existing, encoding='utf-8')
                command = [tesseract, str(image.resolve()), str(stem.resolve()), '-l', 'eng',
                           '--psm', '6', '--dpi', str(dpi), 'txt', 'tsv']
                process = run_command(command)
                (output / (prefix + '_tesseract.log')).write_text(process.stderr, encoding='utf-8')
                text = stem.with_suffix('.txt').read_text(encoding='utf-8-sig')
                words = read_tsv(stem.with_suffix('.tsv'), dpi)
                (output / (prefix + '_tokens.json')).write_text(json.dumps(words, indent=2, ensure_ascii=False), encoding='utf-8')
                if not words:
                    raise ValueError(f'Tesseract returned no words for PDF page {number}.')
                details.append(dict(pdf_page=number, pdf_size_points=[page.rect.width, page.rect.height],
                                    existing_word_count=len(page.get_text('words')), fresh_word_count=len(words),
                                    fresh_words_below_60_confidence=sum(w['confidence'] < 60 for w in words),
                                    existing_site_line_count=sum(bool(re.match(r'^Site\s*\d', line, re.I)) for line in existing.splitlines()),
                                    fresh_site_line_count=sum(bool(re.match(r'^Site\s*\d', line, re.I)) for line in text.splitlines()),
                                    elapsed_seconds=round(time.monotonic() - start, 2),
                                    command=command))
                (output / 'run_status.json').write_text(json.dumps({'status': 'running', 'completed_pdf_pages': [d['pdf_page'] for d in details]}), encoding='utf-8')
        except Exception as error:
            (output / 'run_status.json').write_text(json.dumps({'status': 'failed', 'completed_pdf_pages': [d['pdf_page'] for d in details], 'error': str(error)}, indent=2), encoding='utf-8')
            raise
    if sha256(pdf) != source_hash or sha256(baseline / 'summary.json') != baseline_hash:
        raise ValueError('Source input changed during processing. Discard this comparison.')
    summary = dict(experiment='fresh-ocr-pilot-1.0', pdf_pages=page_numbers,
                   page_count=len(details), render_dpi=dpi, language='eng', page_segmentation_mode=6,
                   tesseract_version=version.splitlines()[0], pymupdf_version=fitz.VersionBind,
                   source_pdf_sha256=source_hash, baseline_summary_sha256=baseline_hash,
                   records_or_links_changed=0, original_files_modified=False,
                   accuracy_measured=False, validation_complete=False,
                   limitations=['Pages selected from difficult cases; no representative accuracy estimate.',
                                'Word and site-line counts measure detection, not correctness or record completeness.',
                                'Tesseract confidence scores are not calibrated probabilities of correctness.',
                                'Higher rendering DPI does not restore missing source-image detail.',
                                'The existing saved record extractions and reviews have not been replaced.'],
                   pages=details, report=str(output / 'comparison.html'),
                   review_bundle=str(output / 'ocr_pilot_review.zip'))
    write_report(output, details, summary)
    (output / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    (output / 'environment.txt').write_text(version + '\n\n' + languages, encoding='utf-8')
    (output / 'run_status.json').write_text(json.dumps({'status': 'complete', 'completed_pdf_pages': page_numbers}), encoding='utf-8')
    bundle = output / 'ocr_pilot_review.zip'
    with zipfile.ZipFile(bundle, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(output.iterdir()):
            if path.is_file() and path != bundle:
                archive.write(path, path.name)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pdf', type=Path)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--tesseract')
    parser.add_argument('--pages', type=int, nargs='+', default=[54, 106, 150])
    parser.add_argument('--dpi', type=int, default=300)
    args = parser.parse_args()
    try:
        result = pilot(args.pdf, args.baseline, args.output, args.tesseract, args.pages, args.dpi)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f'OCR pilot stopped: {error}\n')


if __name__ == '__main__':
    main()
