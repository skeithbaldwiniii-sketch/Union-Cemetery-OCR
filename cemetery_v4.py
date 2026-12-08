"""Plat A full baseline reconciliation. Existing OCR only; workbook used only for linkage.
Usage: python cemetery_v4.py BOOK_I.pdf PLAT_A.xlsx OUTPUT_DIR
Requires pymupdf, openpyxl (workbook read only).
"""
import sys,re,csv,json,hashlib,datetime,collections,difflib
from pathlib import Path
import fitz,openpyxl
import argparse
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('pdf',type=Path);parser.add_argument('workbook',type=Path);parser.add_argument('output',type=Path)
args=parser.parse_args();pdf,xlsx,out=args.pdf,args.workbook,args.output
if out.exists() and any(out.iterdir()):parser.error('Output directory must be empty or new; preserve previous runs.')
out.mkdir(parents=True,exist_ok=True)
SAMPLE=list(range(9,193));doc=fitz.open(pdf)
def norm(v):return re.sub('[^a-z0-9]','',str(v or '').lower())
def identifier(s):
 s=s.strip(' :.,');s=s.translate(str.maketrans({'I':'1','l':'1','O':'0','t':'1'}));return s if re.fullmatch(r'\d+(?:\.5)?',s) else None
def lines(page):
 groups=[]
 for w in sorted(page.get_text('words'),key=lambda w:w[3]):
  if not groups or abs(w[3]-groups[-1][0])>3.4:groups.append([w[3],[w]])
  else:groups[-1][1].append(w)
 return [sorted(g[1],key=lambda w:w[0]) for g in groups]
# Build record boundaries from left-margin anchors, scanning all preceding pages
# so page-top continuation retains lot context. Coordinates are never derived from Excel.
records=[];lot=None;current=None;events=[]
for pno in range(9,max(SAMPLE)+1):
 page=doc[pno-1];width=page.rect.width;words=page.get_text('words');anchors=[]
 for w in words:
  if w[0]>width*.27 or w[1]>page.rect.height*.9:continue
  if re.fullmatch(r'(?:Lot|L[ao]t|Lof|I[.,]at|[lLI],[oO]t|l,o,j)[a-z!:.,0-9]*',w[4],re.I):kind='lot'
  elif re.fullmatch(r'(?:Site|Sile|Sit[e€c]|Sits|Sir[e€])[0-9IlOt]*',w[4],re.I):kind='site'
  else:continue
  anchors.append((w[3],kind,w))
 # A recognizable Owner label is an independent heading cue when Lot is damaged.
 for ow in words:
  if not re.match(r"^(?:Own|On'ne|Owu)",ow[4],re.I):continue
  left=[w for w in words if w[0]<ow[0] and abs(w[3]-ow[3])<7 and w[0]<width*.35]
  if not left:continue
  first=min(left,key=lambda w:w[0])
  if first[0]<width*.27 and not any(k=='lot' and abs(b-first[3])<8 for b,k,w in anchors):anchors.append((first[3],'lot',first))
 anchors.sort()
 for j,(bottom,kind,anchor) in enumerate(anchors):
  stop=anchors[j+1][0]-4 if j+1<len(anchors) else page.rect.height*.9
  row=sorted([w for w in words if abs(w[3]-bottom)<4 and w[0]>=anchor[0]-2],key=lambda w:w[0])
  txt=' '.join(w[4] for w in row)
  if kind=='lot':
   # Preserve half-lots and direction suffixes. Never silently collapse them.
   m=re.match(r'\S+?[:!.,]?\s+([0-9IlOt]+(?:\s+1/2)?(?:\s*[EWNS])?)\b',txt,re.I)
   raw=m.group(1) if m else '';base=raw.replace('1/2','.5').replace(' ','')
   lot=base.translate(str.maketrans({'I':'1','l':'1','O':'0','t':'1'})) if base else None
   events.append(dict(pdf_page=pno,heading=txt,lot_candidate=lot));continue
  match=re.match(r'(?:Site|Sile|Sit[e€c]|Sits|Sir[e€])\s*([0-9IlOt]+(?: [1Il])?)(?=\s|$)',txt,re.I)
  raw=match.group(1).strip() if match else '';site=identifier(raw.replace(' ',''))
  name=re.split(r'\b(?:Cause|Age|Birth|Death|Burial|Died|Ded|TS|No stone|Stone)\b',txt[match.end():] if match else '',maxsplit=1,flags=re.I)[0].strip(' :')
  segment=[w for w in words if bottom-4<=w[3]<stop]
  # Group physical lines by word bottom; do not use PDF block reading order.
  grouped=[]
  for w in sorted(segment,key=lambda w:w[3]):
   if not grouped or abs(w[3]-grouped[-1][0])>3.4:grouped.append([w[3],[w]])
   else:grouped[-1][1].append(w)
  rawlines=[' '.join(w[4] for w in sorted(g[1],key=lambda w:w[0])) for g in grouped]
  records.append(dict(pdf_page=pno,lot=lot,site=site,site_raw=raw,name_raw=name,raw_lines=rawlines,bbox=[0,round(anchor[1],2),round(width,2),round(stop,2)]))
