import sys,json,zipfile,pandas as pd,pyogrio,geopandas as gpd,concurrent.futures
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from download_real_data import OUT,DOWNLOADS,fetch
extra={
 'wb_population.zip':'https://api.worldbank.org/v2/country/all/indicator/SP.POP.TOTL?downloadformat=excel',
 'wb_urban_population.zip':'https://api.worldbank.org/v2/country/all/indicator/SP.URB.TOTL?downloadformat=excel',
}
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(fetch,extra.items()))
(OUT/'wb-downloads.json').write_text(json.dumps(results,indent=2),encoding='utf8');print(json.dumps(results,indent=2))
for name in ('opmplc_gml3_hw.zip','opmplc_gml3_ht.zip'):
 with zipfile.ZipFile(DOWNLOADS/name) as z:
  for n in z.namelist():
   if n.endswith('.gml'):
    p=OUT/'original'/'os'/Path(n).name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(z.read(n))
    print(p.name,'layers',pyogrio.list_layers(p).tolist())
    f=gpd.read_file(p);print('default',len(f),f.crs,f.geom_type.value_counts().to_dict(),f.columns.tolist())
for name in extra:
 p=DOWNLOADS/name
 if not p.exists():continue
 with zipfile.ZipFile(p) as z:
  for n in z.namelist():
   if n.endswith('.xls') and not n.startswith('Metadata'):
    target=OUT/'original'/'worldbank'/Path(n).name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(z.read(n))
    print('WB',target.name,pd.ExcelFile(target).sheet_names)
for s in ['Annual Parameters','A1.3.1']:
 f=pd.read_excel(DOWNLOADS/'tag_data_book.xlsm',sheet_name=s,header=None,nrows=55)
 print('TAG',s)
 for idx,row in f.iterrows():
  if idx>20:
   vals=['%s:%s'%(j,str(v)[:30]) for j,v in enumerate(row) if pd.notna(v)]
   if vals:print(idx+1,' | '.join(vals)[:200])
