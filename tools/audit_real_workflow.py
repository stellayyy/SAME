"""Read-only audit of final experiment evidence and actual deliverables."""
import sys,json,hashlib,math,platform,zipfile,subprocess
from pathlib import Path
import numpy as np,pandas as pd,geopandas as gpd,shapely,pyogrio,pyproj
from PIL import Image
root=Path(__file__).resolve().parents[1];base=root/'docs/real-data-verification';final=base/'final-20261208';result=json.loads((final/'results.json').read_text(encoding='utf8'));manifest=json.loads((final/'source-manifest.json').read_text(encoding='utf8'));checks=[]
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def add(name,ok,**details):
 checks.append(dict(name=name,status='pass' if bool(ok) else 'fail',**details))
 if not ok:print('FAIL',name,details)
add('20_cases',len(result['cases'])==20 and all(x['status']=='pass' for x in result['cases']))
add('36_successful_runs',len(result['runs'])==36 and all(x['status']=='success' for x in result['runs']))
for c in manifest:
 add('original_hash_'+c['id'],sha(c['path'])==c['sha256'],sha256=c['sha256'],bytes=c['bytes'])
artifacts=set()
for r in result['runs']:
 for path in r['result']['artifacts'].values():
  if not path:continue
  p=Path(path);add('artifact_'+r['id']+'_'+p.name,p.exists() and p.stat().st_size>0);artifacts.add(str(p))
 if r['taskId'].endswith('_global'):
  p=Path(r['configuration']['data_path']);fields=r['configuration']['variables'];sys.path.insert(0,str(root));import client_bridge as bridge
  a=bridge.read_table(p)[fields].apply(pd.to_numeric,errors='coerce').to_numpy(float);a=a[np.isfinite(a).all(axis=1)];rank=pd.DataFrame(a).rank(method='average').to_numpy(float);expected=float(np.corrcoef(rank.T)[0,1]);actual=float(r['result']['metrics']['spearman']);add('spearman_'+r['id'],math.isclose(actual,expected,rel_tol=1e-8,abs_tol=1e-9),expected=expected,actual=actual)
 if r['taskId'].endswith('_gwr'):
  path=Path(r['result']['output_shp']);frame=gpd.read_file(path);n=int(r['result']['metrics']['samples']);add('gwr_rows_'+r['id'],len(frame)==n,rows=len(frame));cols=r['result']['local_columns'];add('gwr_local_columns_'+r['id'],all(len(v)==n and np.isfinite(np.asarray(v,float)).all() for v in cols.values()),columns=list(cols))
  for ext in ('.dbf','.shx','.prj'):add('shp_companion_'+r['id']+ext,path.with_suffix(ext).is_file())
  if '_kml_' in r['taskId']:
   source=gpd.read_file(r['configuration']['data_path']);xy_error=float(np.max(shapely.hausdorff_distance(source.geometry.to_numpy(),frame.geometry.to_numpy())));za=shapely.get_coordinates(source.geometry.to_numpy(),include_z=True)[:,2];zb=shapely.get_coordinates(frame.geometry.to_numpy(),include_z=True)[:,2]
   add('kml_export_xyz_'+r['id'],frame.geometry.has_z.all() and xy_error<1e-7 and np.isclose([np.min(za),np.max(za)],[np.min(zb),np.max(zb)]).all(),xy_hausdorff_max=xy_error,z_range=[float(np.min(zb)),float(np.max(zb))])
for city in ['atlanta','houston']:
 c=[x for x in result['cases'] if x['case'].startswith(city)]
 m=[x['global_metrics']['rmse'] for x in c];spread=max(m)-min(m);add('cross_format_global_'+city,spread<1e-6,rmse_spread=spread)
 local=[float(x['gwr_metrics']['local_r2_median']) for x in c if 'gwr_metrics' in x];add('cross_format_gwr_'+city,max(local)-min(local)<=.001,median_spread=max(local)-min(local))
host_before=json.loads((base/'diagnosis/before-build/client-host-hash.json').read_text(encoding='utf-8-sig'));add('client_host_unchanged',sha(root/'.runtime/client-host.json').upper()==host_before['Hash'])
licenses=base/'source-licenses';licenses.mkdir(exist_ok=True)
for tile in ('hw','ht'):
 with zipfile.ZipFile(base/'downloads'/('opmplc_gml3_'+tile+'.zip')) as z:
  for name in z.namelist():
   if name.lower().endswith(('licence.txt','readme.txt')):(licenses/(tile+'_'+Path(name).name)).write_bytes(z.read(name))
summary=dict(generated_at=__import__('datetime').datetime.now().isoformat(),counts=dict(pass_count=sum(x['status']=='pass' for x in checks),fail_count=sum(x['status']=='fail' for x in checks)),artifact_count=len(artifacts),checks=checks,environment=dict(python=sys.version,platform=platform.platform(),numpy=np.__version__,pandas=pd.__version__,geopandas=gpd.__version__,shapely=shapely.__version__,pyogrio=pyogrio.__version__,gdal=pyogrio.__gdal_version__,pyproj=pyproj.__version__),executable_sha256=sha(root/'SAME.Client.exe'))
(base/'final-audit.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps({k:summary[k] for k in ('counts','artifact_count','executable_sha256')},indent=2));sys.exit(1 if summary['counts']['fail_count'] else 0)