records=[r for r in records if r['pdf_page'] in SAMPLE]
def split_lot(value):
 """Return base lot and division without collapsing half-lots or guessing bad OCR."""
 if value is None:return None,''
 text=str(value).strip().upper()
 text=re.sub(r'\s+1/2', '.5', text)
 text=re.sub(r'\s+', '', text)
 match=re.fullmatch(r'(\d+(?:\.5)?)([NSEW]?)', text)
 if not match:return None,''
 return match.group(1),match.group(2)
for r in records:
 r['source_lot_candidate']=r['lot']
 r['lot'],r['lot_division']=split_lot(r['lot'])
 r['gis_lot_key']='A-'+r['lot'] if r['lot'] else ''
def parse_date_token(raw):
 """A candidate interpretation, never a verified historical correction."""
 token=raw.strip();fixed=token.translate(str.maketrans({'I':'1','l':'1','O':'0','o':'0'}))
 char_repair=token!=fixed
 method='literal'
 parts=None;precision=None
 if re.fullmatch(r'\d{4}/\d{2}/\d{2}',fixed):parts=fixed.split('/');precision='day'
 elif re.fullmatch(r'\d{4}',fixed):parts=[fixed];precision='year'
 elif re.fullmatch(r'\d{4}/\d{2}',fixed):parts=fixed.split('/');precision='month'
 elif re.fullmatch(r'\d{8}',fixed):parts=[fixed[:4],fixed[4:6],fixed[6:]];precision='day';method='compact_yyyymmdd'
 else:
  m=re.fullmatch(r'(\d{4})[/1](\d{2})[/1](\d{2})',fixed)
  if m:parts=list(m.groups());precision='day';method='separator_1_to_slash'
 if parts is None:return {'raw':raw,'value':'','precision':None,'method':'unparsed','needs_review':True}
 if char_repair:method+=';numeric_character_repair'
 try:
  nums=list(map(int,parts))
  if not 1<=nums[0]<=9999:raise ValueError('year')
  datetime.date(nums[0],nums[1] if len(nums)>1 else 1,nums[2] if len(nums)>2 else 1)
 except ValueError:return {'raw':raw,'value':'','precision':precision,'method':method,'needs_review':True,'error':'invalid_calendar_date'}
 value='-'.join([f'{nums[0]:04}']+[f'{n:02}' for n in nums[1:]])
 return {'raw':raw,'value':value,'precision':precision,'method':method,'needs_review':method!='literal'}

