"""Parse the complete fresh Plat A OCR collection and compare separate candidates with reviewed working data.
Usage: python cemetery_parse_plat_a.py OCR_COLLECTION WORKING_DIR CURRENT_MATCH_DIR NEW_OUTPUT_DIR
Standard library only. Writes separate candidates/reports; never applies links or edits inputs.
"""
import argparse, collections, csv, datetime, difflib, hashlib, json, re, zipfile
from pathlib import Path


def load(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def identifier(value):
    if value is None:return ''
    if isinstance(value,(int,float)) and int(value)==value:return str(int(value))
    return str(value).strip()
def name_norm(value):
    text=re.split(r'\b(?:Dath|Deathi|Dealh|ASe|Agc|Age|Birth|Burial|Bunal|Death|Bwial|Died|Ded|Cause|TS|IB)\s*[:;]',str(value or ''),maxsplit=1,flags=re.I)[0]
    # Source annotations are not part of a person's comparison name. Raw names stay intact.
    text=re.split(r'(?<![A-Za-z])(?:No stone|Stone dates unreadable|Stone down)\b',text,maxsplit=1,flags=re.I)[0]
    text=re.sub(r'^(?:(?:Dr|Mrs|Mr|Miss|Rev|Capt|Col)\.?\s+)+','',text,flags=re.I)
    return re.sub('[^a-z0-9]','',text.lower())
def compare_text(value):return re.sub(r'\s+',' ',str(value or '')).strip().lower()
def write_csv(path,rows,columns):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=columns);writer.writeheader();writer.writerows(rows)
def save(path,value):path.write_text(json.dumps(value,indent=2,ensure_ascii=False),encoding='utf-8')


LABELS=re.compile(r'\b(Birth|Buth|Death|Burial|Cause|Died|Age|TS|IB|CR)(?:\s*[:;]|(?<=Age)(?=\s+[0-9Il|]))',re.I)
SITE_START=re.compile(r'^Site(?=\s|[0-9OIlQ!?$&\]’])',re.I)
LOT_START=re.compile(r'^[;:.,]?\s*(?:Lot|Let)(?=\s|[:!.;])\s*[:!.;]?\s*',re.I)
DATE_FIELDS={'birth':'Birthday','buth':'Birthday','death':'Death Day','burial':'Burial'}


def tsv_lines(path,dpi):
    grouped={}
    with path.open(encoding='utf-8-sig',newline='') as f:
        for row in csv.DictReader(f,delimiter='\t',quoting=csv.QUOTE_NONE):
            if row['level']!='5' or not row['text'].strip():continue
            key=tuple(row[k] for k in ['page_num','block_num','par_num','line_num'])
            x,y,w,h=[int(row[k])*72/dpi for k in ['left','top','width','height']]
            grouped.setdefault(key,[]).append(dict(text=row['text'],bbox=[x,y,x+w,y+h],confidence=float(row['conf'])))
    lines=[]
    for words in grouped.values():
        lines.append(dict(text=' '.join(w['text'] for w in words),words=words,
                          bbox=[min(w['bbox'][0] for w in words),min(w['bbox'][1] for w in words),max(w['bbox'][2] for w in words),max(w['bbox'][3] for w in words)]))
    return lines


REVIEWED_HEADINGS={
    (14,'Lot: {4 Owner: William Beverly Purchased: 1867/07/09'):'14',
    (90,'Lot: 222) Owner: J.W. Bauckman Purchased: 1887/05/13'):'222',
    (171,'Lot: 422) Owner: John Benjamin Purchased: 1877/07/31'):'422',
    (65,'Lot: 1854 Owner: Geo. K. Fox Purchased: 1884/07/15'):'154',
    (46,'Lot: 108 E Owner: P.H. Carr Purchased: 1908/10/17'):'105',
    (54,'Lot: 1278S Owner: J.H. Rose Purchased: 1885/06/30'):'127',
    (63,'Lot: 1498S Owner: A.J. Cooper Purchased: 1887/01/04'):'149',
}

# Only these exact damaged anchor lines have been checked against the source scan.
# Their raw text and TSV words remain untouched in the exported source evidence.
REVIEWED_SITE_LINES={
    (20,"'  $tte 5 Janet K. Harrison Lynn Age: 75 years"):
        ('Site 5 Janet K. Harrison Lynn Age: 75 years',1),
    (78,'Stte 1 Nancy A. Mathers Death: 1917/03/31 Age: 86 years'):
        ('Site 1 Nancy A. Mathers Death: 1917/03/31 Age: 86 years',0),
}

