"""Supplement real-data checks: matched keys, KML bandwidth search, Excel layout consistency."""
import sys,json,math,time,traceback,argparse
from datetime import datetime
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from verify_real_workflow import Experiment,case_list,BASE,ROOT,require,write,digest,bridge,pd
from core.io.excel import read_excel_frame

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path);args=parser.parse_args()
 out=args.out or BASE/('supplement-'+datetime.now().strftime('%Y%m%d-%H%M%S'));cases=case_list();by={c['id']:c for c in cases};exp=Experiment(out,[]);checks=[]
 def record(name,fn):
  start=time.perf_counter()
  try: details=fn();r=dict(name=name,status='pass',details=details)
  except Exception as e:r=dict(name=name,status='fail',error=repr(e),traceback=traceback.format_exc())
  r['seconds']=round(time.perf_counter()-start,3);checks.append(r);write(out/'checks.json',checks);print(r['status'].upper(),name,flush=True)
 def import_case(cid):return exp.call(cid,'import',dict(paths=[by[cid]['path']]))['data'][0]
 for city,ext1,ext2 in [('atlanta','shp','kml'),('houston','gpkg','geojson')]:
  def paired(city=city,ext1=ext1,ext2=ext2):
   ids=[city+'_hom_'+x for x in (ext1,ext2)];sources=[import_case(x) for x in ids];c=by[ids[0]]
   filtered=[]
   for i,s in enumerate(sources):filtered.append(exp.pp('paired_'+city+'_'+str(i),'缺失值筛选',[s],fields=[c['fields'][i]])['data'][0])
   run=exp.run('paired_'+city,'key_join','attribute',filtered,c['fields'],['r2','pearson','me','mae','mse','rmse','mre','slope','intercept'],['scatter'],joinKeys=[c['key']]*2)
   a=bridge.read_table(filtered[0]['path']);b=bridge.read_table(filtered[1]['path']);matched=a[[c['key'],c['fields'][0]]].merge(b[[c['key'],c['fields'][1]]],on=c['key'],validate='one_to_one')
   expected=matched[c['fields']].apply(pd.to_numeric,errors='raise').astype('float64');m=run['result']['metrics'];require(int(m['samples'])==len(matched),'Join count mismatch')
   paired=pd.read_csv(run['configuration']['data_path']);import numpy as np
   require(np.allclose(paired[['reference_Y','comparison_X']].to_numpy(float),expected.to_numpy(float),rtol=np.finfo(np.float32).eps,atol=1e-12),'Joined source values mismatch')
   require(math.isclose(float(m['rmse']),float(np.sqrt(np.mean((paired.reference_Y.to_numpy(float)-paired.comparison_X.to_numpy(float))**2))),rel_tol=1e-9),'Joined RMSE mismatch')
   require(run['configuration']['join_summary']['unmatched_reference']==0,'Unexpected unmatched key')
   return dict(run=run['id'],join=run['configuration']['join_summary'],metrics=m,source_value_tolerance='float32 epsilon (1.1920929e-7); metrics checked at 1e-9 on paired CSV')
  record('key_join_'+city,paired)
 def bandwidth():
  c=by['atlanta_hom_kml'];s=import_case(c['id']);s=exp.pp('bw','矢量修复',[s])['data'][0]
  run=exp.run('bw','search','attribute',[s,s],c['fields'],['r2','local_r2','coefficient','local_corr','lrmse'],['local_r2_hist','coefficient_hist','local_maps'],bandwidth=dict(strategy='搜索区间',kernel='双平方核',neighborhood='自适应邻居数',min=30,max=40,step=5,crs=c['crs'],p=2,theta=0))
  curve=run['result']['bandwidth_search'];require(curve['status']=='success','Search status');require(len(curve['curve'])==3,'Expected 3 bandwidth candidates')
  require(all(row.get('aicc') is not None and math.isfinite(float(row['aicc'])) for row in curve['curve']),'Nonfinite candidate')
  best=min(curve['curve'],key=lambda row:float(row['aicc']));require(run['configuration']['bandwidth']==best['bandwidth'],'Wrong selected bandwidth')
  return dict(run=run['id'],selected_bandwidth=best['bandwidth'],curve=curve['curve'],metrics=run['result']['metrics'])
 record('kml_bandwidth_search',bandwidth)
 for cid in ['wb_population_xls','uk_energy_xlsm','uk_transport_xlsm']:
  def excel(cid=cid):
   c=by[cid];s=import_case(cid);layout=c['layout'];before=digest(c['path']);result=exp.pp(cid,'表格结构整理',[s],tableLayout=layout);f=bridge.read_table(result['data'][0]['path'])
   require(all(field in f for field in c['fields']),'Extracted field missing');require(before==digest(c['path']),'Workbook changed')
   from core.io.readers import read_attributes
   raw=read_excel_frame(c['path']);attrs=read_attributes(c['path']);require(list(raw.columns)==list(attrs['fields']),'Default reader column mismatch')
   return dict(rows=len(f),fields=list(f.columns),layout=layout,default_columns_consistent=True,source_unchanged=True)
  record('excel_structure_'+cid,excel)
 def invalid():
  c=by['uk_energy_xlsm'];rejected=[]
  for args in [dict(header_row=5,first_data_row=4),dict(header_row=2.5),dict(usecols='A;B'),dict(header_row=5,first_data_row=8,last_data_row=7)]:
   try:read_excel_frame(c['path'],**args)
   except ValueError as e:rejected.append(str(e))
  require(len(rejected)==4,'Invalid layout accepted');return dict(rejected=rejected)
 record('excel_invalid_ranges',invalid)
 exp.finish();return 0 if all(x['status']=='pass' for x in checks) else 1
if __name__=='__main__':sys.exit(main())