def extract_date_candidates(text):
 fields={'Birthday':[],'Death Day':[],'Burial':[]}
 labels={'birth':'Birthday','death':'Death Day','burial':'Burial','bwial':'Burial'}
 pattern=r'(?<![A-Za-z])(?P<label>Birth|Death|Burial|Bwial)\s*[:;.,]?\s*(?P<raw>[0-9IlOo]+(?:/[0-9IlOo]+){0,2})(?![A-Za-z0-9/])'
 for match in re.finditer(pattern,text,re.I):
  entry=parse_date_token(match['raw']);entry['label_raw']=match['label'];entry['text_span']=list(match.span())
  if match['label'].lower()=='bwial':entry['needs_review']=True;entry['method']+=';label_bwial'
  fields[labels[match['label'].lower()]].append(entry)
 values={};diagnostics={}
 for field,items in fields.items():
  candidates={x['value'] for x in items if x['value']}
  unparsed=any(not x['value'] for x in items)
  chosen=next(iter(candidates)) if len(candidates)==1 and not unparsed else ''
  status='missing_label_or_token' if not items else 'multiple_or_unparsed_assertions' if not chosen else 'repaired_candidate' if any(x['needs_review'] for x in items) else 'literal_candidate'
  values[field]=chosen;diagnostics[field]={'status':status,'assertions':items}
 return values,diagnostics

for i,r in enumerate(records,1):
 r['candidate_id']=f'A-{i:05}';r['raw_text']='\n'.join(r.pop('raw_lines'))
 values,diagnostics=extract_date_candidates(r['raw_text'])
 r.update(values);r['date_diagnostics']=diagnostics
s=openpyxl.load_workbook(xlsx,data_only=True).active;headers=[c.value for c in s[1]];manual=[];plat=lot=None
for row in s.iter_rows(min_row=2):
 vals=[c.value for c in row];d=dict(zip(headers,vals))
 if vals[0] is not None:plat=vals[0]
 if vals[1] is not None:lot=vals[1]
 d.update(excel_row=row[0].row,plat=plat,lot=str(int(lot)) if isinstance(lot,(int,float)) and int(lot)==lot else str(lot),site=str(int(vals[2])) if isinstance(vals[2],(int,float)) and int(vals[2])==vals[2] else str(vals[2] or ''))
 manual.append(d)
def date(v):
 if v is None or v=='':return ''
 if isinstance(v,(datetime.datetime,datetime.date)):return v.strftime('%Y-%m-%d')
 if isinstance(v,(int,float)):return str(int(v))
 for fmt in ['%m/%d/%Y','%Y/%m/%d']:
  try:return datetime.datetime.strptime(v,fmt).strftime('%Y-%m-%d')
  except ValueError:pass
 return str(v)
comp=[];matched=set();associations=[]
for r in records:
 candidates=[m for m in manual if m['plat']=='A' and m['lot']==r['lot'] and m['site']==r['site']]
 def score(m):
  name=' '.join(str(m[k] or '') for k in ['First Name/Initial','Middle Name/Initial','Last Name']);return difflib.SequenceMatcher(None,norm(r['name_raw']),norm(name)).ratio()
 ranked=sorted(candidates,key=score,reverse=True);best=ranked[0] if ranked else None
 accepted=best is not None and score(best)>=.82 and (len(ranked)==1 or score(best)-score(ranked[1])>=.1)
 status='candidate_link_unverified' if accepted else 'ambiguous_or_unmatched'
 associations.append(dict(candidate_id=r['candidate_id'],pdf_page=r['pdf_page'],lot=r['lot'],site=r['site'],name_raw=r['name_raw'],source_lot_candidate=r['source_lot_candidate'],lot_division=r['lot_division'],gis_lot_key=r['gis_lot_key'],excel_row=best['excel_row'] if accepted else '',name_similarity=round(score(best),3) if best else '',status=status))
 if accepted and best['excel_row'] in matched:
  associations[-1]['status']='duplicate_candidate_link';associations[-1]['excel_row']='';continue
 if not accepted:continue
 matched.add(best['excel_row'])
 for field in ['Birthday','Death Day','Burial']:
  a=date(best[field]);b=date(r[field]);invalid_ocr=bool(not b and any(x.get('error')=='invalid_calendar_date' for x in r['date_diagnostics'][field]['assertions']))
  state='invalid_ocr_date' if invalid_ocr else 'both_blank' if not a and not b else 'agree' if a==b else 'ocr_missing_or_unparsed' if not b else 'workbook_blank' if not a else 'different'
  comp.append(dict(candidate_id=r['candidate_id'],pdf_page=r['pdf_page'],excel_row=best['excel_row'],lot=r['lot'],site=r['site'],name_raw=r['name_raw'],field=field,workbook_value=a,ocr_value=b,result=state))