# Source-checked site observations keyed by exact page and original anchor text.
REVIEWED_SITES={(12, 'Site 1] Sarah Edwards Harrison IX Age: 87 years'): {'site': '11',
                                                           'original_site_raw': '1]',
                                                           'parser_line': 'Site 11 Sarah Edwards Harrison IX Age: 87 '
                                                                          'years'},
 (17, 'Site Henry T. Harrison Death: 1881 TS: Memorial, died age 85'): {'site': None,
                                                                        'original_site_raw': None,
                                                                        'parser_line': None},
 (20, 'Site $ Joseph Burton Carr Cause: Acute cardiac Dilation Age: 61 years'): {'site': '5',
                                                                                 'original_site_raw': '$',
                                                                                 'parser_line': 'Site 5 Joseph Burton '
                                                                                                'Carr Cause: Acute '
                                                                                                'cardiac Dilation Age: '
                                                                                                '61 years'},
 (21, 'Site Charles Prescott Manning'): {'site': None, 'original_site_raw': None, 'parser_line': None},
 (21, 'Site Claude M. Manning Birth: 1869 Death: 1916'): {'site': None, 'original_site_raw': None, 'parser_line': None},
 (21, 'Site Walter S. Manning TS: Child of J.H. & Catherine E. Manning'): {'site': None,
                                                                           'original_site_raw': None,
                                                                           'parser_line': None},
 (21, 'Site Florence Manning TS: Child of J.H. & Catherine E. Manning'): {'site': None,
                                                                          'original_site_raw': None,
                                                                          'parser_line': None},
 (21, 'Site India Manning TS: Child of J.H. & Catherine E. Manning'): {'site': None,
                                                                       'original_site_raw': None,
                                                                       'parser_line': None},
 (21, 'Site Harry D. Manning TS: Child of J.H. & Catherine E. Manning'): {'site': None,
                                                                          'original_site_raw': None,
                                                                          'parser_line': None},
 (23, 'Site 1! Robert McGregar Lowry Died: Leesburg, VA Age: 50 years'): {'site': '11',
                                                                          'original_site_raw': '1!',
                                                                          'parser_line': 'Site 11 Robert McGregar '
                                                                                         'Lowry Died: Leesburg, VA '
                                                                                         'Age: 50 years'},
 (25, 'Site OQ Henry Hauser Age: 78 years'): {'site': '0',
                                              'original_site_raw': 'OQ',
                                              'parser_line': 'Site 0 Henry Hauser Age: 78 years'},
 (26, 'Site Roberta Mott Chapin _ Birth: 1854/03/06 Death: No date'): {'site': None,
                                                                       'original_site_raw': None,
                                                                       'parser_line': None},
 (28, 'Site 1] Rev. Carter Page Cause: Brights Disease Age: 67 years'): {'site': '11',
                                                                         'original_site_raw': '1]',
                                                                         'parser_line': 'Site 11 Rev. Carter Page '
                                                                                        'Cause: Brights Disease Age: '
                                                                                        '67 years'},
 (29, 'Site? James Rose Age: 63 years'): {'site': '9',
                                          'original_site_raw': '?',
                                          'parser_line': 'Site 9 James Rose Age: 63 years'},
 (31, 'Site S$ Benjamin D. Rathie Birth: 1813/11/05 Death: 1859/04/08'): {'site': '5',
                                                                          'original_site_raw': None,
                                                                          'parser_line': 'Site 5 Benjamin D. Rathie '
                                                                                         'Birth: 1813/11/05 Death: '
                                                                                         '1859/04/08'},
 (33, 'Site Lucy Emily P? TS: Daughter of R.L. & MLE. P?'): {'site': None,
                                                             'original_site_raw': None,
                                                             'parser_line': None},
 (37, 'Site 1] Catharine F. Smallwood No stone Age: 67 years'): {'site': '11',
                                                                 'original_site_raw': '1]',
                                                                 'parser_line': 'Site 11 Catharine F. Smallwood No '
                                                                                'stone Age: 67 years'},
 (37, 'Site 3_ Thos. Wood Death: 1902/08/14 Burial: 1902/08/16'): {'site': '3',
                                                                   'original_site_raw': None,
                                                                   'parser_line': 'Site 3 Thos. Wood Death: 1902/08/14 '
                                                                                  'Burial: 1902/08/16'},
 (37, 'Site] Child of J. D. Smith Death: 1903/09/23 Burial: 1903/09/28'): {'site': '1',
                                                                           'original_site_raw': ']',
                                                                           'parser_line': 'Site 1 Child of J. D. Smith '
                                                                                          'Death: 1903/09/23 Burial: '
                                                                                          '1903/09/28'},
 (39, 'Site 1] Edward T. Elliott Age: 84 years'): {'site': '11',
                                                   'original_site_raw': '1]',
                                                   'parser_line': 'Site 11 Edward T. Elliott Age: 84 years'},
 (40, 'Site 3| Margaret Hammerly TS: Wite of J.W. Hammerly'): {'site': '3',
                                                               'original_site_raw': '3|',
                                                               'parser_line': 'Site 3 Margaret Hammerly TS: Wite of '
                                                                              'J.W. Hammerly'},
 (40, 'Site William Grayson Orr TS: Son of John M. & Orra L. Orr'): {'site': None,
                                                                     'original_site_raw': None,
                                                                     'parser_line': None},
 (40, 'Site Sally Moore Orr TS: Daughter of John M. & Orra L. Orr'): {'site': None,
                                                                      'original_site_raw': None,
                                                                      'parser_line': None},
 (40, 'Site Preston Orr TS: Son of John M. & Orra V. Orr'): {'site': None,
                                                             'original_site_raw': None,
                                                             'parser_line': None},
 (40, 'Site Orra Lee Orr'): {'site': None, 'original_site_raw': None, 'parser_line': None},
 (42, 'Site 12Ethel S$. Balderson Cause: Pneumonia Age: 38 years'): {'site': '12',
                                                                     'original_site_raw': None,
                                                                     'parser_line': 'Site 12 Ethel S$. Balderson '
                                                                                    'Cause: Pneumonia Age: 38 years'},
 (48, 'Site 3) Mary A. McFarland Age: 82 years'): {'site': '3',
                                                   'original_site_raw': None,
                                                   'parser_line': 'Site 3 Mary A. McFarland Age: 82 years'},
 (48, 'SiteQ Lulu May Thnft Death: 1918/10/10 Age: 31 years'): {'site': '0',
                                                                'original_site_raw': 'Q',
                                                                'parser_line': 'Site 0 Lulu May Thnft Death: '
                                                                               '1918/10/10 Age: 31 years'},
 (54, 'Site Child of Shiner Death: 1878/08/09'): {'site': None, 'original_site_raw': None, 'parser_line': None},
 (55, 'Site Mrs. Penn Davis Death: 1894 No stone'): {'site': None, 'original_site_raw': None, 'parser_line': None},
 (57, 'Site 3_ Lucy Waring McCabe'): {'site': '3',
                                      'original_site_raw': None,
                                      'parser_line': 'Site 3 Lucy Waring McCabe'},
 (59, 'Site HH. Rhodes Death: 1861/03 No stone'): {'site': None, 'original_site_raw': None, 'parser_line': None},
 (60, 'Site Mary E. Wright Birth: 1859/01/06 Death: 1865/07/12'): {'site': None,
                                                                   'original_site_raw': None,
                                                                   'parser_line': None},
 (60, 'Site John A. Wright . Birth: 1862/12/06 Death: 1863/04/02'): {'site': None,
                                                                     'original_site_raw': None,
                                                                     'parser_line': None},
 (60, 'Site Ona L. Wright Birth: 1866/01/19 Death: 1868/08/22'): {'site': None,
                                                                  'original_site_raw': None,
                                                                  'parser_line': None},
 (62, 'Site John S. Elimore Birth: 1863/04/21 Death: 1865/10/14'): {'site': None,
                                                                    'original_site_raw': None,
                                                                    'parser_line': None},
 (62, 'Site Adelaide V.Ellmore Birth: 1865/10/15 Death: 1865/10/16'): {'site': None,
                                                                       'original_site_raw': None,
                                                                       'parser_line': None},
 (63, 'Site 1] George C. Donohoe Age: 79 years'): {'site': '11',
                                                   'original_site_raw': '1]',
                                                   'parser_line': 'Site 11 George C. Donohoe Age: 79 years'},
 (75, 'Site Mary J. Ault No stone Age: 53 years'): {'site': '0',
                                                    'original_site_raw': None,
                                                    'parser_line': 'Site 0 Mary J. Ault No stone Age: 53 years'},
 (77, 'Site § Georgia Lee Darrell Age: 71 years'): {'site': '5',
                                                    'original_site_raw': None,
                                                    'parser_line': 'Site 5 Georgia Lee Darrell Age: 71 years'},
 (77, 'Site Ada Ahalt Birth: 1873/09/05 Death: 1873/10/08'): {'site': None,
                                                              'original_site_raw': None,
                                                              'parser_line': None},
 (82, 'Site 3| William D. Drish Death: 1866/07/22 Age: 73 years'): {'site': '3',
                                                                    'original_site_raw': '3|',
                                                                    'parser_line': 'Site 3 William D. Drish Death: '
                                                                                   '1866/07/22 Age: 73 years'},
 (82, 'Site 1! Harriet Brown Burke TS: Wife of Robert G. Burke Age: 66 years'): {'site': '11',
                                                                                 'original_site_raw': '1!',
                                                                                 'parser_line': 'Site 11 Harriet Brown '
                                                                                                'Burke TS: Wife of '
                                                                                                'Robert G. Burke Age: '
                                                                                                '66 years'},
 (82, 'Site 3_ Edwin Drish Birth: 1833/04/19 Death: 1864/08/21'): {'site': '3',
                                                                   'original_site_raw': None,
                                                                   'parser_line': 'Site 3 Edwin Drish Birth: '
                                                                                  '1833/04/19 Death: 1864/08/21'},
 (83, 'Site 1] Everett Saunders Birth: 1787/01/13 Death: 1868/08/20'): {'site': '1',
                                                                        'original_site_raw': '1]',
                                                                        'parser_line': 'Site 1 Everett Saunders Birth: '
                                                                                       '1787/01/13 Death: 1868/08/20'},
 (87, 'Site 1] Mrs. Wilhelmina Margaret Divine Age: 60 years'): {'site': '1',
                                                                 'original_site_raw': '1]',
                                                                 'parser_line': 'Site 1 Mrs. Wilhelmina Margaret '
                                                                                'Divine Age: 60 years'},
 (90, 'SiteQ Gertie V. Cole No stone Age: 24 years'): {'site': '0',
                                                       'original_site_raw': 'Q',
                                                       'parser_line': 'Site 0 Gertie V. Cole No stone Age: 24 years'},
 (96, 'Site Abner Craven Trundle Birth: 1832/12/21 Death: 1888/01/31'): {'site': None,
                                                                         'original_site_raw': None,
                                                                         'parser_line': None},
 (97, 'Site 1! Bertha A. Trundle Age: 83 years'): {'site': '11',
                                                   'original_site_raw': '1!',
                                                   'parser_line': 'Site 11 Bertha A. Trundle Age: 83 years'},
 (97, 'Site 1] Raymond Arthur Castle Died: L.C.H. Leesburg, VA = Age: 68 years'): {'site': '11',
                                                                                   'original_site_raw': '1]',
                                                                                   'parser_line': 'Site 11 Raymond '
                                                                                                  'Arthur Castle Died: '
                                                                                                  'L.C.H. Leesburg, VA '
                                                                                                  '= Age: 68 years'},
 (100, 'Site 1] Mrs. Margaret Page Hutchison Age: 46 years'): {'site': '11',
                                                               'original_site_raw': '1]',
                                                               'parser_line': 'Site 11 Mrs. Margaret Page Hutchison '
                                                                              'Age: 46 years'},
 (101, 'Site OQ Mrs. Virginia B. Titus Age: 55 years'): {'site': '0',
                                                         'original_site_raw': 'OQ',
                                                         'parser_line': 'Site 0 Mrs. Virginia B. Titus Age: 55 years'},
 (110, 'Site 1] Mary Everhart No stone Age: 88 years'): {'site': '1',
                                                         'original_site_raw': '1]',
                                                         'parser_line': 'Site 1 Mary Everhart No stone Age: 88 years'},
 (112, 'SiteQ A.V. Thomas Death: 1921/0126 Age: 84 years'): {'site': '0',
                                                             'original_site_raw': 'Q',
                                                             'parser_line': 'Site 0 A.V. Thomas Death: 1921/0126 Age: '
                                                                            '84 years'},
 (115, 'Site ]1 Joseph Archibald Carr Age: 65 years'): {'site': '11',
                                                        'original_site_raw': ']1',
                                                        'parser_line': 'Site 11 Joseph Archibald Carr Age: 65 years'},
 (116, 'Site 12John R. White Age: 67 years'): {'site': '12',
                                               'original_site_raw': None,
                                               'parser_line': 'Site 12 John R. White Age: 67 years'},
 (121, 'SiteQ C. W. Fletcher Cause: Heart Failure Age: 77 years'): {'site': '0',
                                                                    'original_site_raw': 'Q',
                                                                    'parser_line': 'Site 0 C. W. Fletcher Cause: Heart '
                                                                                   'Failure Age: 77 years'},
 (127, 'Site Henry Fairfax TS: Son of Jonathan & Sarah Fairfax'): {'site': None,
                                                                   'original_site_raw': None,
                                                                   'parser_line': None},
 (127, 'Site Elizabeth Fairfax Birth: 1792/03/15 Death: 1847/11/06'): {'site': None,
                                                                       'original_site_raw': None,
                                                                       'parser_line': None},
 (128, 'Site S Mary E. Abbott Age: 70 years'): {'site': '5',
                                                'original_site_raw': None,
                                                'parser_line': 'Site 5 Mary E. Abbott Age: 70 years'},
 (128, 'Site’7 Mayme Reardon Age: 71 years'): {'site': '7',
                                               'original_site_raw': '’7',
                                               'parser_line': 'Site 7 Mayme Reardon Age: 71 years'},
 (132, 'Site Lewis Graves Death: No dates Burial: 1902/04/14'): {'site': '0',
                                                                 'original_site_raw': None,
                                                                 'parser_line': 'Site 0 Lewis Graves Death: No dates '
                                                                                'Burial: 1902/04/14'},
 (135, 'Site$ Volney Wiley TS: Age 18 years 11 months Age: 18 years'): {'site': '8',
                                                                        'original_site_raw': '$',
                                                                        'parser_line': 'Site 8 Volney Wiley TS: Age 18 '
                                                                                       'years 11 months Age: 18 years'},
 (136, 'Site& Mary E. J. Davis Age: 73 years'): {'site': '8',
                                                 'original_site_raw': '&',
                                                 'parser_line': 'Site 8 Mary E. J. Davis Age: 73 years'},
 (138, 'Site § John M. Moran Age: 31 years'): {'site': '5',
                                               'original_site_raw': None,
                                               'parser_line': 'Site 5 John M. Moran Age: 31 years'},
 (141, 'Site 3| Mrs. Mary R. Stanton'): {'site': '3',
                                         'original_site_raw': '3|',
                                         'parser_line': 'Site 3 Mrs. Mary R. Stanton'},
 (141, 'Site 1] John Ruby Tillett Age: 75 years'): {'site': '11',
                                                    'original_site_raw': '1]',
                                                    'parser_line': 'Site 11 John Ruby Tillett Age: 75 years'},
 (144, 'Site § Douglas Davis Fairfax Birth: 1913/05/17 Death: 1994/01/21'): {'site': '5',
                                                                             'original_site_raw': None,
                                                                             'parser_line': 'Site 5 Douglas Davis '
                                                                                            'Fairfax Birth: 1913/05/17 '
                                                                                            'Death: 1994/01/21'},
 (145, 'Site Charles C. Spears Birth: 1836/12/07 Death: 1862/09/02'): {'site': None,
                                                                       'original_site_raw': None,
                                                                       'parser_line': None},
 (145, 'Site Lt. William Thomas Turner Death: 1864/01/11'): {'site': None,
                                                             'original_site_raw': None,
                                                             'parser_line': None},
 (146, 'Site 3| Mary Moffett No stone Age: 83 years'): {'site': '3',
                                                        'original_site_raw': '3|',
                                                        'parser_line': 'Site 3 Mary Moffett No stone Age: 83 years'},
 (150, 'Site 1! George N. Dulin Age: 49 years'): {'site': '11',
                                                  'original_site_raw': '1!',
                                                  'parser_line': 'Site 11 George N. Dulin Age: 49 years'},
 (159, 'SiteQ Mary V. Lane No stone Age: 72 years'): {'site': '0',
                                                      'original_site_raw': 'Q',
                                                      'parser_line': 'Site 0 Mary V. Lane No stone Age: 72 years'},
 (159, 'Site 3| Charles Binns Tebbs Age: 46 years'): {'site': '3',
                                                      'original_site_raw': '3|',
                                                      'parser_line': 'Site 3 Charles Binns Tebbs Age: 46 years'},
 (160, 'Site 1] Margaret Ann Jackson Age: 82 years'): {'site': '11',
                                                       'original_site_raw': '1]',
                                                       'parser_line': 'Site 11 Margaret Ann Jackson Age: 82 years'},
 (164, 'SiteQ Mrs. Bettie Jane Hawling Age: 59 years'): {'site': '0',
                                                         'original_site_raw': 'Q',
                                                         'parser_line': 'Site 0 Mrs. Bettie Jane Hawling Age: 59 '
                                                                        'years'},
 (167, 'Site Margaret Dallas Bowie Birth: 1851/01/19 Death: 1851/06/24'): {'site': None,
                                                                           'original_site_raw': None,
                                                                           'parser_line': None},
 (169, 'Site 3_ Mary Amelia Harper — TS: Wife of Robert Harper'): {'site': '3',
                                                                   'original_site_raw': None,
                                                                   'parser_line': 'Site 3 Mary Amelia Harper — TS: '
                                                                                  'Wife of Robert Harper'},
 (171, 'Site OQ Clarence J. Myers Cause: Membranous Croup Age: 14 months'): {'site': '0',
                                                                             'original_site_raw': 'OQ',
                                                                             'parser_line': 'Site 0 Clarence J. Myers '
                                                                                            'Cause: Membranous Croup '
                                                                                            'Age: 14 months'},
 (171, 'Site Florence M. Curry Birth: 1865 Death: 1891'): {'site': None,
                                                           'original_site_raw': None,
                                                           'parser_line': None},
 (173, 'Site 10Emest Rollins No stone'): {'site': '10',
                                          'original_site_raw': None,
                                          'parser_line': 'Site 10 Emest Rollins No stone'},
 (173, 'SiteQ Nellie M. Rollins Cause: Cholera Age: 6 months'): {'site': '0',
                                                                 'original_site_raw': 'Q',
                                                                 'parser_line': 'Site 0 Nellie M. Rollins Cause: '
                                                                                'Cholera Age: 6 months'},
 (175, 'SiteQ Mrs. Margaret Benjamin Burial 1905/02/19 No stone'): {'site': '0',
                                                                    'original_site_raw': 'Q',
                                                                    'parser_line': 'Site 0 Mrs. Margaret Benjamin '
                                                                                   'Burial 1905/02/19 No stone'},
 (176, 'Site 1] Susan A. Lynn Age: 84 years'): {'site': '11',
                                                'original_site_raw': '1]',
                                                'parser_line': 'Site 11 Susan A. Lynn Age: 84 years'},
 (176, 'Site Arabella F. McIntosh Head'): {'site': None, 'original_site_raw': None, 'parser_line': None},
 (176, 'Site James A. Frasier Age: 69 years'): {'site': '0',
                                                'original_site_raw': None,
                                                'parser_line': 'Site 0 James A. Frasier Age: 69 years'},
 (179, 'Site John Carr Birth: 1684 Death: 1794'): {'site': None, 'original_site_raw': None, 'parser_line': None},
 (181, 'Site] Mr. Chisman No stone'): {'site': '1',
                                       'original_site_raw': ']',
                                       'parser_line': 'Site 1 Mr. Chisman No stone'},
 (182, 'Site J. Morris Wampler Death: 1863/08/17'): {'site': None, 'original_site_raw': None, 'parser_line': None},
 (182, 'Site Elizabeth Wells Wampler'): {'site': None, 'original_site_raw': None, 'parser_line': None},
 (186, 'Site $ Henrietta Williams Madden'): {'site': '5',
                                             'original_site_raw': '$',
                                             'parser_line': 'Site 5 Henrietta Williams Madden'},
 (191, 'Site § Marvin Nixon Stone dates unreadable'): {'site': '5',
                                                       'original_site_raw': None,
                                                       'parser_line': 'Site 5 Marvin Nixon Stone dates unreadable'}}

