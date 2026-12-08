"""Network-sourced SAME import -> preprocess -> validation experiment (no synthetic inputs)."""
from __future__ import annotations
import argparse, csv, hashlib, json, math, os, platform, shutil, subprocess, sys, time, traceback
from datetime import datetime, timezone
from pathlib import Path
import geopandas as gpd
import numpy as np
import pandas as pd
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import client_bridge as bridge
BASE=ROOT/'docs/real-data-verification'
PY=ROOT/'.venv/Scripts/python.exe'
VECTOR={'.shp','.gpkg','.geojson','.kml','.kmz','.gml'}
METRICS=['me','mae','mse','rmse','mre','r2','slope','intercept','pearson','spearman']

def write(path,value):
 path.parent.mkdir(parents=True,exist_ok=True)
 path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False,default=str),encoding='utf8')

def require(value,message):
 if not value:raise AssertionError(message)

def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def case_list():
 cases=[]
 for place,stem,fields,crs in [('atlanta_hom','atl_hom',['HR7983','HR8995'],'EPSG:26916'),('houston_hom','hou_hom',['HR8187','HR9195'],'EPSG:26915')]:
  for ext in ['shp','gpkg','geojson','kml','csv','xlsx']:
   cases.append(dict(id=place+'_'+ext,format=ext,path=str(BASE/'original'/place/(stem+'.'+ext)),fields=fields,key='FIPS',crs=crs,title=place,
    source_url='https://geodacenter.github.io/data-and-lab/data/'+place+'.zip',license='GeoDa Center sample data; original attribution retained in package metadata',
    purpose='Across-period comparison of homicide rates; no independent accuracy or holdout claim.'))
 for tile in ['HW','HT']:
  cases.append(dict(id='os_'+tile+'_gml',format='gml',path=str(BASE/'original/os'/(tile+'.gml')),fields=['featureCode'],key='gml_id',crs='EPSG:27700',title='OS OpenMap Local '+tile,
   source_url=f'https://api.os.uk/downloads/v1/products/OpenMapLocal/downloads?area={tile}&format=GML&subformat=3&redirect',license='OS OpenData / Open Government Licence; see downloaded package licence.txt',
   category='featureCode',purpose='Building first-layer geometry after repair/reprojection versus original; transformation consistency.'))
 for name,cat in [('nhc_cone','stormName'),('nhc_wind','Name')]:
  filename='AL112017_020adv_CONE.kmz' if name=='nhc_cone' else 'AL112017_forecastradii_020adv.kmz'
  cases.append(dict(id=name+'_kmz',format='kmz',path=str(BASE/'downloads'/(name+'.kmz')),fields=[cat],key=cat,crs='EPSG:32620',category=cat,title=name,
   source_url='https://www.nhc.noaa.gov/gis/examples/'+filename,license='NOAA/NHC public data; source attribution retained',
   purpose='2017 Irma advisory #20 forecast polygons; transformation consistency, not forecast accuracy.'))
 for name,indicator in [('population','SP.POP.TOTL'),('urban_population','SP.URB.TOTL')]:
  cases.append(dict(id='wb_'+name+'_xls',format='xls',path=str(BASE/'original/worldbank'/('wb_'+name+'.xls')),fields=['2020','2021'],key='Country Code',title='World Bank '+indicator,
   source_url=f'https://api.worldbank.org/v2/country/all/indicator/{indicator}?downloadformat=excel',license='World Bank datasets generally CC BY 4.0; indicator sources and exceptions apply',
   layout=dict(sheetName='Data',headerRow=4,firstDataRow=5,usecols='A:B,BM:BN'),
   purpose='2020 versus 2021 population values across country and aggregate rows; no independent accuracy or GWR claim.'))
 cases += [dict(id='uk_energy_xlsm',format='xlsm',path=str(BASE/'downloads/energy_2006_2019.xlsm'),fields=['2007','2008'],key='NUTS4 (found in 2005 data)',title='UK sub-national energy',
  source_url='https://assets.publishing.service.gov.uk/media/61c36a48e90e07196d2b8373/Sub-national_electricity_and_gas_consumption_statistics_analysis_tool_2006-2019.xlsm',license='UK Open Government Licence; workbook attribution retained',
  layout=dict(sheetName='Raw Data',headerRow=5,firstDataRow=8,usecols='A,E,G:H'),purpose='Domestic electricity meter counts, 2007 versus 2008; includes historic boundary changes and aggregate rows.'),
 dict(id='uk_transport_xlsm',format='xlsm',path=str(BASE/'downloads/tag_data_book.xlsm'),fields=['Perceived','Market'],key='Mode',title='UK DfT TAG data book',
  source_url='https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm',license='UK Open Government Licence; workbook attribution retained',
  layout=dict(sheetName='A1.3.1',headerRow=26,firstDataRow=28,lastDataRow=42,usecols='A,E:F'),purpose='Working-time perceived versus market costs by travel mode, cached values; tax conversion creates a definitional relationship, not independent evidence.')]
 return cases

