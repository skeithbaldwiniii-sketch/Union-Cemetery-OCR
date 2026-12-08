r"""Read-only project inventory and source-review bundle before GitHub migration.

Run from the cemetery project root:
  .\.venv\Scripts\python.exe .\cemetery_audit_project_for_github.py

Uses only Python's standard library. Does not import project code, move/delete
project files, create a repository, commit, push, or contact a remote service.
Writes a new sibling audit folder and a ZIP to return for review.
"""
import argparse
import ast
import collections
import csv
import datetime
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time
import tokenize
import zipfile

VERSION='cemetery-github-preflight-1.0'
CURRENT=('runs/plat_a_appendix_001','runs/remaining_working_008','runs/remaining_map_crosswalk_007')
ENV_DIRS={'.venv','venv','env','__pycache__','.pytest_cache','.mypy_cache','.ruff_cache','node_modules'}
TEXT_EXT={'.py','.ps1','.sh','.bat','.cmd','.md','.txt','.json','.csv','.toml','.yaml','.yml','.ini','.cfg','.env','.log','.xml','.html','.gitignore','.gitattributes'}
TEXT_NAMES={'.env','.gitignore','.gitattributes','.npmrc','.pypirc','.netrc','config','credentials','license','dockerfile','makefile'}
SOURCE_EXT={'.py','.ps1','.sh','.bat','.cmd','.md','.toml','.yaml','.yml','.ini','.cfg'}
MANIFEST_NAMES={'summary.json','manifest.json','package.json','build_summary.json','verification_results.json','install_manifest.json','pyproject.toml','setup.cfg','setup.py','requirements.txt','environment.yml','environment.yaml'}
PATTERNS=[
    ('private_key',re.compile(rb'-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED )?PRIVATE KEY-----')),
    ('github_token',re.compile(rb'\b(?:gh[pousr]_[A-Za-z0-9]{20,255}|github_pat_[A-Za-z0-9_]{30,255})\b')),
    ('aws_access_key',re.compile(rb'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b')),
    ('slack_token',re.compile(rb'\bxox[baprs]-[A-Za-z0-9-]{15,255}\b')),
    ('openai_style_key',re.compile(rb'\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,255}\b')),
    ('google_api_key',re.compile(rb'\bAIza[A-Za-z0-9_-]{30,100}\b')),
    ('credential_literal',re.compile(rb'''(?i)\b(?:api[_-]?key|api[_-]?token|access[_-]?token|refresh[_-]?token|client[_-]?secret|password|passwd|secret[_-]?key|database[_-]?url|connection[_-]?string)\s*["']?\s*[:=]\s*["'][^"'\r\n]{8,500}["']''')),
    ('unquoted_credential_assignment',re.compile(rb'''(?im)^\s*(?:export\s+)?(?:api[_-]?key|api[_-]?token|access[_-]?token|refresh[_-]?token|client[_-]?secret|password|passwd|secret[_-]?key|database[_-]?url|connection[_-]?string)\s*[:=]\s*[^\s"'#$]{8,500}''')),
    ('credential_in_url',re.compile(rb'(?i)https?://[^\s/:@"\']+:[^\s/@"\']+@')),
]


def save(p,d):Path(p).write_text(json.dumps(d,indent=2,ensure_ascii=False),encoding='utf-8')
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1048576),b''):h.update(b)
    return h.hexdigest()
def relative(p,root):return p.relative_to(root).as_posix()
def credential_name(p):
    n=p.name.lower()
    template=any(n.endswith(x) for x in ('.example','.sample','.template'))
    return (n in {'.npmrc','.pypirc','.netrc','credentials','id_rsa','id_ed25519','id_dsa'}
            or (n.startswith('.env') and not template) or p.suffix.lower() in {'.key','.p12','.pfx','.pem'})
def category(rel):
    p=Path(rel);parts=set(x.lower() for x in p.parts);n=p.name.lower();ext=p.suffix.lower()
    if '.git' in parts:return 'git_internal'
    if parts & ENV_DIRS or ext in {'.pyc','.pyo'}:return 'environment_or_cache'
    if credential_name(p):return 'credential_file_review'
    if any(rel==x or rel.startswith(x+'/') for x in CURRENT):return 'current_checkpoint_preserve'
    if rel.startswith('need_validation/'):return 'validation_notes_preserve'
    if rel.startswith('runs/'):return 'historical_run_preserve_until_dependencies_checked'
    if rel.startswith('reviews/'):return 'review_evidence_or_tools_preserve'
    if ext in {'.pdf','.xlsx','.xls','.xlsm','.tif','.tiff','.png','.jpg','.jpeg','.webp'}:return 'source_or_evidence_asset'
    if ext in {'.zip','.7z','.rar','.tar','.gz'}:return 'archive_review'
    if ext in SOURCE_EXT or n in MANIFEST_NAMES or n in {'.gitignore','.gitattributes','license','license.txt'}:return 'source_documentation_or_config'
    if ext in {'.csv','.json','.jsonl','.sqlite','.db','.parquet','.gpkg','.shp','.dbf','.aprx'}:return 'data_or_generated_output_review'
    return 'unclassified_review'


