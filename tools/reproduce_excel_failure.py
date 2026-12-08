import sys,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'docs/real-data-verification';P=OUT/'diagnosis/raw-excel-project'
def call(op,payload):
 p=subprocess.run([str(ROOT/'.venv/Scripts/python.exe'),'-X','utf8',str(ROOT/'client_bridge.py'),op],input=json.dumps(payload,ensure_ascii=False),text=True,encoding='utf8',capture_output=True,cwd=ROOT)
 return {'stdout':p.stdout,'stderr':p.stderr,'returncode':p.returncode}
r=[]
if not P.exists():r.append(call('create',{'project':str(P),'name':'raw-excel-diagnosis'}))
x=call('import',{'project':str(P),'paths':[str(OUT/'downloads/energy_2006_2019.xlsm')]});r.append(x);s=json.loads(x['stdout'])['data'][0]
r.append(call('preprocess',{'project':str(P),'task':{'tool':'缺失值筛选','dataIds':[s['id']],'fields':['2007','2008'],'outputName':'raw_failure'}}))
(OUT/'diagnosis/raw-excel-failure.json').write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf8');print(r[-1]['stdout'])
