"""Read-only data quality and map-key audit for the remaining cemetery plats.
Run from the project root. Writes reports only, without creating GIS joins.
"""
import argparse,collections,csv,datetime,decimal,hashlib,html,json,re
from pathlib import Path


def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,x):p.write_text(json.dumps(x,indent=2,ensure_ascii=False),encoding='utf-8')
def csv_write(p,rows,fields):
 with p.open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(rows)
def lot_key(value):
 if value is None or str(value).strip()=='':return None
 try:n=decimal.Decimal(str(value).strip())
 except decimal.InvalidOperation:return None
 if not n.is_finite() or n<0:return None
 return format(n.normalize(),'f')
def date_value(value):
 if value is None or str(value).strip()=='':return None,'blank'
 text=str(value).strip()
 if re.search(r'(?:IB|CR|TS)\s*[:;]?\s*(?:Death|Birth|Burial)',text,re.I):return None,'source_specific_assertions_preserved'
 if not re.fullmatch(r'\d{4}(?:-\d{2}){0,2}',text):return None,'unparsed_working_date'
 parts=list(map(int,text.split('-')))
 try:d=datetime.date(parts[0],parts[1] if len(parts)>1 else 1,parts[2] if len(parts)>2 else 1)
 except ValueError:return None,'invalid_calendar_date_as_entered'
 return (d,len(parts)),'parsed'


