import sys,json,geopandas as gpd,pandas as pd,zipfile,openpyxl
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import client_bridge as b
OUT=Path('docs/real-data-verification')
summary=[]
for p in list((OUT/'original').rglob('*.kml'))+list((OUT/'downloads').glob('*.kmz')):
 try:
  import pyogrio
  layers=pyogrio.list_layers(p).tolist();f=b.read_table(str(p))
  d=dict(file=str(p),layers=layers,rows=len(f),crs=str(f.crs),fields=f.columns.tolist(),preview=f.drop(columns='geometry').head(2).astype(str).to_dict('records'))
  print(p.name,'layers',layers,'rows',len(f),'fields',f.columns.tolist())
  print(json.dumps(d['preview'],ensure_ascii=False)[:900])
  summary.append(d)
 except Exception as e:print(p.name,repr(e))
for name,sheets in {'tag_data_book.xlsm':['A1.3.1','Annual Parameters'],'electricity_2003_2004.xls':None}.items():
 p=OUT/'downloads'/name;x=pd.ExcelFile(p);print(name,x.sheet_names)
 for s in sheets or x.sheet_names[:2]:
  f=pd.read_excel(x,sheet_name=s,header=None,nrows=52)
  print('SHEET',s,'shape',f.shape)
  for i,row in f.iterrows():
   if i>20 or name.startswith('electricity'):
    v=['%s:%s'%(j,str(v)[:45]) for j,v in enumerate(row[:15]) if pd.notna(v)]
    if v:print(i+1,' | '.join(v))
(OUT/'raw-schema-inspection.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
