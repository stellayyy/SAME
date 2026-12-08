"""Regression for text numeric fields and nonfinite filtering in both R GWR entries."""
import sys,json,math,traceback,argparse
from datetime import datetime
from pathlib import Path
import geopandas as gpd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core.algorithms.r_runner import RRunner
from core.diagnostics import AlgorithmExecutionError
root=Path(__file__).resolve().parents[1];base=root/'docs/real-data-verification';parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path);args=parser.parse_args();out=args.out or base/('gwr-edge-'+datetime.now().strftime('%Y%m%d-%H%M%S'));out=out.resolve();assert out.is_relative_to(root);out.mkdir(parents=True,exist_ok=False)
config=json.loads((base/'diagnosis/gwr-numeric-fixed/stdout.json').read_text(encoding='utf8'))['configuration'];frame=gpd.read_file(config['data_path']);field=config['variables'][0]
checks=[]
for mode in ['mixed','all_invalid']:
 f=frame.copy();f[field]=f[field].astype(str)
 if mode=='mixed':f.loc[0,field]='not-a-number';f.loc[1,field]='Inf'
 else:f[field]='not-a-number'
 path=out/(mode+'.gpkg');f.to_file(path,driver='GPKG');c={**config,'data_path':str(path),'output_dir':str(out/mode),'write_shp':False,'write_figures':False,'bandwidths':[35]};Path(c['output_dir']).mkdir()
 for script in ['gwr_attribute.R','gwr_bandwidth.R']:
  name=mode+'_'+script;output=out/(name+'.json')
  try:
   result=RRunner(root/'core/algorithms/scripts/attribute'/script,r'C:\Program Files\R\R-4.5.3\bin\Rscript.exe').run(c,output)
   assert mode=='mixed','Expected invalid sample rejection'
   if script=='gwr_attribute.R':
    assert int(result['metrics']['samples'])==88 and int(result['metrics']['dropped'])==2,result['metrics']
    assert result['columns']['local_r2'][:2]==[None,None],'Original index alignment'
   else:assert len(result['curve'])==1 and math.isfinite(float(result['curve'][0]['aicc']))
   check=dict(name=name,status='pass',output=str(output),details='2 invalid/nonfinite rows excluded; valid model retained')
  except AlgorithmExecutionError as e:
   if mode=='all_invalid' and '有效样本不足' in str(e):check=dict(name=name,status='pass',details=str(e),expected_rejection=True)
   else:check=dict(name=name,status='fail',error=repr(e),traceback=traceback.format_exc())
  except Exception as e:check=dict(name=name,status='fail',error=repr(e),traceback=traceback.format_exc())
  checks.append(check);(out/'checks.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf8');print(check['status'].upper(),name,check.get('error',''),flush=True)
sys.exit(0 if all(x['status']=='pass' for x in checks) else 1)