def scan_file(path,text_scan):
    before=path.stat();h=hashlib.sha256();findings=set();tail=b'';newlines=0
    with path.open('rb') as f:
        while True:
            chunk=f.read(1048576)
            if not chunk:break
            h.update(chunk)
            if text_scan:
                block=tail+chunk
                base_line=newlines-tail.count(b'\n')+1
                for rule,pattern in PATTERNS:
                    for match in pattern.finditer(block):
                        findings.add((rule,base_line+block[:match.start()].count(b'\n')))
                tail=block[-4096:]
            newlines+=chunk.count(b'\n')
    after=path.stat()
    stable=(before.st_size,before.st_mtime_ns)==(after.st_size,after.st_mtime_ns)
    return h.hexdigest(),stable,sorted(findings)


def python_info(path):
    info=dict(imports=[],has_main_guard=False,functions=[],file_operations=[],run_review_references=[],absolute_path_literal_lines=[])
    try:
        with tokenize.open(path) as f:tree=ast.parse(f.read(),filename=path.name)
        for node in ast.walk(tree):
            if isinstance(node,ast.Import):info['imports'].extend(a.name for a in node.names)
            elif isinstance(node,ast.ImportFrom) and node.module:info['imports'].append(node.module)
            elif isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):info['functions'].append(node.name)
            elif isinstance(node,ast.Compare) and isinstance(node.left,ast.Name) and node.left.id=='__name__':
                if any(isinstance(x,ast.Constant) and x.value=='__main__' for x in node.comparators):info['has_main_guard']=True
            elif isinstance(node,ast.Call):
                func=node.func;label=func.attr if isinstance(func,ast.Attribute) else func.id if isinstance(func,ast.Name) else ''
                if label in {'unlink','remove','rmtree','rename','replace','write_text','write_bytes','exec','eval'}:
                    info['file_operations'].append(dict(operation=label,line=node.lineno))
            elif isinstance(node,ast.Constant) and isinstance(node.value,str):
                value=node.value.replace('\\','/')
                if re.match(r'^[A-Za-z]:/|^/(?:home|Users|workspace)/',value):info['absolute_path_literal_lines'].append(node.lineno)
                for match in re.finditer(r'\b(?:runs|reviews|need_validation)/[A-Za-z0-9_./-]+',value):
                    info['run_review_references'].append(match.group(0).rstrip('./'))
        for key in ('imports','functions','run_review_references','absolute_path_literal_lines'):info[key]=sorted(set(info[key]))
        info['syntax_status']='parsed_without_execution'
    except (OSError,SyntaxError,UnicodeError,ValueError) as exc:
        info['syntax_status']=type(exc).__name__
        info['syntax_error_line']=getattr(exc,'lineno',None)
    return info


def git_info(root):
    git=shutil.which('git')
    if not git:return dict(available=False,tracked_files=[])
    base=[git,'--no-optional-locks','-c','core.fsmonitor=false','-C',str(root)]
    def command(args):
        return subprocess.run(base+args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30,check=False)
    try:
        result=command(['rev-parse','--show-toplevel'])
        if result.returncode:return dict(available=True,is_repository=False,tracked_files=[])
        tracked=command(['ls-files','-z','--cached','--','.'])
        status=command(['status','--porcelain=v1','-z','--untracked-files=normal','--','.'])
        branch=command(['rev-parse','--abbrev-ref','HEAD'])
        return dict(available=True,is_repository=True,repository_root=result.stdout.decode('utf-8','replace').strip(),
            branch=branch.stdout.decode('utf-8','replace').strip(),
            tracked_files=sorted(set(x.replace('\\','/') for x in tracked.stdout.decode('utf-8','replace').split('\0') if x)),
            status_entries=[x for x in status.stdout.decode('utf-8','replace').split('\0') if x],
            remote_urls_collected=False)
    except (OSError,subprocess.TimeoutExpired):return dict(available=True,status='git_metadata_unavailable',tracked_files=[])