def lot_heading(text,page,index):
    rest=LOT_START.sub('',text,count=1)
    m=re.match(r'(\d+)(?:\s*([1Il]/2|½)|(?P<decimal>\.5))?\s*([NSEW]?)(?=\s|[.,]|$)',rest,re.I)
    lot=str(int(m[1]))+('.5' if m[2] or m['decimal'] else '') if m else None
    division=m[4].upper() if m else ''
    result=dict(pdf_page=page,heading_index=index,raw_text=text,lot_candidate=lot,lot_division=division)
    if (page,text) in REVIEWED_HEADINGS:
        result.update(lot_candidate=REVIEWED_HEADINGS[(page,text)],lot_division=division,
                      source_review=dict(status='heading_visually_checked',original_lot_candidate=lot,
                      source_pdf_sha256=SOURCE_REFERENCE['source_pdf_sha256'],pdf_page=page,
                      scope='This exact heading and entries until the next heading; includes page continuations.',
                      review_date='2026-11-06',reviewer='assistant',whole_records_validated=False))
    return result


def parse_date(value,label):
    m=re.match(r'([0-9IlOo]+(?:/[0-9IlOo]+){0,2})(?![A-Za-z0-9/])',value.strip())
    raw=m[1] if m else None
    if raw is None:return dict(raw=value,value=None,precision=None,status='no_numeric_date',label=label)
    repaired=raw.translate(str.maketrans({'I':'1','l':'1','O':'0','o':'0'}))
    if not re.fullmatch(r'\d{4}(?:/\d{2}){0,2}',repaired):
        return dict(raw=raw,value=None,precision=None,status='unparsed_date',label=label)
    parts=list(map(int,repaired.split('/')));precision=['year','month','day'][len(parts)-1]
    try:datetime.date(parts[0],parts[1] if len(parts)>1 else 1,parts[2] if len(parts)>2 else 1)
    except ValueError:return dict(raw=raw,value=None,precision=precision,status='invalid_calendar_date',label=label)
    normalized='-'.join([f'{parts[0]:04}']+[f'{p:02}' for p in parts[1:]])
    return dict(raw=raw,value=normalized,precision=precision,label=label,
                status='repaired_candidate' if repaired!=raw or label.lower()=='buth' else 'literal_candidate')


def finish_record(record,lot_keys):
    first=record['lines'][0]['text'];tail=SITE_START.sub('',first,count=1).lstrip()
    match=re.match(r'([0-9OIlQ!?$&|\]’]+)(?:\.)?(?=\s|$)\s*',tail)
    raw_site=match[1] if match else None;site=None;site_status='missing_site_token'
    if raw_site and raw_site.isdigit():site=str(int(raw_site));site_status='literal_candidate'
    elif raw_site=='|':site='1';site_status='repaired_candidate'
    elif raw_site and re.fullmatch(r'[0-9OIl]+',raw_site):
        site=str(int(raw_site.translate(str.maketrans({'O':'0','I':'1','l':'1'}))));site_status='repaired_candidate'
    elif raw_site:site_status='unparsed_site_token'
    name_part=tail[match.end():] if match else tail
    name_end=LABELS.search(name_part)
    end=name_end.start() if name_end else len(name_part)
    no_stone=re.search(r'\bNo stone\b',name_part,re.I)
    if no_stone:end=min(end,no_stone.start())
    name=name_part[:end].strip(' .|')
    flags=[]
    if site_status!='literal_candidate':flags.append('site:'+site_status)
    if not record['lot']:flags.append('lot:page_top_context_not_loaded')
    elif record['lot'] not in lot_keys:flags.append('lot:not_present_in_working_snapshot')
    if any(w['confidence']<60 for line in record['lines'] for w in line['words']):flags.append('low_confidence_tokens_present')
    if re.search(r'[§!\[\]{}0-9]',name):flags.append('name:suspicious_characters')
    assertions=[];notes=[]
    for number,line in enumerate(record['lines'],1):
        labels=list(LABELS.finditer(line['text']));note_context=False
        for i,label in enumerate(labels):
            key=label[1].lower();stop=labels[i+1].start() if i+1<len(labels) else len(line['text'])
            value=line['text'][label.end():stop].strip()
            value=re.split(r'\bNo stone\b|\bStone down\b',value,flags=re.I)[0].strip()
            if key in ['ts','ib','cr']:
                note_context=True;notes.append(line['text'][label.start():])
            assertions.append(dict(label=label[1],raw_value=value,line=number,pdf_page=line.get('pdf_page',record['pdf_page']),bbox=line['bbox'],scope='note' if note_context else 'primary'))
    fields={}
    for field in ['Birthday','Death Day','Burial']:
        items=[]
        for a in assertions:
            if DATE_FIELDS.get(a['label'].lower())==field:
                item=parse_date(a['raw_value'],a['label']);item.update(line=a['line'],pdf_page=a['pdf_page'],scope=a['scope']);items.append(item)
        primary_dates=[a for a in items if a['scope']=='primary']
        values={a['value'] for a in primary_dates if a['value']};bad=any(a['value'] is None for a in primary_dates)
        if any(a['scope']=='note' for a in items):flags.append(field+':note_date_assertions_present')
        value=next(iter(values)) if len(values)==1 and not bad else None
        fields[field]=dict(value=value,status='missing_primary_label' if not primary_dates else 'conflicting_or_unparsed' if value is None else 'repaired_candidate' if any(a['status']=='repaired_candidate' for a in items) else 'literal_candidate',assertions=items)
        if items and (value is None or fields[field]['status']=='repaired_candidate'):flags.append(field+':'+fields[field]['status'])
    birth,death,burial=[fields[f]['value'] for f in ['Birthday','Death Day','Burial']]
    if birth and death and len(birth)==len(death)==10 and birth>death:flags.append('dates:birth_after_death')
    if death and burial and len(death)==len(burial)==10:
        interval=(datetime.date.fromisoformat(burial)-datetime.date.fromisoformat(death)).days
        if interval<0:flags.append('dates:burial_before_death')
        elif interval>365:flags.append('dates:burial_more_than_one_year_after_death')
    for field,label in [('Cause of Death','cause'),('Place of Death','died')]:
        items=[a for a in assertions if a['label'].lower()==label and a['scope']=='primary'];values={a['raw_value'] for a in items}
        fields[field]=dict(value=next(iter(values)) if len(values)==1 else None,status='candidate_text' if len(values)==1 else 'missing_or_multiple',assertions=items)
    age_assertions=[]
    for a in assertions:
        if a['label'].lower()!='age':continue
        fixed=re.sub(r'^([Il|])(?=\s)', '1',a['raw_value'])
        m=re.match(r'(\d+)\s*(years?|months?|days?|hours?|minutes?)\b',fixed,re.I)
        age_assertions.append(dict(raw=a['raw_value'],age=int(m[1]) if m else None,unit=m[2].lower().rstrip('s')+'s' if m else None,scope=a['scope'],line=a['line'],pdf_page=a['pdf_page'],numeric_character_repair=fixed!=a['raw_value'],remainder=fixed[m.end():].strip() if m else fixed))
    primary={(a['age'],a['unit']) for a in age_assertions if a['scope']=='primary' and a['age'] is not None}
    all_ages={(a['age'],a['unit']) for a in age_assertions if a['age'] is not None}
    if any(a['numeric_character_repair'] for a in age_assertions):flags.append('age:numeric_character_repair')
    if len(all_ages)>1:flags.append('age:source_assertions_disagree')
    if any(a['remainder'] or a['age'] is None for a in age_assertions):flags.append('age:unparsed_or_composite')
    age,unit=next(iter(primary)) if len(primary)==1 else (None,None)
    for field,value in [('# Age',age),('Unit of time',unit)]:fields[field]=dict(value=value,status=('repaired_candidate' if any(a['numeric_character_repair'] and a['scope']=='primary' for a in age_assertions) else 'candidate') if value is not None else 'missing_or_multiple',assertions=age_assertions)
    fields['notes']=dict(value='\n'.join(dict.fromkeys(notes)) or None,status='partial_labeled_notes_only')
    for field in ['Last Name','First Name/Initial','Middle Name/Initial']:fields[field]=dict(value=None,status='not_implemented_full_name_preserved')
    fields['double check']=dict(value=None,status='internal_workflow_not_extracted')
    fields['Plat']=dict(value='A',status='configured_book_section')
    fields['Lot']=dict(value=record['lot'],status='unverified_heading_candidate' if record['lot'] else 'page_top_context_not_loaded')
    fields['Site']=dict(value=site,status=site_status,raw=raw_site)
    record.update(site=site,site_raw=raw_site,name_raw=name,fields=fields,assertions=assertions,review_flags=flags,
                  raw_text='\n'.join(line['text'] for line in record['lines']),bbox=[min(l['bbox'][0] for l in record['lines']),min(l['bbox'][1] for l in record['lines']),max(l['bbox'][2] for l in record['lines']),max(l['bbox'][3] for l in record['lines'])])
    if raw_site is not None and re.match(r'^[0-9OIl]+\s+[0-9OIl]+(?=\s|$)',tail):
        record['site']=None;record['fields']['Site']['value']=None;record['fields']['Site']['status']='ambiguous_separated_site_tokens';record['review_flags'].append('site:ambiguous_separated_site_tokens')
    record['anchor_y']=record['lines'][0]['words'][0]['bbox'][1]
    del record['lines']
    return record