class Experiment:
 def __init__(self,out,cases):
  self.out=out;self.project=out/'project';self.cases=cases;self.results=[];self.runs=[];self.tasks=[];self.history=[];self.steps={}
  require(out.resolve().is_relative_to(ROOT), 'Keep experimental projects inside SAME-main')
  require(not out.exists(), 'Choose a new output directory; existing evidence is protected')
  out.mkdir(parents=True,exist_ok=False)
  self.call('setup','create',dict(name='真实数据全流程试验'),timeout=90)
 def call(self,case,op,payload,timeout=180):
  n=self.steps.get(case,0)+1;self.steps[case]=n
  folder=self.out/'evidence'/case/f'{n:02}-{op}';folder.mkdir(parents=True,exist_ok=True)
  payload={'project':str(self.project),**payload};write(folder/'request.json',payload)
  started=time.perf_counter()
  proc=subprocess.run([str(PY),'-X','utf8',str(ROOT/'client_bridge.py'),op],input=json.dumps(payload,ensure_ascii=False),text=True,encoding='utf8',capture_output=True,cwd=ROOT,timeout=timeout)
  (folder/'stderr.log').write_text(proc.stderr,encoding='utf8');(folder/'stdout.log').write_text(proc.stdout,encoding='utf8')
  write(folder/'execution.json',dict(seconds=time.perf_counter()-started,returncode=proc.returncode))
  require(proc.returncode==0,'Bridge process exit '+str(proc.returncode))
  result=json.loads(proc.stdout,parse_constant=lambda x: (_ for _ in ()).throw(ValueError('Nonstandard JSON: '+x)))
  write(folder/'response.json',result)
  require('error' not in result,str(result.get('error')))
  if op=='run':
   self.runs.append(result);self.tasks.append(payload['task'])
   require(result.get('status')=='success',str(result.get('error') or result))
   artifacts=result['result']['artifacts'];require('report' in artifacts,'Missing HTML report')
   for label,path in artifacts.items():
    if not path:continue
    p=Path(path);require(p.is_file(),f'Missing artifact {label}: {p}');require(p.stat().st_size>0,'Empty artifact '+str(p))
    if p.suffix=='.png':
     with Image.open(p) as image:image.verify()
    elif p.suffix=='.json':json.loads(p.read_text(encoding='utf8'))
   return result
  if op=='preprocess':
   self.history.append(dict(id=f'{case}-{n}',category='geometry' if any(x.get('kind')=='geometry' for x in result.get('data',[])) else 'attribute',tool=payload['task']['tool'],inputNames=[],outputNames=[x['name'] for x in result.get('data',[])],outputs=result.get('data',[]),createdAt=datetime.now(timezone.utc).isoformat(),status='complete',details=result.get('details',{}),message=result.get('message','')))
  return result
 def pp(self,case,tool,sources,**options):
  return self.call(case,'preprocess',dict(task=dict(tool=tool,dataIds=[s['id'] for s in sources],outputName=case+'_'+str(self.steps.get(case,0)),**options)))
 def run(self,case,name,kind,sources,fields,selected,outputs,**options):
  task=dict(id=case+'_'+name,name=case+' · '+name,kind=kind,dataIds=[s['id'] for s in sources],fields=fields,selected=selected,outputs=outputs,**options)
  return self.call(case,'run',dict(task=task),timeout=300)
 def oracle(self,source,fields,run):
  frame=bridge.read_table(source['path']);values=frame[fields].apply(pd.to_numeric,errors='coerce').to_numpy(float);valid=np.isfinite(values).all(axis=1);y,x=values[valid].T;d=y-x;m=run['result']['metrics']
  expected={'samples':len(y),'me':np.mean(d),'mae':np.mean(abs(d)),'mse':np.mean(d*d),'rmse':np.sqrt(np.mean(d*d)),'mre':np.mean(abs(d[abs(x)>1e-12])/abs(x[abs(x)>1e-12]))}
  xc=x-x.mean();yc=y-y.mean();slope=np.dot(xc,yc)/np.dot(xc,xc);corr=np.dot(xc,yc)/np.sqrt(np.dot(xc,xc)*np.dot(yc,yc))
  expected.update(r2=corr*corr,slope=slope,intercept=y.mean()-slope*x.mean(),pearson=corr)
  for key,value in expected.items():require(key in m and m[key] is not None and np.isclose(float(m[key]),value,rtol=1e-8,atol=1e-9),f'Independent numerical check failed for {key}: {m.get(key)} versus {value}')
  return {k:float(v) if k!='samples' else int(v) for k,v in expected.items()}
 def case(self,c,skip_gwr=False):
  cid=c['id'];r=dict(case=cid,format=c['format'],title=c['title'],status='running',started_at=datetime.now().isoformat(),source_url=c['source_url'],purpose=c['purpose']);started=time.perf_counter()
  print('START',cid,flush=True)
  try:
   path=Path(c['path']);r['original_sha256']=digest(path)
   payload=self.call(cid,'import',dict(paths=[str(path)]));require(not payload.get('errors'),str(payload.get('errors')));src=payload['data'][0];r['source']=src
   frame=bridge.read_table(src['path']);r['raw_rows']=len(frame)
   if c.get('layout'):
    normalized=self.pp(cid,'表格结构整理',[src],tableLayout=c['layout']);src=normalized['data'][0];frame=bridge.read_table(src['path']);r['table_layout']=normalized['details'];r['normalized_rows']=len(frame)
   fields=c['fields'];before=frame[fields].replace(r'^\s*$',np.nan,regex=True).notna().all(axis=1).sum()
   missing=self.pp(cid,'缺失值筛选',[src],fields=fields);src=missing['data'][0];r['missing_values']=missing['details'];require(missing['details']['retained_rows']==int(before),'Unexpected missing filter row count')
   if c['format'] in {x[1:] for x in VECTOR}:
    raw=payload['data'][0];raw_frame=bridge.read_table(raw['path']);r['crs_before']=str(raw_frame.crs)
    repair=self.pp(cid,'矢量修复',[src]);src=repair['data'][0];r['repair']=repair['details']
    reproject=self.pp(cid,'坐标系转换',[src],targetCrs=c['crs']);src=reproject['data'][0];r['reproject']=reproject['details']
    final=bridge.read_table(src['path']);require(final.crs.to_epsg()==int(c['crs'].split(':')[1]),'Wrong projected CRS');require(final.geometry.is_valid.all() and (~final.geometry.is_empty).all(),'Invalid output geometry')
    preview=self.call(cid,'vectorPreview',dict(task={'dataIds':[src['id']]}));r['preview']=preview
    with Image.open(preview['path']) as image:image.verify()
    cat=c.get('category') or 'STATE_NAME';vals=sorted(set(final[cat].dropna().astype(str)))
    geometry=self.run(cid,'geometry','geometry',[raw,src],[cat,cat],['matched_pairs','a_match_rate','b_match_rate','median_polygon_iou','median_centroid_distance_m','median_abs_relative_area_error','median_abs_relative_perimeter_error','gw_polygon_iou'],['figures'],geometry=dict(mappings=[dict(enabled=True,a_value=x,b_value=x,label=x) for x in vals],crs=c['crs'],thresholds='0.1,0.5,0.9',minimumArea=0,bandwidth=500000,radius=3))
    m=geometry['result']['metrics'];require(m['median_polygon_iou']>=0.999999,'Geometry changed after preprocessing');require(m['a_match_rate']>=0.999999 and m['b_match_rate']>=0.999999,'Missing matched geometries');r['geometry_run']=geometry['id'];r['geometry_metrics']=m
   if len(fields)>=2:
    run=self.run(cid,'global','attribute',[src,src],fields,METRICS,['scatter']);r['global_run']=run['id'];r['global_metrics']=run['result']['metrics'];r['numerical_oracle']=self.oracle(src,fields,run)
    if not skip_gwr and c['format'] in ('shp','gpkg','geojson','kml'):
     gwr=self.run(cid,'gwr','attribute',[src,src],fields,['r2','pearson','local_r2','coefficient','local_corr','lrmse'],['error_hist','local_r2_hist','coefficient_hist','local_maps'],bandwidth=dict(strategy='指定单值',kernel='双平方核',neighborhood='自适应邻居数',single=35,crs=c['crs'],p=2,theta=0))
     m=gwr['result']['metrics'];require(m.get('local_r2_median') is not None and math.isfinite(float(m['local_r2_median'])),'Missing finite local R2');r['gwr_run']=gwr['id'];r['gwr_metrics']=m
     output=gwr['result'].get('output_shp');require(output and Path(output).is_file(),'Missing GWR vector result');r['gwr_output_rows']=len(gpd.read_file(output));require(r['gwr_output_rows']==r['numerical_oracle']['samples'],'GWR row count mismatch')
   r['output_source']=src;r['final_rows']=len(bridge.read_table(src['path']));require(digest(path)==r['original_sha256'],'Original modified');r['status']='pass'
  except Exception as e:
   r['status']='fail';r['error']=repr(e);r['traceback']=traceback.format_exc()
   print('FAIL',cid,repr(e),flush=True)
  r['seconds']=round(time.perf_counter()-started,3);self.results.append(r);self.checkpoint();print(r['status'].upper(),cid,r['seconds'],flush=True)
 def checkpoint(self):
  write(self.out/'results.json',dict(created_at=datetime.now().isoformat(),cases=self.results,runs=self.runs,case_count=len(self.cases)))
  with (self.out/'results.csv').open('w',encoding='utf-8-sig',newline='') as f:
   writer=csv.DictWriter(f,fieldnames=['case','format','title','status','raw_rows','normalized_rows','final_rows','seconds','global_run','geometry_run','gwr_run','error'],extrasaction='ignore');writer.writeheader();writer.writerows(self.results)
 def finish(self):
  state=dict(tasks=self.tasks,runs=self.runs,preprocessHistory=self.history,activeTaskId=self.tasks[0]['id'] if self.tasks else '',currentDataId='',activeReportId=self.runs[0]['id'] if self.runs else '')
  self.call('finish','save',dict(state=state));loaded=self.call('finish','load',{});write(self.out/'reloaded-project.json',loaded)
  self.checkpoint()
  print('TOTAL',len(self.results),'PASS',sum(x['status']=='pass' for x in self.results),'FAIL',sum(x['status']=='fail' for x in self.results),flush=True)

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--cases',nargs='*');parser.add_argument('--out',type=Path);parser.add_argument('--skip-gwr',action='store_true');args=parser.parse_args()
 cases=case_list();cases=[c for c in cases if not args.cases or c['id'] in args.cases]
 out=args.out or BASE/('run-'+datetime.now().strftime('%Y%m%d-%H%M%S'));exp=Experiment(out,cases)
 write(out/'source-manifest.json',[{**c,'sha256':digest(c['path']),'bytes':Path(c['path']).stat().st_size} for c in cases])
 write(out/'environment.json',dict(python=sys.version,platform=platform.platform(),geopandas=gpd.__version__,pandas=pd.__version__,numpy=np.__version__,rscript=bridge.rscript_path('')))
 for case in cases:exp.case(case,args.skip_gwr)
 exp.finish()
 return 0 if all(r['status']=='pass' for r in exp.results) else 1
if __name__=='__main__':sys.exit(main())