def write(name,rows):
 with (out/name).open('w',newline='',encoding='utf-8-sig') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
write('record_links.csv',associations);write('date_comparison.csv',comp)
write('unlinked_workbook_rows.csv',[dict(excel_row=m['excel_row'],lot=m['lot'],site=m['site'],name=' '.join(str(m[k] or '') for k in ['First Name/Initial','Middle Name/Initial','Last Name'])) for m in manual if m['excel_row'] not in matched])
(out/'parsed_records.json').write_text(json.dumps(records,indent=2),encoding='utf-8')
(out/'lot_headings.json').write_text(json.dumps(events,indent=2),encoding='utf-8')
summary=dict(parser_version='4.0-date-candidates',pdf_page_range=[min(SAMPLE),max(SAMPLE)],candidate_records=len(records),candidate_links=sum(a['status']=='candidate_link_unverified' for a in associations),unlinked_workbook_rows=len(manual)-len(matched),duplicate_candidate_links=sum(a['status']=='duplicate_candidate_link' for a in associations),unmatched_or_ambiguous=sum(a['status']=='ambiguous_or_unmatched' for a in associations),date_results=dict(collections.Counter(c['result'] for c in comp)),workbook_records=len(manual),source_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [pdf,xlsx]},limitations=['All associations are algorithmic and unverified','Workbook agreement is not accuracy against the scan','Names used in candidate linking cannot independently measure name accuracy','Only three date fields compared; all 15 fields not yet implemented','Recognized numeric date repairs are unverified candidates with original tokens retained','Full Plat A baseline, PDF pages 9-192; no held-out evaluation yet','No recall metric: omitted PDF entries require independent enumeration','Directional division stored separately; base lot used for linkage; half-lots remain distinct'])
(out/'summary.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary,indent=2))

write('date_review_queue.csv',[c for c in comp if c['result'] not in ['agree','both_blank']])
division_rows=[dict(candidate_id=r['candidate_id'],pdf_page=r['pdf_page'],source_lot_candidate=r['source_lot_candidate'],lot=r['lot'],lot_division=r['lot_division'],gis_lot_key=r['gis_lot_key'],site=r['site'],name_raw=r['name_raw']) for r in records if r['lot_division']]
if division_rows:write('lot_divisions.csv',division_rows)
page_audit=[]
for pn in SAMPLE:
 rr=[r for r in records if r['pdf_page']==pn];aa=[a for a in associations if a['pdf_page']==pn]
 page_audit.append(dict(pdf_page=pn,candidates=len(rr),provisional_links=sum(a['status']=='candidate_link_unverified' for a in aa),unknown_lot=sum(not r['lot'] for r in rr),unknown_site=sum(not r['site'] for r in rr),review_status='unreviewed'))
write('page_coverage.csv',page_audit)

date_audit=[]
for r in records:
 for field,info in r['date_diagnostics'].items():
  for assertion in info['assertions']:
   date_audit.append(dict(candidate_id=r['candidate_id'],pdf_page=r['pdf_page'],name_raw=r['name_raw'],field=field,raw_token=assertion['raw'],proposed_value=assertion['value'],method=assertion['method'],needs_review=assertion['needs_review'],status=info['status']))
if date_audit:write('date_candidate_audit.csv',date_audit)