def parse_page(lines,page,lot_keys):
    records=[];headings=[];current=None;heading=None
    for line in lines:
        text=line['text']
        if LOT_START.match(text):
            if current:records.append(finish_record(current,lot_keys));current=None
            heading=lot_heading(text,page,len(headings)+1);headings.append(heading)
        elif SITE_START.match(text):
            if current:records.append(finish_record(current,lot_keys))
            current=dict(candidate_id=f'T-P{page:03}-{len(records)+1:03}',pdf_page=page,page_entry_index=len(records)+1,plat='A',
                         lot=heading['lot_candidate'] if heading else None,lot_division=heading['lot_division'] if heading else '',
                         heading_index=heading['heading_index'] if heading else None,lines=[line])
        elif current and not (re.fullmatch(r'\d+',text.strip()) and text.strip()==str(page-8)):
            current['lines'].append(line)
    if current:records.append(finish_record(current,lot_keys))
    return records,headings


# Exact source registrations reviewed against scans and existing workbook rows.
SOURCE_REGISTRATIONS={'T-P028-009': {'old_candidate_id': 'A-00342',
                'excel_row': 351,
                'source_evidence_sha256': 'e237e33a8dcc3a3522f217804d0edd9a62e131bcbdcce1c53dc0305e05d511e4',
                'expected_lot': '55',
                'expected_site': '2',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '8b658cac7f8f94d4acbd799acb538fa435f2d7a0397c3efaee9c5758a8a80d73'},
 'T-P028-012': {'old_candidate_id': 'A-00345',
                'excel_row': 354,
                'source_evidence_sha256': '04e4cce6b783f2496aa57a637e6b95a04e5416adb458c51acf7dc0ec190e0cb2',
                'expected_lot': '55',
                'expected_site': '4',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': 'e2ec9173fa311543fe96408fa0a8e4db5f22a56cc9b5bb3962c059a1f4c99f14'},
 'T-P036-011': {'old_candidate_id': 'A-00494',
                'excel_row': 527,
                'source_evidence_sha256': 'e228aa29bdfaf84c52e01393dd0d02529744f6e92dad76ff5afeecd7e030517a',
                'expected_lot': '78',
                'expected_site': '2',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': 'fa5348245bceadfa0e0715a1be899f8ce6fd631819f6628f9785051e35b109d6'},
 'T-P043-003': {'old_candidate_id': 'A-00617',
                'excel_row': 668,
                'source_evidence_sha256': 'f9bd7f9a4340235ac0f29df067f522a4f8181e00929dd16b2e7f10acec1e0068',
                'expected_lot': '96',
                'expected_site': '1',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '569033e2a1fda7a4769d672be8192c329e6411cc3a360863abe65ae9412959b4'},
 'T-P051-013': {'old_candidate_id': 'A-00768',
                'excel_row': 831,
                'source_evidence_sha256': '2464ac311978928f8fc5aca6f6acc66b29e47f60509b49aae6eac2879e6eb864',
                'expected_lot': '119',
                'expected_site': '4',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '6c61f1c26cd488aac018d9515f9ced68b7772d758ec1e1b5ee1225920898e7fe'},
 'T-P058-006': {'old_candidate_id': 'A-00897',
                'excel_row': 970,
                'source_evidence_sha256': 'dbc92da96ae48c5a5630e70077467e8a2c84668f7526c6c08338f7b9df23c327',
                'expected_lot': '137',
                'expected_site': '4',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': 'f10cfbbcdd945d2e9f56358d103ccc07682e7c2d82625996c766a63180fc73e6'},
 'T-P060-010': {'old_candidate_id': 'A-00936',
                'excel_row': 1009,
                'source_evidence_sha256': '99df29a25e1c3026956a45e917d1dcd443064966b6c6bd42c3e136741bc55188',
                'expected_lot': '144',
                'expected_site': '4',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '4ff0f0d408d58c944ec82e765875eae938bdc8b4622c46bb9e825179ebd08fe0'},
 'T-P061-012': {'old_candidate_id': 'A-00958',
                'excel_row': 1031,
                'source_evidence_sha256': '6637f6dedbc78fc73437ea7e29d74879ed4793dbd5a80ae81c3d04e8709655fd',
                'expected_lot': '146',
                'expected_site': '4',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '1749395f5b6943666016e22235131c2b741c6eca18425ce7d17926536b2e46e3'},
 'T-P064-007': {'old_candidate_id': 'A-01007',
                'excel_row': 1085,
                'source_evidence_sha256': '5890c1804be612d9644b78be1ef2a2646097fc5114878dce3a455ec59cdae069',
                'expected_lot': '152',
                'expected_site': '2',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '89c1cb9404d80974d06447ab9f4437fdd2173848498828a9b86845a787d3dbd0'},
 'T-P064-014': {'old_candidate_id': 'A-01014',
                'excel_row': 1092,
                'source_evidence_sha256': '37b17bb848e269f803b79586adec81ff4859e17fec8935fb2c82e7480d449937',
                'expected_lot': '153',
                'expected_site': '3',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '3b416edcc5c7fb0aebd660e99a1b85c51922b9c566174cbf547de05e8bf9f379'},
 'T-P065-003': {'old_candidate_id': 'A-01021',
                'excel_row': 1099,
                'source_evidence_sha256': 'a2b278a8ec1cfb17586df35cd89f66cf4f2d5903fa08bbdd9c826bf3fe8c995f',
                'expected_lot': '154',
                'expected_site': '4',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '789a10e74fff5814eacb92c3370e2c97442998e66c35de08acb39f6a2aa003e8'},
 'T-P066-002': {'old_candidate_id': 'A-01036',
                'excel_row': 1114,
                'source_evidence_sha256': '51edc0f6c74ca94c388caf0e0e9814e8eb9a6e49156b7b571f27f107b856eedf',
                'expected_lot': '157',
                'expected_site': '4',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '02130394cd3f39099cc241af52e5311a25fb4041ec682d58723857c58e057cab'},
 'T-P068-013': {'old_candidate_id': 'A-01088',
                'excel_row': 1166,
                'source_evidence_sha256': '17dae3fab9a58eab9633d6bbfe722c5d699114c289b2c698805b1127f970f6a3',
                'expected_lot': '164',
                'expected_site': '3',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '3d7a031557d3f8f5e9d81f5c10e41a188a2b7e264a81950da52b870d0394ca98'},
 'T-P078-002': {'old_candidate_id': 'A-01261',
                'excel_row': 1343,
                'source_evidence_sha256': '003b87caad9af274d8c6d9221e2db9d4af81b68a2072dd6662a2be992c7375e0',
                'expected_lot': '191',
                'expected_site': '4',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': 'ee9b085de13df324aded217f0646b233a1a1f680b0ddbd988e779aa8a4405397'},
 'T-P080-004': {'old_candidate_id': 'A-01299',
                'excel_row': 1388,
                'source_evidence_sha256': '3e10c9cbe86003fa675f28e892d358e1cd34be60779a195ee874037499915d96',
                'expected_lot': '197',
                'expected_site': '5',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': 'dc9119b1912ed88a00fb55534f915a0c3f94b0751e73d38ac01cbbffb7a940ab'},
 'T-P082-007': {'old_candidate_id': 'A-01339',
                'excel_row': 1428,
                'source_evidence_sha256': 'f497d6c5ea2aadc35c60b6ebdca513f4d17b87d595b1e5868df3904efc271d7a',
                'expected_lot': '202',
                'expected_site': '4',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': 'ea4ec6267f23633d5b0f9f524b90bf337ac1b601ba33a02d7fc097cf70a23887'},
 'T-P083-001': {'old_candidate_id': 'A-01351',
                'excel_row': 1440,
                'source_evidence_sha256': '8356de2714337b03997696c8805674def4ae0ff935c79f94ec94dee0f6c32ab5',
                'expected_lot': '203',
                'expected_site': '6',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': 'bbfe96a58e5788ef893bc3ca75b63565a81b682977b9fe6643f71e2b89329b18'},
 'T-P090-009': {'old_candidate_id': 'A-01488',
                'excel_row': 1586,
                'source_evidence_sha256': '367ba7fa46657cccb57d37cf252e7d194e1686730a98245ad3856b72deedfabe',
                'expected_lot': '221',
                'expected_site': '8',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '6b8774c1c50a663c9f84f019923d3c2746cea98834970b9dcdd13b589608b9aa'},
 'T-P092-004': {'old_candidate_id': 'A-01519',
                'excel_row': 1617,
                'source_evidence_sha256': 'c0193555d47e20dd042ac31d885bf857681bdc95019cfd639255acf5f05ce508',
                'expected_lot': '226',
                'expected_site': '4',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': 'baf5f637b2c504bd1b2d8133a380c31646bc8ec7e7bc7528df07b90561b16f00'},
 'T-P092-016': {'old_candidate_id': 'A-01531',
                'excel_row': 1629,
                'source_evidence_sha256': 'dd6128a7938d2dbe65a8612908beec3cb882b11c8fc9678940a5db6c984f3f3a',
                'expected_lot': '227',
                'expected_site': '9',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '9eeb8dd11e0c6d5dfc449a7f505f5f8f6f80d9fe11fe009c3721c58d902e4a64'},
 'T-P095-003': {'old_candidate_id': 'A-01573',
                'excel_row': 1671,
                'source_evidence_sha256': '2d991fd9cff967a37ba0d7982ace1dcb91b21d3a7c580cb7006ea2bddaf8d969',
                'expected_lot': '232',
                'expected_site': '4',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '4f7c845a92de94a27cf61dee8ce4a3284cd5f5d7e989f4592e28a838cdf2bc1c'},
 'T-P095-011': {'old_candidate_id': 'A-01581',
                'excel_row': 1679,
                'source_evidence_sha256': '159258fefa7bf80745f3cd6b561a82bf43f16996ecf1c136f172c7b5ef456335',
                'expected_lot': '233',
                'expected_site': '0',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': 'b75d5f8d6739c30b8811738236ba6ef8bb8a1a1fb33909b9ad7e5ee657f1bda7'},
 'T-P097-019': {'old_candidate_id': 'A-01630',
                'excel_row': 1728,
                'source_evidence_sha256': '5276f28823149edc1358fcf1ff6116096bd4bf255c132cbb6bbe9a3c3a52b046',
                'expected_lot': '239',
                'expected_site': '6',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '5d05fb74af5d79a81122c80eadadd6842adfb77d0a538693e18ad51ca7af0973'},
 'T-P098-015': {'old_candidate_id': 'A-01645',
                'excel_row': 1743,
                'source_evidence_sha256': '5d8c35e16795333fef5e0455303e7e2bda019ec76c29f3f6e2a137ef794bbbcb',
                'expected_lot': '241',
                'expected_site': '11',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': 'a4f442aca4c02e7bff543729a0e219d203c7893a17c6c16f26cda70556c31a53'},
 'T-P100-002': {'old_candidate_id': 'A-01674',
                'excel_row': 1772,
                'source_evidence_sha256': 'a6bf1b9a099cbaabf48f0a116cf77340df6bd46c911e1212cf4bfd0eef6647cc',
                'expected_lot': '245',
                'expected_site': '0',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '29ec1e6bf7e827a27abdb64bce508748102d6b45010913e47d704683cfa7a9b5'},
 'T-P100-011': {'old_candidate_id': 'A-01683',
                'excel_row': 1781,
                'source_evidence_sha256': '5032c1b393e59cd5c5ea68804980219ef9c72860380dd1a81871790939f1fea8',
                'expected_lot': '245',
                'expected_site': '9',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '051075d55a2362fb9a894bfe8268a05eaab19a13e81e1bf33a3c5819866ebe9c'},
 'T-P112-018': {'old_candidate_id': 'A-01901',
                'excel_row': 2000,
                'source_evidence_sha256': '6cd75bbdf21431b2b926560ac8c33973b0e1a35f9429bc5eeba47e1e8994a677',
                'expected_lot': '272',
                'expected_site': '4',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': 'e496376a08b0e8b4b4319c205f32868edc34fc11888e779288f1bc990d9ab874'},
 'T-P116-010': {'old_candidate_id': 'A-01964',
                'excel_row': 2069,
                'source_evidence_sha256': 'd47ef948bfd7ffcbe5604e741e3a7a43eecfb2a3d593d4882f4c3f7066f26aca',
                'expected_lot': '285',
                'expected_site': '2',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '11923da5747ab082697d7b902adebefc18b6ca1e916786a9f2014e811c1f0945'},
 'T-P117-016': {'old_candidate_id': 'A-01988',
                'excel_row': 2093,
                'source_evidence_sha256': '9881574c595b1a35461d507358eed2a4a220e6f1d48a90d2db9b79f63f162d8d',
                'expected_lot': '288',
                'expected_site': '4',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '4e83531e2af97f40389560da68d0dd2685976ade7d5276009d9c81145804afb8'},
 'T-P119-005': {'old_candidate_id': 'A-02010',
                'excel_row': 2115,
                'source_evidence_sha256': '54bc096cd05fba872594f27564b9c17cef1c924f84ff7c8c95f955fdf04af23e',
                'expected_lot': '290',
                'expected_site': '2',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '8f10d314d63e9653b2b1972ced46544c390496cb0eaaf637d5204e7b1f9ddc29'},
 'T-P120-014': {'old_candidate_id': 'A-02036',
                'excel_row': 2141,
                'source_evidence_sha256': '18947f04327fea8a6918b2ade804cab19e2eea861ede84fde082d558b2d3e4c0',
                'expected_lot': '293',
                'expected_site': '4',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': 'ced251875880659f3d9d43b400a0acd6e6813fcc1e158862492535b3dcbaa8cb'},
 'T-P129-018': {'old_candidate_id': 'A-02206',
                'excel_row': 2314,
                'source_evidence_sha256': '04fd1032475a94983a138fcf03bf10932ef21bc9a81d002cbd4d3c7336eb877c',
                'expected_lot': '313',
                'expected_site': '11',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '25956c5cd81dc9f4b7d74bdf5d27046b42ca7f3ab7288debfb92f0daea0eceba'},
 'T-P135-002': {'old_candidate_id': 'A-02297',
                'excel_row': 2412,
                'source_evidence_sha256': 'e2953024093491e19e126089587e0dc8cbe36492c3a0f6538218cee1e839be8f',
                'expected_lot': '325',
                'expected_site': '11',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '7d73d06b9ae2da96796f8cf34edbaae5250eefc675f5dfa9b7cb1cd439b23675'},
 'T-P142-013': {'old_candidate_id': 'A-02425',
                'excel_row': 2543,
                'source_evidence_sha256': '33255b04a7ce0fbbd46c76aaa235f89f85710afe95db4f06686b9e7cd7bb8479',
                'expected_lot': '341',
                'expected_site': '5',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '32655fcba1fd755c61bd382d59aa35582c8963018933e27018da37f94daeb9eb'},
 'T-P143-005': {'old_candidate_id': 'A-02433',
                'excel_row': 2551,
                'source_evidence_sha256': '4e1098f8350f56a0e45ac9d2b9fe18fa25efa059220ca11e5ca6c5f30b848c07',
                'expected_lot': '343',
                'expected_site': '2',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '49ac186fdcc2c0329a9478f116573b4449f733247238c3d970a3a40b91f7cd35'},
 'T-P143-017': {'old_candidate_id': 'A-02445',
                'excel_row': 2563,
                'source_evidence_sha256': '092dac0803eeb1c56eb65ccc4f8a3bd0e0f9e71fa7db553784186af9031a1704',
                'expected_lot': '344',
                'expected_site': '4',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '11899356f8c67736989f830fd4ceef61ec4038939ffead433f1239c5c33553a9'},
 'T-P161-011': {'old_candidate_id': 'A-02767',
                'excel_row': 2903,
                'source_evidence_sha256': '7874dc17092bab3c8d3d483d74be4d036a897230ec7bd308a35f401e987ce610',
                'expected_lot': '392',
                'expected_site': '4',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '4f95efd1160e3aea721616a1b6e69c5b8609df090335d5563541e00b19618c94'},
 'T-P161-014': {'old_candidate_id': 'A-02770',
                'excel_row': 2906,
                'source_evidence_sha256': '830afe98e274754668c382b6c2c6c5b60595e6ea53ca1dc314d65e5975e9d653',
                'expected_lot': '393',
                'expected_site': '4',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': 'fadc42266ac018c032d9e2958a0e669240b6b3bc27b19ec8837a190d3869c85e'},
 'T-P173-003': {'old_candidate_id': 'A-02968',
                'excel_row': 3116,
                'source_evidence_sha256': '659718eea34e6e0e6b18b0780e14d5d2cdd139dad77f946eca4dd55f6b537a99',
                'expected_lot': '425',
                'expected_site': '4',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '5c4ab1cbb5664225a8e0f29935b29d027368d40e63662a4fc873c67d85976f1f'},
 'T-P175-002': {'old_candidate_id': 'A-03003',
                'excel_row': 3151,
                'source_evidence_sha256': 'ea502fd77dd262fde4142dd5fcb11491acce3fbab0e3dc75f04800bf5d8fd668',
                'expected_lot': '430.5',
                'expected_site': '2',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': 'c35fe1e52c5cfbd67572d504a9f6204e2e30757f29df943efa9a6906c66a28c6'},
 'T-P175-011': {'old_candidate_id': 'A-03012',
                'excel_row': 3160,
                'source_evidence_sha256': 'c25694d89dc4e3b4841c60661041d155657aa9826a21433fd264b670404fae61',
                'expected_lot': '432',
                'expected_site': '0',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '4e7cc4c8b082e6a464589403d5da2c617ab6613a590e6af5cb7582d8633ba5be'},
 'T-P188-009': {'old_candidate_id': 'A-03232',
                'excel_row': 3381,
                'source_evidence_sha256': '46c480cb6fb2ea95448793fd370faff7776cc16e4fd8ac2b59dd94f80227ae84',
                'expected_lot': '458',
                'expected_site': '4',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': '7d51daa42902f613a8c3d53bbdfb9344e9e6ce062f1d3a38f46ad80bbd7d07b0'},
 'T-P192-012': {'old_candidate_id': 'A-03307',
                'excel_row': 3456,
                'source_evidence_sha256': '24e7e38e8214e6ed1b08d9303f6b8aa457b8010b240917da4863af85d2eab23c',
                'expected_lot': '467',
                'expected_site': '5',
                'scope': 'Same printed entry as the existing linked extraction; field values are not validated.',
                'reviewer': 'assistant',
                'review_date': '2026-11-06',
                'old_extraction_sha256': 'ef6a7cff1395fd8442de442acaaffecd8af05f92ade90fffd0947f2dcd427bf1'}}

def compare_records(records,data,ocr,old_links):
    people=data['people'];by_location=collections.defaultdict(list);old_by_page=collections.defaultdict(list)
    for p in people:
        s=p['selected'];by_location[tuple(identifier(s[k]) for k in ['Plat','Lot','Site'])].append(p)
    for o in ocr:old_by_page[o['original_extraction']['pdf_page']].append(o)
    link_map={r['candidate_id']:int(r['excel_row']) for r in old_links if r['excel_row']}
    row_owner={row:cid for cid,row in link_map.items()};proposals=[];comparisons=[]
    reviewed_by_fresh={}
    people_by_row={p['excel_row']:p for p in people}
    for o in ocr:
        review=o.get('link_review')
        if review and review.get('fresh_candidate_id'):
            if review['fresh_candidate_id'] in reviewed_by_fresh:raise ValueError('Duplicate reviewed fresh evidence binding.')
            reviewed_by_fresh[review['fresh_candidate_id']]=o
    old_extractions={o['original_extraction']['candidate_id']:o['original_extraction'] for o in ocr}
    for r in records:
        nearby=sorted(old_by_page[r['pdf_page']],key=lambda o:abs(o['original_extraction']['bbox'][1]-r['anchor_y']))
        aligned=None
        if nearby:
            distance=abs(nearby[0]['original_extraction']['bbox'][1]-r['anchor_y'])
            second=abs(nearby[1]['original_extraction']['bbox'][1]-r['anchor_y']) if len(nearby)>1 else 999
            if distance<=4 and second-distance>=3:aligned=nearby[0]['original_extraction']['candidate_id']
        registration=SOURCE_REGISTRATIONS.get(r['candidate_id'])
        if registration:
            evidence={k:r[k] for k in ['pdf_page','page_entry_index','raw_text','bbox']}
            actual=hashlib.sha256(json.dumps(evidence,sort_keys=True,ensure_ascii=True).encode()).hexdigest()
            owner=registration['old_candidate_id'];row=registration['excel_row']
            original_hash=hashlib.sha256(json.dumps(old_extractions.get(owner),sort_keys=True,ensure_ascii=True).encode()).hexdigest()
            if original_hash!=registration['old_extraction_sha256']:raise ValueError('Registered old extraction changed: '+r['candidate_id'])
            if actual!=registration['source_evidence_sha256']:raise ValueError('Reviewed source registration changed: '+r['candidate_id'])
            if aligned and aligned!=owner:raise ValueError('Reviewed registration conflicts with coordinate alignment: '+r['candidate_id'])
            if link_map.get(owner)!=row or row not in people_by_row:raise ValueError('Reviewed registration existing link changed: '+r['candidate_id'])
            location=people_by_row[row]['selected']
            if (identifier(r['lot']),identifier(r['site']))!=(registration['expected_lot'],registration['expected_site']) or (identifier(location['Plat']),identifier(location['Lot']),identifier(location['Site']))!=('A',r['lot'],r['site']):
                raise ValueError('Reviewed registration location changed: '+r['candidate_id'])
            aligned=owner;r['source_registration_review']=dict(registration,source_pdf_sha256=SOURCE_REFERENCE['source_pdf_sha256'])
        trusted=reviewed_by_fresh.get(r['candidate_id']);trusted_status=None
        if trusted:
            evidence={k:r[k] for k in ['pdf_page','page_entry_index','raw_text','bbox']}
            evidence_hash=hashlib.sha256(json.dumps(evidence,sort_keys=True,ensure_ascii=True).encode()).hexdigest()
            if evidence_hash!=trusted['link_review']['source_evidence_sha256']:
                trusted_status='reviewed_source_evidence_changed_review_required';r['review_flags'].append(trusted_status)
            elif identifier(r['lot'])!=identifier(trusted['working_lot']) or identifier(r['site'])!=identifier(trusted['original_extraction']['site']):
                trusted_status='reviewed_source_location_conflict';r['review_flags'].append(trusted_status)
            else:
                aligned=trusted['original_extraction']['candidate_id'];trusted_status='same_as_source_reviewed_link'
        previous_row=link_map.get(aligned);candidates=by_location[('A',identifier(r['lot']),identifier(r['site']))] if r['lot'] and r['site'] is not None else []
        def score(p):return difflib.SequenceMatcher(None,name_norm(r['name_raw']),name_norm(' '.join(str(p['selected'].get(k) or '') for k in ['First Name/Initial','Middle Name/Initial','Last Name']))).ratio()
        ranked=sorted(candidates,key=score,reverse=True);best=ranked[0] if ranked else None
        value=score(best) if best else None;margin=value-score(ranked[1]) if len(ranked)>1 else None
        eligible=bool(best and value>=.82 and (margin is None or margin>=.10))
        reason='no_same_location_candidate' if not candidates else 'name_below_threshold' if value<.82 else 'name_ambiguous' if not eligible else 'same_as_existing_provisional_link' if best['excel_row']==previous_row else 'new_provisional_suggestion'
        if registration:
            best=people_by_row[registration['excel_row']];value=score(best);eligible=True;reason='same_as_source_registered_existing_link'
        if trusted_status=='same_as_source_reviewed_link':
            if previous_row!=trusted['link_review']['excel_row']:raise ValueError('Reviewed association differs from existing link map.')
            best=people_by_row[previous_row];value=score(best);eligible=True;reason=trusted_status
        elif trusted_status:
            eligible=False;reason=trusted_status
        if eligible and best['excel_row'] in row_owner and row_owner[best['excel_row']]!=aligned:eligible=False;reason='row_reserved_to_another_existing_candidate'
        if eligible and previous_row is not None and best['excel_row']!=previous_row:eligible=False;reason='would_change_existing_link_review_required'
        if r['lot'] is None:reason='lot_unparsed_or_missing' if r.get('heading_pdf_page') else 'page_top_context_not_loaded'
        elif r['site'] is None:reason='source_site_blank' if r.get('site_source_review',{}).get('status')=='site_blank_in_printed_source' else 'site_unparsed_or_missing'
        suggestion=best['excel_row'] if eligible else None
        proposals.append(dict(candidate_id=r['candidate_id'],pdf_page=r['pdf_page'],lot=r['lot'],site=r['site'],name_raw=r['name_raw'],aligned_old_candidate=aligned or '',existing_excel_row=previous_row or '',suggested_excel_row=suggestion or '',top_excel_row=best['excel_row'] if best else '',name_similarity=round(value,4) if value is not None else '',margin=round(margin,4) if margin is not None else '',status=reason,review_flags='; '.join(r['review_flags'])))
        if suggestion is None:continue
        for field in ['Birthday','Death Day','Burial','Cause of Death','Place of Death','# Age','Unit of time']:
            candidate=r['fields'][field]['value'];working=best['normalized_dates'][field]['value'] if field in ['Birthday','Death Day','Burial'] else best['selected'][field]
            state='both_blank' if working in [None,''] and candidate in [None,''] else 'agree' if compare_text(working)==compare_text(candidate) else 'fresh_missing_or_unparsed' if candidate is None else 'working_blank' if working in [None,''] else 'different'
            if field in ['Birthday','Death Day','Burial'] and best['normalized_dates'][field]['status'] not in ['valid','blank']:state='working_value_invalid'
            review=best['reviews'].get(field)
            comparisons.append(dict(candidate_id=r['candidate_id'],pdf_page=r['pdf_page'],excel_row=suggestion,field=field,working_selected=best['selected'][field],working_normalized=working,fresh_candidate=candidate,comparison=state,existing_review_decision=review['decision_id'] if review else '',fresh_extraction_status=r['fields'][field]['status']))
    # Suggestions are not assignments. Surface any competing proposals explicitly.
    counts=collections.Counter(p['suggested_excel_row'] for p in proposals if p['suggested_excel_row'])
    for p in proposals:
        if p['suggested_excel_row'] and counts[p['suggested_excel_row']]>1:p['status']='competing_pilot_suggestions_review_required'
    counts_old=collections.Counter(p['aligned_old_candidate'] for p in proposals if p['aligned_old_candidate'])
    collisions=set()
    for p in proposals:
        if p['aligned_old_candidate'] and counts_old[p['aligned_old_candidate']]>1 and p['status']!='same_as_source_reviewed_link':
            p['status']='ambiguous_legacy_alignment_review_required';p['suggested_excel_row']='';collisions.add(p['candidate_id'])
    comparisons=[c for c in comparisons if c['candidate_id'] not in collisions]
    return proposals,comparisons


SOURCE_REFERENCE = json.loads('{"reference_version":"1.0-selected-visual-checks","source_pdf_sha256":"3fed8efb0ef355cf5327cb0b46d7310d8fc35530ac828d6fdd7bd0d1eefd75de","review_bundle_sha256":"4e7db7cfbc0871dfc88c4adc7f7fda63cc1491a6e3fa5324a00115ad2d40613c","review_method":"Assistant visual inspection of scans, with enlarged crop for George N. Dulin site number; comparison with uploaded fresh text.","scope":"Selected source assertions and visible entry starts only; not complete record or whole-book validation.","selection":"Difficult pages and diagnostic examples; not held out or randomly sampled.","whole_records_validated":0,"workbook_changes_authorized_by_this_reference":false,"accuracy_measured":false,"visible_entry_starts":[{"pdf_page":54,"counted_in_scan":21,"fresh_site_starting_lines":21,"note":"Includes SiteO and a Site line with no printed number."},{"pdf_page":106,"counted_in_scan":16,"fresh_site_starting_lines":16},{"pdf_page":150,"counted_in_scan":20,"fresh_site_starting_lines":20}],"checks":[{"pdf_page":54,"printed_page":46,"location":"heading 1","field":"Lot heading","expected_from_scan":"127 N","fresh_ocr_observed":"127N","result":"matches_source_ignoring_spacing_and_terminal_punctuation","note":""},{"pdf_page":54,"printed_page":46,"location":"heading 2","field":"Lot heading","expected_from_scan":"127 S","fresh_ocr_observed":"1278S","result":"differs_from_source","note":""},{"pdf_page":106,"printed_page":98,"location":"heading 1","field":"Lot heading","expected_from_scan":"257","fresh_ocr_observed":"257.","result":"matches_source_ignoring_spacing_and_terminal_punctuation","note":""},{"pdf_page":106,"printed_page":98,"location":"heading 2","field":"Lot heading","expected_from_scan":"258 E","fresh_ocr_observed":"258E","result":"matches_source_ignoring_spacing_and_terminal_punctuation","note":""},{"pdf_page":106,"printed_page":98,"location":"heading 3","field":"Lot heading","expected_from_scan":"258 W","fresh_ocr_observed":"258 W","result":"matches_source_ignoring_spacing_and_terminal_punctuation","note":""},{"pdf_page":106,"printed_page":98,"location":"heading 4","field":"Lot heading","expected_from_scan":"259","fresh_ocr_observed":"259","result":"matches_source_ignoring_spacing_and_terminal_punctuation","note":""},{"pdf_page":150,"printed_page":142,"location":"heading 1","field":"Lot heading","expected_from_scan":"369","fresh_ocr_observed":"369","result":"matches_source_ignoring_spacing_and_terminal_punctuation","note":""},{"pdf_page":150,"printed_page":142,"location":"heading 2","field":"Lot heading","expected_from_scan":"370","fresh_ocr_observed":"370","result":"matches_source_ignoring_spacing_and_terminal_punctuation","note":""},{"pdf_page":54,"printed_page":46,"location":"entry 16; lot 127 N, site 10","field":"Full name","expected_from_scan":"O. S. Richardson","fresh_ocr_observed":"O. 8. Richardson","result":"differs_from_source","note":"Existing OCR preserves the S correctly; fresh OCR is not universally better."},{"pdf_page":54,"printed_page":46,"location":"entry 11; Child of Haislip","field":"Site","expected_from_scan":"0","fresh_ocr_observed":"O","result":"requires_numeric_character_interpretation","note":"Retain SiteO verbatim; any O-to-0 interpretation must be explicit and reviewable."},{"pdf_page":54,"printed_page":46,"location":"entry 12; Child of Shiner","field":"Site","expected_from_scan":null,"fresh_ocr_observed":null,"result":"source_number_not_printed","note":"Blank source site must remain unknown. Do not assign 0 or carry a previous site forward."},{"pdf_page":54,"printed_page":46,"location":"entry 18; Mary F. Holder","field":"Cause of Death","expected_from_scan":"Worms","fresh_ocr_observed":"Wonns","result":"differs_from_source","note":""},{"pdf_page":54,"printed_page":46,"location":"entry 1; J. Manning Lewis","field":"Death Day","expected_from_scan":"1905/02/11","fresh_ocr_observed":"1905/02/11","result":"matches_source","note":""},{"pdf_page":54,"printed_page":46,"location":"entry 1; J. Manning Lewis","field":"Burial","expected_from_scan":"1906/02/13","fresh_ocr_observed":"1906/02/13","result":"matches_source","note":"The unusual death/burial interval appears in print. Flag for historical follow-up; do not silently change the year."},{"pdf_page":106,"printed_page":98,"location":"entry 1; Francis Whiting Powell","field":"Age assertions","expected_from_scan":{"age_label":"26 years","TS_text":"Age 25 years"},"fresh_ocr_observed":{"age_label":"26 years","TS_text":"Age 25 years"},"result":"matches_conflicting_source_assertions","note":"Keep both assertions and their source context. Do not silently choose one age."},{"pdf_page":150,"printed_page":142,"location":"entry 9; James W. Dulin","field":"Birthday","expected_from_scan":"1850/12/17","fresh_ocr_observed":"1850/12/17","result":"matches_source","note":""},{"pdf_page":150,"printed_page":142,"location":"entry 11; Helen Alice Dulin","field":"Birthday","expected_from_scan":"1876/11/28","fresh_ocr_observed":"1876/11/28","result":"matches_source","note":""},{"pdf_page":150,"printed_page":142,"location":"entry 14; Maria Elizabeth Dulin","field":"Death Day","expected_from_scan":"1924/04/11","fresh_ocr_observed":"1924/04/11","result":"matches_source","note":""},{"pdf_page":150,"printed_page":142,"location":"entry 15; George N. Dulin","field":"Site","expected_from_scan":"11","fresh_ocr_observed":"1!","result":"differs_from_source","note":"The second 1 is visible in an enlarged scan crop; do not parse this automatically as site 1."},{"pdf_page":150,"printed_page":142,"location":"entry 18; Richard S. Burke","field":"Full name","expected_from_scan":"Richard S. Burke","fresh_ocr_observed":"Richard \\u00a7. Burke","result":"differs_from_source","note":""},{"pdf_page":150,"printed_page":142,"location":"entry 18; Richard S. Burke","field":"Birthday","expected_from_scan":"1807/12/01","fresh_ocr_observed":"1807/12/01","result":"date_digits_match_but_field_label_damaged","note":"Fresh label is Buth, not Birth. A parser that recognizes only Birth could omit the date."}],"next_stage":"Parse fresh text into separate candidate records, check selected assertions against this reference, and compare against the current reviewed working snapshot. Preserve existing links and all saved decisions; investigate disagreements before applying any changes."}')


def evaluate_reference(records,headings):
    results=[];by_entry={(r['pdf_page'],r['page_entry_index']):r for r in records};by_heading={(h['pdf_page'],h['heading_index']):h for h in headings}
    for check in SOURCE_REFERENCE['checks']:
        page=check['pdf_page'];location=check['location'];field=check['field'];expected=check['expected_from_scan']
        number=int(re.search(r'(?:entry|heading) (\d+)',location)[1]);r=by_entry.get((page,number));got=None
        if field=='Lot heading':
            h=by_heading.get((page,number));got=(h['lot_candidate'] or '')+h['lot_division'] if h else None;want=re.sub(r'\s+','',expected)
        elif r:
            if field=='Full name':got=r['name_raw'];want=expected
            elif field=='Age assertions':
                primary=[a['raw'] for a in r['fields']['# Age']['assertions'] if a['scope']=='primary'];notes=[a['raw'] for a in r['fields']['# Age']['assertions'] if a['scope']=='note']
                got={'age_label':primary[0] if primary else None,'TS_text':'Age '+notes[0] if notes else None};want=expected
            else:got=r['fields'][field]['value'];want=expected.replace('/','-') if field in ['Birthday','Death Day','Burial'] and expected else expected
        else:want=expected
        equivalent=compare_text(got)==compare_text(want) if not isinstance(want,dict) else got==want
        results.append(dict(pdf_page=page,location=location,field=field,expected=want,observed=got,result='matches_checked_assertion' if equivalent else 'different_or_unresolved',note=check['note']))
    return results



def source_segments(lines):
    segments=[]
    for page in dict.fromkeys(line['pdf_page'] for line in lines):
        page_lines=[l for l in lines if l['pdf_page']==page]
        segments.append(dict(pdf_page=page,bbox=[min(l['bbox'][0] for l in page_lines),min(l['bbox'][1] for l in page_lines),max(l['bbox'][2] for l in page_lines),max(l['bbox'][3] for l in page_lines)],raw_text='\n'.join(l.get('raw_ocr_line',l['text']) for l in page_lines)))
    return segments


def is_group_line(text):
    if re.match(r'^Sites(?=\s|[0-9])',text,re.I) or re.match(r'^(?:All|Alf)\s+sites\b.*Unknown',text,re.I):return True
    if SITE_START.match(text):
        tail=SITE_START.sub('',text,count=1).strip()
        m=re.match(r'([0-9OIl!+_, &.\-]+(?:rest\s+)?)Unknown\b',tail,re.I)
        if m and re.search(r'[,+&\-]',m[1]):return True
    return False


def parse_collection(lines_by_page,lot_keys):
    records=[];groups=[];headings=[];unassigned=[];current=None;heading=None;entry_counts=collections.Counter()
    def finish():
        nonlocal current
        if current is None:return
        segments=source_segments(current['lines'])
        if current['entry_type']=='grouped_sites':
            current['source_segments']=segments;current['raw_text']='\n'.join(l['text'] for l in current.pop('lines'))
            current['review_flags']=['grouped_sites_not_expanded'];groups.append(current)
        else:
            source_lines=current['lines']
            original_text='\n'.join(l.get('raw_ocr_line',l['text']) for l in source_lines)
            entry=finish_record(current,lot_keys)
            if entry['raw_text']!=original_text:entry['parser_text']=entry['raw_text'];entry['review_flags'].append('source_anchor_text_normalized_for_parsing')
            entry['raw_text']=original_text
            entry['anchor_y']=source_lines[0]['words'][source_lines[0].get('anchor_word_index',0)]['bbox'][1]
            entry['source_segments']=segments;entry['pdf_pages']=[s['pdf_page'] for s in segments]
            site_review=source_lines[0].get('site_source_review')
            if site_review is not None:
                if entry['site']!=site_review['site']:raise ValueError('Source-reviewed site normalization failed on page '+str(entry['pdf_page']))
                entry['site_source_review']=dict(status='site_number_visually_checked' if site_review['site'] is not None else 'site_blank_in_printed_source',site=site_review['site'],reviewer='assistant',review_date='2026-11-06',pdf_page=entry['pdf_page'],source_pdf_sha256=SOURCE_REFERENCE['source_pdf_sha256'],scope='Site number only; person association and other fields remain unverified.')
                entry['site_raw']=site_review['original_site_raw']
                entry['fields']['Site'].update(raw=site_review['original_site_raw'],status=entry['site_source_review']['status'])
                entry['review_flags']=[f for f in entry['review_flags'] if not f.startswith('site:')]
                if site_review['site'] is None:entry['review_flags'].append('site:blank_in_printed_source')
            if source_lines[0].get('site_label_source_review'):
                entry['site_label_source_review']=dict(status='site_label_visually_checked',reviewer='assistant',review_date='2026-11-06',pdf_page=entry['pdf_page'],source_pdf_sha256=SOURCE_REFERENCE['source_pdf_sha256'])
            entry['bbox']=segments[0]['bbox']
            entry['entry_type']='unidentified_placeholder' if name_norm(entry['name_raw'])=='unknown' else 'single_site_source_entry'
            if len(segments)>1:entry['review_flags'].append('record_spans_pdf_pages')
            if entry.get('lot_inherited_from_previous_page'):entry['fields']['Lot']['status']='unverified_heading_inherited_from_previous_pdf_page'
            if entry.get('heading_label_repaired'):entry['review_flags'].append('lot:heading_label_repaired')
            if heading and heading.get('source_review'):
                entry['lot_source_review']=heading['source_review']
                entry['fields']['Lot']['status']='source_heading_visually_checked_person_association_unverified'
            if heading and heading['lot_candidate'] is None:
                entry['review_flags']=[f for f in entry['review_flags'] if f!='lot:page_top_context_not_loaded']+['lot:unparsed_source_heading']
                entry['fields']['Lot']['status']='unparsed_source_heading'
            records.append(entry)
        current=None
    for page,lines in lines_by_page.items():
        heading_count=0
        for source_line in lines:
            line=dict(source_line)
            line['pdf_page']=page
            # A stray left-margin token must not merge two distinct Site entries.
            for index,word in enumerate(line['words']):
                if index==0 or index>2:continue
                prefix=line['words'][:index]
                if word['bbox'][0]<125 and (word['text'].lower()=='site' or SITE_START.match(word['text'])) and all(re.fullmatch(r'[t|;:.,!‘’\"*†‡]',w['text']) for w in prefix):
                    line['raw_ocr_line']=line['text'];line['text']=' '.join(w['text'] for w in line['words'][index:]);line['anchor_word_index']=index;break
            site_observation=REVIEWED_SITES.get((page,line['text']))
            if site_observation is not None:
                line['site_source_review']=site_observation
                if site_observation['parser_line'] is not None:
                    line['raw_ocr_line']=line['text'];line['text']=site_observation['parser_line']
            correction=REVIEWED_SITE_LINES.get((page,line['text']))
            if correction:
                line['raw_ocr_line']=line['text'];line['text'],line['anchor_word_index']=correction;line['site_label_source_review']=True
            text=line['text']
            if text.strip()==str(page-8):continue
            maybe_heading=(re.search(r'\bOwner\s*:',text,re.I) and not re.match(r'^(?:Site|TS|IB|CR|Transfer|Cause)\b',text,re.I) and line['bbox'][0]<130)
            if LOT_START.match(text) or maybe_heading:
                finish();heading_count+=1;heading=lot_heading(text,page,heading_count)
                heading['bbox']=line['bbox'];heading['label_repaired']=not bool(re.match(r'^Lot\s*:',text,re.I))
                headings.append(heading)
            elif is_group_line(text):
                finish();current=dict(entry_type='grouped_sites',pdf_page=page,lot=heading['lot_candidate'] if heading else None,lot_division=heading['lot_division'] if heading else '',raw_site_expression=text,lines=[line])
            elif SITE_START.match(text):
                finish();entry_counts[page]+=1
                current=dict(candidate_id=f'T-P{page:03}-{entry_counts[page]:03}',entry_type='single_site_source_entry',pdf_page=page,page_entry_index=entry_counts[page],plat='A',lot=heading['lot_candidate'] if heading else None,lot_division=heading['lot_division'] if heading else '',heading_index=heading['heading_index'] if heading else None,heading_pdf_page=heading['pdf_page'] if heading else None,lot_inherited_from_previous_page=bool(heading and heading['pdf_page']!=page),heading_label_repaired=bool(heading and heading['label_repaired']),lines=[line])
            elif current:current['lines'].append(line)
            else:unassigned.append(dict(pdf_page=page,text=text,bbox=line['bbox']))
    finish()
    return records,groups,headings,unassigned


def run(collection,working,matches,out):
    if out.exists() and any(out.iterdir()):raise ValueError('Choose a new or empty output directory.')
    if out.resolve() in [p.resolve() for p in [collection,working,matches]]:raise ValueError('Output must differ from all inputs.')
    source=load(collection/'summary.json');manifest=load(collection/'run_manifest.json');status=load(collection/'run_status.json');ms=load(matches/'summary.json')
    pages=list(range(9,193))
    if not source.get('collection_complete') or status['status']!='complete' or source['pdf_pages']!=pages:raise ValueError('A complete consecutive Plat A collection (pages 9-192) is required.')
    if source['source_pdf_sha256']!=SOURCE_REFERENCE['source_pdf_sha256'] or manifest['config']['source_pdf_sha256']!=source['source_pdf_sha256']:raise ValueError('Source PDF provenance differs.')
    if ms.get('comparison_rules_version')!='1.0-conservative-name-cleanup':raise ValueError('Unexpected matching rules.')
    for name in ['working_data.json','working_ocr.json']:
        if digest(working/name)!=ms['input_sha256'][name]:raise ValueError('Working snapshot differs from current matching inputs: '+name)
    files=[collection/'summary.json',collection/'run_manifest.json',collection/'run_status.json',working/'working_data.json',working/'working_ocr.json',matches/'summary.json',matches/'record_links.csv']
    hashes={str(p):digest(p) for p in files}
    for page in pages:
        info=manifest['pages'].get(str(page),{})
        if info.get('status')!='complete' or info.get('pdf_page')!=page:raise ValueError('Missing or incomplete OCR page '+str(page))
        required={f'page_{page:03}_tesseract.txt',f'page_{page:03}_tesseract.tsv'}
        if set(info['output_sha256'])!=required:raise ValueError('Unexpected OCR page file inventory.')
        for name,want in info['output_sha256'].items():
            p=collection/name;actual=digest(p)
            if actual!=want:raise ValueError('OCR output changed: '+name)
            files.append(p);hashes[str(p)]=actual
    data=load(working/'working_data.json');ocr=load(working/'working_ocr.json')
    with (matches/'record_links.csv').open(encoding='utf-8-sig',newline='') as f:links=list(csv.DictReader(f))
    if len({r['candidate_id'] for r in links})!=len(links) or {r['candidate_id'] for r in links}!={o['original_extraction']['candidate_id'] for o in ocr}:raise ValueError('Existing candidate inventory differs from working OCR.')
    linked=[int(r['excel_row']) for r in links if r['excel_row']]
    if len(linked)!=len(set(linked)) or len(linked)!=ms['provisional_links_now']:raise ValueError('Existing links are inconsistent.')
    lot_keys={identifier(p['selected']['Lot']) for p in data['people'] if p['selected']['Plat']=='A'}
    lines_by_page={}
    for page in pages:
        lines=tsv_lines(collection/f'page_{page:03}_tesseract.tsv',source['render_dpi'])
        txt=(collection/f'page_{page:03}_tesseract.txt').read_text(encoding='utf-8-sig')
        if compare_text(' '.join(l['text'] for l in lines))!=compare_text(txt):raise ValueError('Text and word sequence differ on page '+str(page))
        lines_by_page[page]=lines
    records,groups,headings,unassigned=parse_collection(lines_by_page,lot_keys)
    proposals,comparisons=compare_records(records,data,ocr,links)
    checked=evaluate_reference(records,headings)
    flags=[dict(candidate_id=r['candidate_id'],pdf_page=r['pdf_page'],name_raw=r['name_raw'],reasons=r['review_flags'],source_segments=r['source_segments']) for r in records if r['review_flags']]
    field_review=[c for c in comparisons if c['comparison'] not in ['agree','both_blank']]
    link_review=[p for p in proposals if p['status'] not in ['same_as_existing_provisional_link','same_as_source_reviewed_link','same_as_source_registered_existing_link']]
    counts=collections.Counter(p['status'] for p in proposals)
    reviewed_existing=sum(bool(o.get('link_review')) for o in ocr)
    verified_reused=counts['same_as_source_reviewed_link']
    suggested_rows={int(p['suggested_excel_row']) for p in proposals if p['suggested_excel_row']}
    residual=[]
    for old in links:
        if not old['excel_row'] or int(old['excel_row']) in suggested_rows:continue
        aligned=[p for p in proposals if p['aligned_old_candidate']==old['candidate_id']]
        hints=[p for p in proposals if p['top_excel_row'] and int(p['top_excel_row'])==int(old['excel_row'])]
        residual.append(dict(old_candidate_id=old['candidate_id'],excel_row=old['excel_row'],pdf_page=old['pdf_page'],
                             old_name_raw=old['name_raw'],aligned_fresh_candidates='; '.join(p['candidate_id'] for p in aligned),
                             aligned_statuses='; '.join(p['status'] for p in aligned),
                             top_row_hint_candidates='; '.join(p['candidate_id'] for p in hints),
                             diagnostic='fresh_alignment_present_but_suggestion_not_reidentified' if aligned else 'top_row_hint_without_old_alignment' if hints else 'no_fresh_alignment_or_top_row_hint',
                             previous_link_preserved=True))
    summary=dict(parser_version='fresh-plat-a-1.5-source-registrations',source_registered_existing_entries=sum(bool(r.get('source_registration_review')) for r in records),fresh_name_comparison_rules='1.1-exclude-recognized-stone-annotations',pdf_page_range=[9,192],pages_processed=len(pages),candidate_records=len(records),grouped_site_entries=len(groups),lot_headings=len(headings),unparsed_lot_headings=sum(h['lot_candidate'] is None for h in headings),
                 source_reviewed_site_numbers=sum(r.get('site_source_review',{}).get('status')=='site_number_visually_checked' for r in records),source_confirmed_blank_sites=sum(r.get('site_source_review',{}).get('status')=='site_blank_in_printed_source' for r in records),
                 source_reviewed_headings=sum(bool(h.get('source_review')) for h in headings),records_under_source_reviewed_headings=sum(bool(r.get('lot_source_review')) for r in records),
                 existing_link_diagnostic_counts=dict(collections.Counter(r['diagnostic'] for r in residual)),
                 records_with_lot_context_inherited=sum(r['lot_inherited_from_previous_page'] for r in records),records_spanning_pages=sum(len(r['pdf_pages'])>1 for r in records),
                 candidate_suggestions=sum(bool(p['suggested_excel_row']) for p in proposals),unique_workbook_rows_suggested=len({p['suggested_excel_row'] for p in proposals if p['suggested_excel_row']}),suggestion_status_counts=dict(counts),
                 field_comparison_counts=dict(collections.Counter(c['comparison'] for c in comparisons)),candidates_with_review_flags=len(flags),field_comparisons_needing_review=len(field_review),
                 existing_provisional_links=len(linked),existing_links_not_reidentified_in_fresh_suggestions=len(set(linked)-{int(p['suggested_excel_row']) for p in proposals if p['suggested_excel_row']}),existing_source_supported_associations=reviewed_existing,source_supported_associations_reidentified=verified_reused,
                 existing_reviewed_date_fields=sum(f in ['Birthday','Death Day','Burial'] for p in data['people'] for f in p['reviews']),selected_source_checks=dict(collections.Counter(c['result'] for c in checked)),
                 links_applied=0,original_files_modified=False,whole_records_validated=0,validation_complete=False,source_pdf_sha256=source['source_pdf_sha256'],
                 input_sha256={name:ms['input_sha256'][name] for name in ['working_data.json','working_ocr.json']},source_collection_manifest_sha256=digest(collection/'run_manifest.json'),source_links_sha256=digest(matches/'record_links.csv'),
                 limitations=['Candidate suggestions and field agreements are not independent accuracy measurements.',
                              'Grouped site expressions are retained separately and not expanded into individual people.',
                              'Raw full names are retained; first/middle/last splitting is not implemented.',
                              'Notes cover labeled TS/IB/CR text; all other source text remains in raw_text/source_segments.',
                              'Source-reviewed associations are reused only when source evidence and location still agree.',
                              'All working snapshots, existing links, and review decisions remain unchanged.'])
    coverage=[]
    for page in pages:
        rr=[r for r in records if r['pdf_page']==page];pp=[p for p in proposals if p['pdf_page']==page]
        coverage.append(dict(pdf_page=page,candidates=len(rr),grouped_entries=sum(g['pdf_page']==page for g in groups),lot_headings=sum(h['pdf_page']==page for h in headings),suggestions=sum(bool(p['suggested_excel_row']) for p in pp),unknown_lot=sum(r['lot'] is None for r in rr),unknown_site=sum(r['site'] is None for r in rr),flagged_candidates=sum(bool(r['review_flags']) for r in rr)))
    for p in files:
        if digest(p)!=hashes[str(p)]:raise ValueError('An input changed during parsing.')
    out.mkdir(parents=True,exist_ok=True)
    save(out/'candidate_records.json',records);save(out/'grouped_site_entries.json',groups);save(out/'lot_headings.json',headings);save(out/'unassigned_source_lines.json',unassigned)
    save(out/'source_reference_checks.json',checked);save(out/'summary.json',summary)
    name_discrepancies=[dict(pdf_page=58,candidate_id='T-P058-006',excel_row=970,field='Last Name',printed_value='VanDeventer',working_value='VanDevanter'),dict(pdf_page=61,candidate_id='T-P061-012',excel_row=1031,field='Last Name',printed_value='Horsman',working_value='Horseman'),dict(pdf_page=120,candidate_id='T-P120-014',excel_row=2141,field='Middle Name/Initial',printed_value='Rozier',working_value='Rosier')]
    for item in name_discrepancies:item.update(status='source_checked_suggestion_not_applied',source_pdf_sha256=source['source_pdf_sha256'],scope='Printed spelling only; no external biographical verification.')
    save(out/'review_queue.json',dict(source_name_discrepancies=name_discrepancies,extraction_issues=flags,grouped_sites=groups,field_comparisons=field_review,link_suggestions=link_review))
    write_csv(out/'candidate_suggestions.csv',proposals,list(proposals[0]));write_csv(out/'field_comparison.csv',comparisons,list(comparisons[0]) if comparisons else ['candidate_id','field','comparison'])
    write_csv(out/'source_name_discrepancies.csv',name_discrepancies,list(name_discrepancies[0]))
    write_csv(out/'page_coverage.csv',coverage,list(coverage[0]))
    write_csv(out/'existing_link_diagnostics.csv',residual,list(residual[0]) if residual else ['old_candidate_id','excel_row','diagnostic'])
    with zipfile.ZipFile(out/'fresh_plat_a_review.zip','w',compression=zipfile.ZIP_DEFLATED) as archive:
        for p in sorted(out.iterdir()):
            if p.is_file() and p.suffix!='.zip':archive.write(p,p.name)
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['collection','working','matches','output']:parser.add_argument(name,type=Path)
    a=parser.parse_args()
    try:print(json.dumps(run(a.collection,a.working,a.matches,a.output),indent=2))
    except (OSError,ValueError,KeyError,IndexError) as error:parser.exit(1,f'Full Plat A parsing stopped: {error}\n')
if __name__=='__main__':main()