def writecsv(path,rows,fields):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader()
        for row in rows:
            # Prevent filenames from becoming spreadsheet formulas. JSON/index retains exact paths.
            safe={k:("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v) for k,v in row.items()}
            w.writerow(safe)


def checkpoints(root):
    reports=[]
    for folder,filename,kind in [
        (CURRENT[0],'working/working_data.json','plat_a'),
        (CURRENT[1],'working_records.json','remaining'),
        (CURRENT[2],'approved_crosswalk.json','approved_crosswalk')]:
        p=root/folder/filename;item=dict(snapshot=folder,file=filename,exists=p.is_file())
        if p.is_file():
            try:
                d=json.loads(p.read_text(encoding='utf-8-sig'))
                if kind=='plat_a':
                    people=d['people'];ids=[x['record_id'] for x in people]
                    item.update(working_records=len(ids),duplicate_record_ids=len(ids)-len(set(ids)),
                        appendix_associations=len(d.get('appendix_associations',[])),
                        people_without_source_workbook_row=sum(x.get('excel_row') is None for x in people))
                elif kind=='remaining':
                    ids=[x['candidate_id'] for x in d]
                    item.update(source_records=len(ids),duplicate_record_ids=len(ids)-len(set(ids)),
                        appendix_sources=sum(x.get('section')=='APPENDIX' for x in d),
                        plat_a_integrated_receipts=sum(bool(x.get('appendix_review',{}).get('plat_a_registry_applied')) for x in d))
                else:item['approved_entries']=len(d)
            except (OSError,ValueError,KeyError,TypeError,AttributeError):item['status']='checkpoint_parse_failed'
        reports.append(item)
    return reports


def audit(root,output=None,bundle_limit_mib=75):
    root=Path(root).resolve()
    if not root.is_dir():raise ValueError('Project root is not a directory.')
    now=datetime.datetime.now(datetime.timezone.utc)
    output=Path(output).resolve() if output else root.parent/('Union_Cemetery_GitHub_Audit_'+now.strftime('%Y%m%d_%H%M%S_%f'))
    if output==root or root in output.parents:raise ValueError('Choose an output folder outside the project.')
    output.mkdir(parents=True,exist_ok=False)
    git=git_info(root);tracked=set(git.get('tracked_files',[]))
    files=[];directories=[];errors=[];skipped=[];secrets=[];code=[];csv_findings=[];candidates=[]
    last_update=time.monotonic();total_bytes=0
    def walk(folder):
        try:
            with os.scandir(folder) as iterator:entries=sorted(iterator,key=lambda e:e.name.lower())
        except OSError as exc:
            errors.append(dict(path=relative(Path(folder),root),operation='list_directory',error=type(exc).__name__));return
        for entry in entries:
            p=Path(entry.path);rel=relative(p,root)
            try:
                st=entry.stat(follow_symlinks=False)
                tag=getattr(st,'st_reparse_tag',0)
                if entry.is_symlink() or (hasattr(p,'is_junction') and p.is_junction()) or tag in (0xA0000003,0xA000000C):
                    skipped.append(dict(path=rel,reason='symbolic_link_or_junction_not_followed'));continue
                if stat.S_ISDIR(st.st_mode):
                    directories.append(rel);yield from walk(p)
                elif stat.S_ISREG(st.st_mode):yield p,rel,st
                else:skipped.append(dict(path=rel,reason='non_regular_filesystem_entry'))
            except OSError as exc:errors.append(dict(path=rel,operation='stat',error=type(exc).__name__))
    for path,rel,st in walk(root):
        cat=category(rel);ext=path.suffix.lower();text_scan=ext in TEXT_EXT or path.name.lower() in TEXT_NAMES
        row=dict(path=rel,bytes=st.st_size,extension=ext,category=cat,hard_link_count=st.st_nlink,
            modified_utc=datetime.datetime.fromtimestamp(st.st_mtime,datetime.timezone.utc).isoformat(),
            sha256='',stable_during_read=False,tracked_by_git=rel in tracked,secret_scan='text_pattern_scan' if text_scan else 'not_text_scanned')
        findings=[]
        try:
            fingerprint,stable,findings=scan_file(path,text_scan)
            row.update(sha256=fingerprint,stable_during_read=stable)
            if not stable:errors.append(dict(path=rel,operation='hash',error='file_changed_during_read'))
            for rule,line in findings:secrets.append(dict(path=rel,rule=rule,line=line,category=cat,matched_value_included=False))
        except OSError as exc:errors.append(dict(path=rel,operation='read',error=type(exc).__name__))
        if credential_name(path):secrets.append(dict(path=rel,rule='credential_filename_review',line=None,category=cat,matched_value_included=False))
        row['potential_sensitive_findings']=len(findings)+(1 if credential_name(path) else 0)
        files.append(row);total_bytes+=st.st_size
        project_owned=cat not in {'environment_or_cache','git_internal'}
        if project_owned and ext=='.py' and st.st_size<=5*1048576 and row['sha256'] and not row['potential_sensitive_findings']:
            info=python_info(path);info['path']=rel;code.append(info)
        if project_owned and ext=='.csv' and row['sha256'] and not row['potential_sensitive_findings']:
            try:
                with path.open(encoding='utf-8-sig',newline='') as f:header=next(csv.reader([f.readline(1048576)]),[])
                duplicated=[k for k,v in collections.Counter(header).items() if v>1]
                if duplicated:csv_findings.append(dict(path=rel,duplicate_columns=duplicated))
            except (OSError,UnicodeError,csv.Error):csv_findings.append(dict(path=rel,status='header_not_readable'))
        wanted=(ext in SOURCE_EXT or path.name.lower() in MANIFEST_NAMES or path.name.lower() in {'.gitignore','.gitattributes','license','license.txt'}
                or (path.name.lower().startswith('readme') and ext in {'.txt','.md','.rst'})
                or (path.name.lower().startswith('requirements') and ext=='.txt'))
        if project_owned and wanted:candidates.append((path,row))
        if time.monotonic()-last_update>10:
            print(f'Inventoried {len(files):,} files; {total_bytes/1048576:,.0f} MiB read/listed.',flush=True);last_update=time.monotonic()
    byhash=collections.defaultdict(list)
    for f in files:
        if f['sha256'] and f['stable_during_read']:byhash[f['sha256']].append(f)
    duplicates=[dict(sha256=k,bytes=group[0]['bytes'],copies=len(group),
        redundant_bytes=group[0]['bytes']*(len(group)-1),paths=[x['path'] for x in group]) for k,group in byhash.items() if len(group)>1]
    duplicates.sort(key=lambda x:x['redundant_bytes'],reverse=True)
    groups=collections.defaultdict(lambda:dict(files=0,bytes=0))
    for f in files:groups[f['category']]['files']+=1;groups[f['category']]['bytes']+=f['bytes']
    large=sorted((f for f in files if f['bytes']>=10*1048576),key=lambda x:x['bytes'],reverse=True)
    checkpoints_report=checkpoints(root)
    try:packages=sorted([dict(name=d.metadata.get('Name','unknown'),version=d.version) for d in importlib.metadata.distributions()],key=lambda x:x['name'].lower())
    except Exception:packages=[]
    source_index=[];omissions=[];included={};used=0;limit=int(bundle_limit_mib*1048576)
    zip_path=output/'Cemetery_Project_Audit_001.zip'
    with zipfile.ZipFile(zip_path,'x',compression=zipfile.ZIP_DEFLATED) as archive:
        for path,row in sorted(candidates,key=lambda x:x[1]['path']):
            rel=row['path'];reason=None
            if row['potential_sensitive_findings']:reason='potential_sensitive_content_or_credential_file'
            elif not row['stable_during_read'] or not row['sha256']:reason='unreadable_or_changing_file'
            elif row['bytes']>5*1048576:reason='source_sample_larger_than_5_MiB'
            fingerprint=row['sha256'];archive_name=included.get(fingerprint)
            if not reason and not archive_name and used+row['bytes']>limit:reason='source_bundle_size_cap'
            if reason:omissions.append(dict(path=rel,reason=reason));continue
            try:
                data=path.read_bytes()
                if hashlib.sha256(data).hexdigest()!=fingerprint:raise ValueError('changed')
                if not archive_name:
                    archive_name='source_samples/'+fingerprint+path.suffix.lower()
                    archive.writestr(archive_name,data);included[fingerprint]=archive_name;used+=len(data)
                source_index.append(dict(path=rel,archive_path=archive_name,sha256=fingerprint,bytes=row['bytes']))
            except (OSError,ValueError):omissions.append(dict(path=rel,reason='changed_or_unreadable_while_bundling'))
        summary=dict(audit_version=VERSION,project_root=str(root),audit_output=str(output),created_utc=now.isoformat(),
            regular_files=len(files),directories=len(directories),total_bytes=total_bytes,categories=dict(groups),
            files_without_fingerprint=sum(not f['sha256'] for f in files),files_changed_during_read=sum(bool(f['sha256']) and not f['stable_during_read'] for f in files),
            read_or_stat_errors=len(errors),links_or_special_entries_not_followed=len(skipped),
            duplicate_content_groups=len(duplicates),potential_redundant_bytes=sum(g['redundant_bytes'] for g in duplicates),
            potential_sensitive_findings=len(secrets),project_owned_sensitive_findings=sum(x['category'] not in {'environment_or_cache','git_internal'} for x in secrets),
            project_python_files_inspected=len(code),csv_header_findings=len(csv_findings),
            large_file_review_threshold_mib=10,large_files=len(large),source_paths_bundled=len(source_index),
            unique_source_payloads=len(included),source_payload_bytes=used,source_bundle_omissions=len(omissions),
            current_checkpoints=checkpoints_report,project_files_modified=False,repository_created=False,network_uploads=0,
            scope='All accessible regular files inventoried and hashed, including environments and Git internals. Links/junctions are listed without traversal. Content review is limited to eligible source/config/docs/manifests. Pattern scans are triage, not a guarantee that every secret was detected.')
        save(output/'audit_summary.json',summary);save(output/'file_inventory.json',files)
        save(output/'directory_inventory.json',directories);save(output/'duplicate_groups.json',duplicates)
        save(output/'potential_sensitive_findings.json',secrets);save(output/'python_source_inventory.json',code)
        save(output/'csv_header_findings.json',csv_findings);save(output/'scan_errors.json',errors)
        save(output/'links_not_followed.json',skipped);save(output/'git_metadata.json',git)
        save(output/'installed_packages.json',dict(python_version=sys.version,packages=packages))
        save(output/'source_index.json',source_index);save(output/'source_bundle_omissions.json',omissions)
        writecsv(output/'file_inventory.csv',files,list(files[0]) if files else ['path','bytes','sha256'])
        writecsv(output/'large_files.csv',large,['path','bytes','category','sha256','tracked_by_git'])
        report=['# Cemetery project audit collection','',
            f'Inventoried {len(files):,} regular files ({total_bytes/1073741824:.2f} GiB). No project files were edited, moved or deleted.',
            'The archive contains metadata and eligible source/configuration/documentation files, deduplicated by content hash. source_index.json maps each original path to its exact bundled payload.',
            'Book scans, images, full record tables, virtual environments, Git object data and credential-named files are not source payloads. Their accessible file metadata/hashes still appear in the inventory. Potential credential matches are reported by path, rule and line; matched values are never written to the findings report. Source files with a match are omitted from the payload for manual review.',
            'All historical runs are preservation candidates until dependency references have been reviewed. Duplicate bytes do not imply that a review journal or checkpoint can be deleted. Category labels are preliminary audit hints, not cleanup or publication approval.',
            'The 10 MiB large-file threshold and source payload cap are audit settings, not claims about hosting limits.',
            'Inspect scan_errors.json, links_not_followed.json and source_bundle_omissions.json before treating coverage as complete. A pattern scan can miss secrets; no secret-free claim is made.',
            'This collector does not create, stage, commit, publish or push a repository. No GitHub access or login is required.','',
            'Return Cemetery_Project_Audit_001.zip and the printed summary for the actual migration audit.','']
        (output/'README.md').write_text('\n'.join(report),encoding='utf-8')
        payloads={p.name:sha(p) for p in output.iterdir() if p.is_file() and p!=zip_path}
        save(output/'audit_manifest.json',payloads)
        for path in sorted(output.iterdir()):
            if path.is_file() and path!=zip_path:archive.write(path,'audit/'+path.name)
    with zipfile.ZipFile(zip_path) as archive:
        if archive.testzip() is not None:raise ValueError('Audit archive failed verification.')
    return dict(audit_collection_complete=True,migration_review_complete=False,files_inventoried=len(files),read_or_stat_errors=len(errors),links_not_followed=len(skipped),
        potential_sensitive_findings=len(secrets),source_bundle_omissions=len(omissions),project_files_modified=False,
        audit_folder=str(output),upload_this_file=str(zip_path),archive_bytes=zip_path.stat().st_size)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--project-root',type=Path,default=Path.cwd())
    p.add_argument('--output',type=Path,help='New audit folder outside the project; existing folders are refused.')
    p.add_argument('--source-bundle-limit-mib',type=int,default=75)
    a=p.parse_args()
    if a.source_bundle_limit_mib<0:p.error('Source bundle limit cannot be negative.')
    try:
        print('Read-only inventory starting. Hashing environments and historical runs may take several minutes.',flush=True)
        print(json.dumps(audit(a.project_root,a.output,a.source_bundle_limit_mib),indent=2))
    except (OSError,ValueError,KeyError,zipfile.BadZipFile) as exc:p.exit(1,'Project audit stopped: '+str(exc)+'\n')


if __name__=='__main__':main()