def run(base,map_csv,map_meta,out):
 if out.exists():raise ValueError('Output already exists. Choose a new --output folder.')
 records=load(base/'working_records.json');summary=load(base/'summary.json')
 if summary.get('exception_resolver_version')!='remaining-exceptions-1.0':raise ValueError('Expected the resolved remaining_working_002 snapshot.')
 meta=load(map_meta)
 if sha(map_csv)!=meta['map_reference_sha256']:raise ValueError('Map reference fingerprint differs.')
 with map_csv.open(encoding='utf-8-sig',newline='') as f:map_rows=list(csv.DictReader(f))
 if len(map_rows)!=meta['rows']:raise ValueError('Map reference row count differs.')
 if len({r['map_objectid'] for r in map_rows})!=len(map_rows):raise ValueError('Duplicate map OBJECTIDs')
 index=collections.defaultdict(list);bylot=collections.defaultdict(list);unnumbered=0
 for r in map_rows:
  k=lot_key(r['owner_lot']);plat=r['owner_plat'].strip().upper()
  if k is None:unnumbered+=1;continue
  index[plat,k].append(r);bylot[k].append(r)
 duplicate_keys=[dict(owner_plat=p,owner_lot=k,map_features=len(rows),map_objectids=';'.join(x['map_objectid'] for x in rows)) for (p,k),rows in index.items() if len(rows)>1]
 results=[];issues=[];status_counts=collections.Counter();section_counts=collections.defaultdict(collections.Counter)
 working_plat_missing=0;records_byid={r['candidate_id']:r for r in records};ids=set()
 for r in records:
  cid=r['candidate_id']
  if cid in ids:raise ValueError('Duplicate source-entry ID')
  ids.add(cid)
  if r['section']=='APPENDIX':continue
  v=r['working_values'];plat=r['section']
  if v.get('Plat') in (None,''):working_plat_missing+=1
  if v.get('Plat') not in (None,'',plat):
   issues.append(dict(candidate_id=cid,plat=plat,lot=v['Lot'],site=v['Site'],name=v['Full name'],field='Plat',value=v.get('Plat'),reason='working_plat_differs_from_configured_book_section',pdf_pages=','.join(map(str,r['pdf_pages']))))
  key=lot_key(v['Lot']);matches=index[plat,key] if key is not None else []
  alternatives=bylot[key] if key is not None else []
  if key is None:status='unresolved_book_lot'
  elif len(matches)==1:status='unique_same_book_plat_and_lot'
  elif len(matches)>1:status='duplicate_map_plat_lot_key'
  elif alternatives:status='same_lot_only_in_other_map_plat'
  else:status='no_numbered_map_lot'
  status_counts[status]+=1;section_counts[plat][status]+=1
  group=r.get('working_entry_type',r['entry_type'])=='group_burial'
  result=dict(candidate_id=cid,book_plat=plat,working_plat=v.get('Plat'),book_lot=v['Lot'],lot_division=v['Lot division'],
   site=v['Site'],name=v['Full name'] or r.get('group_label_as_printed'),entry_type=r.get('working_entry_type',r['entry_type']),
   pdf_pages=','.join(map(str,r['pdf_pages'])),map_status=status,
   map_objectid_suggestion=matches[0]['map_objectid'] if len(matches)==1 else None,
   same_plat_map_objectids=';'.join(m['map_objectid'] for m in matches),
   other_plat_hints=';'.join(m['owner_plat']+':'+m['map_objectid'] for m in alternatives if m['owner_plat'].strip().upper()!=plat),
   association_applied=False,geometry_verified=False)
  results.append(result)
  if v['Lot division'] not in ('',None,'N','S','E','W'):
   issues.append(dict(candidate_id=cid,plat=plat,lot=v['Lot'],site=v['Site'],name=v['Full name'],field='Lot division',value=v['Lot division'],reason='unrecognized_division',pdf_pages=result['pdf_pages']))
  if v['Site'] is not None and (not re.fullmatch(r'\d+',str(v['Site'])) or int(v['Site'])>12):
   issues.append(dict(candidate_id=cid,plat=plat,lot=v['Lot'],site=v['Site'],name=v['Full name'],field='Site',value=v['Site'],reason='nonstandard_site_value_requires_source_context',pdf_pages=result['pdf_pages']))
  parsed={}
  for field in ('Birthday','Death Day','Burial'):
   value=v[field];date,status_date=date_value(value);parsed[field]=date
   if status_date not in ('blank','parsed'):
    issues.append(dict(candidate_id=cid,plat=plat,lot=v['Lot'],site=v['Site'],name=v['Full name'] or r.get('group_label_as_printed'),field=field,value=value,reason=status_date,pdf_pages=result['pdf_pages']))
  for a,b,reason in [('Birthday','Death Day','birth_after_death'),('Death Day','Burial','burial_before_death')]:
   da,db=parsed[a],parsed[b]
   if da and db and da[1]==db[1]==3 and da[0]>db[0]:
    issues.append(dict(candidate_id=cid,plat=plat,lot=v['Lot'],site=v['Site'],name=v['Full name'] or r.get('group_label_as_printed'),field=a+' / '+b,value=str(v[a])+' / '+str(v[b]),reason=reason+'_as_recorded_do_not_infer_correction',pdf_pages=result['pdf_pages']))
  da,db=parsed['Death Day'],parsed['Burial']
  if da and db and da[1]==db[1]==3 and (db[0]-da[0]).days>365:
   issues.append(dict(candidate_id=cid,plat=plat,lot=v['Lot'],site=v['Site'],name=v['Full name'] or r.get('group_label_as_printed'),field='Death Day / Burial',value=str(v['Death Day'])+' / '+str(v['Burial']),reason='long_death_to_burial_interval_may_be_valid',pdf_pages=result['pdf_pages']))
 lot_groups=collections.defaultdict(list)
 for row in results:
  if row['map_status']!='unique_same_book_plat_and_lot':lot_groups[row['book_plat'],str(row['book_lot']),row['map_status']].append(row)
 exceptions=[]
 for (plat,lot,status),rows in lot_groups.items():
  exceptions.append(dict(book_plat=plat,book_lot=lot,map_status=status,source_entries=len(rows),
    candidate_ids=';'.join(x['candidate_id'] for x in rows),pdf_pages=';'.join(sorted({x['pdf_pages'] for x in rows})),
    suggested_same_plat_objectids=';'.join(sorted({x['same_plat_map_objectids'] for x in rows if x['same_plat_map_objectids']})),
    other_plat_hints=';'.join(sorted({x['other_plat_hints'] for x in rows if x['other_plat_hints']}))))
 exceptions.sort(key=lambda x:(x['book_plat'],x['map_status'],x['book_lot']))
 members=load(base/'group_members.json');groups=load(base/'group_burials.json')
 if len(members)!=10 or len(groups)!=1 or any(m['site'] is not None for m in members):raise ValueError('Group-burial inventory differs')
 overview=dict(audit_version='remaining-quality-gis-1.0',source_entries_excluding_appendix=len(results),
  appendix_candidates_excluded=sum(r['section']=='APPENDIX' for r in records),map_reference_features=len(map_rows),map_reference_unnumbered_features=unnumbered,
  map_status_counts=dict(status_counts),by_book_plat={k:dict(v) for k,v in section_counts.items()},
  exception_lot_groups=len(exceptions),map_duplicate_plat_lot_keys=len(duplicate_keys),
  duplicate_map_keys_in_remaining_book_plats=sum(x['owner_plat'] in section_counts for x in duplicate_keys),
  data_quality_flags=len(issues),data_quality_reason_counts=dict(collections.Counter(x['reason'] for x in issues)),
  grouped_entries_using_configured_book_plat=working_plat_missing,
  group_burials=1,group_member_candidates=10,links_applied=0,fields_changed=0,
  geometry_verified=False,validation_complete=False,
  input_sha256=dict(working_records=sha(base/'working_records.json'),map_reference=sha(map_csv)),
  map_reference_source=meta['source_export'],map_reference_source_sha256=meta['source_export_sha256'],
  limitations=['Unique attribute matches are suggestions, not verified burial locations.',
   'The map reference is the last verified export, not a fresh check of the live ArcGIS layer.',
   'Other-plat hints do not establish equivalence; book and owner plat labels remain distinct.',
   'Duplicate map keys may represent separate geometry; no feature deduplication is performed.',
   'Group members inherit group lot context only and are not added as additional parent entries in the match counts.',
   'Blank dates are not automatically errors; printed date conflicts and long burial intervals are preserved.',
   'Multi-lot and grouped-site source entries still require separate structural review.'])
 out.mkdir(parents=True,exist_ok=False)
 save(out/'summary.json',overview);save(out/'map_reference_metadata.json',meta)
 csv_write(out/'map_match_candidates.csv',results,list(results[0]))
 csv_write(out/'map_exception_lots.csv',exceptions,['book_plat','book_lot','map_status','source_entries','candidate_ids','pdf_pages','suggested_same_plat_objectids','other_plat_hints'])
 csv_write(out/'duplicate_map_keys.csv',duplicate_keys,['owner_plat','owner_lot','map_features','map_objectids'])
 csv_write(out/'data_quality_flags.csv',issues,['candidate_id','plat','lot','site','name','field','value','reason','pdf_pages'])
 def esc(x):return html.escape('' if x is None else str(x))
 def table(rows,fields):return '<table><tr>'+''.join('<th>'+esc(f)+'</th>' for f in fields)+'</tr>'+''.join('<tr>'+''.join('<td>'+esc(row.get(f))+'</td>' for f in fields)+'</tr>' for row in rows)+'</table>'
 report='''<!doctype html><html lang="en"><meta charset="utf-8"><title>Remaining plats: quality and GIS audit</title><style>body{font:15px/1.5 system-ui,sans-serif;margin:24px;color:#24352f}h1,h2{color:#285340}table{border-collapse:collapse;width:100%;margin-bottom:24px}td,th{text-align:left;border-bottom:1px solid #ccd7cf;padding:8px;vertical-align:top;overflow-wrap:anywhere}th{background:#eaf0eb}p{max-width:1000px}.notice{padding:14px;background:#fff2d7}summary{cursor:pointer;padding:10px;background:#eaf0eb}details{margin:12px 0}</style><h1>Remaining plats: quality and map-key audit</h1><p class="notice">This report creates no GIS joins and changes no field values. Unique matches compare book plat and base lot against the last verified map export. They do not verify geometry or exact grave positions.</p>'''
 report+='<h2>Attribute-match results</h2>'+table([dict(status=k,entries=v) for k,v in status_counts.items()],['status','entries'])
 report+='<p>Lot divisions remain separate; .5 lots remain distinct. Grouped source entries use their configured book section for this audit; no source data is rewritten. Appendix amendments are excluded from the join suggestions.</p>'
 report+='<h2>Exceptions grouped by book lot</h2>'+table(exceptions,['book_plat','book_lot','map_status','source_entries','pdf_pages','suggested_same_plat_objectids','other_plat_hints'])
 report+='<details><summary>Duplicate map keys across the full export (includes the Individual section): inspect geometry before making changes</summary>'+table(duplicate_keys,['owner_plat','owner_lot','map_features','map_objectids'])+'</details>'
 report+='<h2>Recorded data requiring context</h2><p>Flags identify values to inspect, not established transcription errors. Keep as printed when that is the source, including impossible calendar dates or valid reburial intervals. Competing IB/CR/TS assertions need structured source-specific fields.</p>'+table(issues,['candidate_id','plat','lot','site','name','field','value','reason','pdf_pages'])
 report+='<h2>Limits</h2><ul>'+''.join('<li>'+esc(x)+'</li>' for x in overview['limitations'])+'</ul><p>Reference: '+esc(meta['source_export'])+'. Original source entries, all review decisions and GIS data remain unchanged.</p></html>'
 (out/'audit_report.html').write_text(report,encoding='utf-8')
 return overview


def main():
 p=argparse.ArgumentParser(description=__doc__);folder=Path(__file__).resolve().parent
 p.add_argument('--base',type=Path,default=Path('runs/remaining_working_002'))
 p.add_argument('--map-reference',type=Path,default=folder/'map_reference.csv')
 p.add_argument('--map-metadata',type=Path,default=folder/'map_reference.json')
 p.add_argument('--output',type=Path,default=Path('runs/remaining_quality_gis_audit_002'))
 a=p.parse_args()
 try:print(json.dumps(run(a.base,a.map_reference,a.map_metadata,a.output),indent=2))
 except (OSError,ValueError,KeyError) as e:p.exit(1,'Audit stopped: '+str(e)+'\n')
if __name__=='__main__':main()
