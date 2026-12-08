import sys, json, zipfile, concurrent.futures, urllib.request, re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from download_real_data import OUT, DOWNLOADS, fetch
extra={
 'states.gml':'https://ahocevar.com/geoserver/wfs?service=WFS&version=1.0.0&request=GetFeature&typeName=topp:states&outputFormat=GML2',
 'countries.gml':'https://ahocevar.com/geoserver/wfs?service=WFS&version=1.0.0&request=GetFeature&typeName=ne:ne_10m_admin_0_countries&outputFormat=GML2',
 'state_population.xls':'https://www2.census.gov/programs-surveys/popest/tables/2000-2010/intercensal/state/st-est00int-01.xls',
}
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool: results=list(pool.map(fetch,extra.items()))
(OUT/'extra-downloads.json').write_text(json.dumps(results,indent=2),encoding='utf8')
print(json.dumps(results,indent=2))
for name,url in {'nhc':'https://www.nhc.noaa.gov/gis/','census':'https://www2.census.gov/programs-surveys/popest/tables/2000-2010/intercensal/state/','energy':'https://www.data.gov.uk/dataset/480984d5-13d7-48b1-93c8-2a0871ef5543/sub-national-electricity-consumption'}.items():
 try:
  text=urllib.request.urlopen(url,timeout=30).read().decode('utf8',errors='replace')
  (OUT/(name+'-source.html')).write_text(text,encoding='utf8')
  links=re.findall(r'href=[\"\']([^\"\']+)[\"\']',text)
  print(name,[x for x in links if '.kmz' in x or '.xls' in x])
 except Exception as e:print(name,repr(e))
for package in ('atlanta_hom','houston_hom'):
 folder=OUT/'original'/package
 with zipfile.ZipFile(DOWNLOADS/(package+'.zip')) as z:
  for info in z.infolist():
   if info.filename.startswith(package+'/') and '/__' not in info.filename and not info.is_dir():
    target=folder/Path(info.filename).name
    if target.suffix in ('.csv','.shp','.shx','.dbf','.prj','.gpkg','.geojson','.xlsx','.kml','.html'):
     target.parent.mkdir(parents=True,exist_ok=True)
     target.write_bytes(z.read(info))
import geopandas as gpd,openpyxl,pandas as pd
for p in (OUT/'original').rglob('*.shp'):
 f=gpd.read_file(p);print(p.name,len(f),f.crs,f.columns.tolist());print(f.drop(columns='geometry').head(2).to_json())
for name in ('energy_2006_2019.xlsm','tag_data_book.xlsm'):
 p=DOWNLOADS/name
 w=openpyxl.load_workbook(p,read_only=True,data_only=True)
 print(name,[(s.title,s.max_row,s.max_column,s.sheet_state) for s in w.worksheets])
 for s in w.worksheets:
  if 'Data' in s.title or 'data' in s.title or 'A1.3' in s.title:
   print(s.title,list(s.iter_rows(max_row=12,max_col=12,values_only=True)))
 w.close()
