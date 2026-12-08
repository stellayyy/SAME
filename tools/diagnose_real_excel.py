import sys,json,shutil,datetime,pandas as pd,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import client_bridge as b
from core.io.readers import read_attributes,read_metadata
OUT=ROOT/'docs'/'real-data-verification';diag=OUT/'diagnosis';backup=diag/'baseline';backup.mkdir(parents=True,exist_ok=True)
for rel in ['client_bridge.py','core/io/readers.py','wwwroot/preview.js']:
 p=backup/rel;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/rel,p)
p=OUT/'downloads'/'energy_2006_2019.xlsm';f=b.read_table(str(p));a=read_attributes(str(p),limit=2)
record={'observed':'Excel preview reads active sheet; preprocessing reads first sheet, both assume first row is header.', 'file':str(p),'default_analysis_fields':[str(x) for x in f.columns[:12]],'preview_fields':a['fields'][:12],'active_sheet_fields_match_analysis':a['fields']==[str(x) for x in f.columns], 'cheapest_control':{'sheet_name':'Raw Data','header_row_1based':5,'data_start_row_1based':8,'usecols':'A,E,G:H','numeric_rows_2007_2008':len(pd.read_excel(p,sheet_name='Raw Data',header=4,usecols='A,E,G:H').iloc[2:].dropna(subset=[2007,2008]))},'plan_1':'Add explicit workbook table extraction; unify default Excel reads to first sheet; do not guess headers or execute macros.','risk':'Wrong user-chosen rows/columns can change meaning; retain extraction parameters and source file. Formula values are cached, not recalculated.'}
(diag/'excel-root-cause.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(record,ensure_ascii=False,indent=2))
for stem in ['population','urban_population']:
 src=OUT/'downloads'/('wb_'+stem+'.zip');dest=OUT/'original'/'worldbank'/('wb_'+stem+'.xls');dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dest)
 x=pd.ExcelFile(dest);print('WB',stem,x.sheet_names)
 f=pd.read_excel(x,sheet_name='Data',header=None,nrows=6);print(f.iloc[:,:7].astype(str).to_json(orient='split'))
x=pd.ExcelFile(OUT/'downloads'/'tag_data_book.xlsm')
for s in ['Annual Parameters','A1.3.1']:
 f=pd.read_excel(x,sheet_name=s,header=None,nrows=45)
 data=[{'row':i+1,'cells':{str(j):str(v)[:65] for j,v in enumerate(r) if pd.notna(v)}} for i,r in f.iterrows() if i>=22]
 (diag/(s.replace('.','_')+'-rows.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
 print(s,json.dumps(data[:11],ensure_ascii=False))
