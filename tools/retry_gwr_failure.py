import sys,json,subprocess,time
from pathlib import Path
root=Path(__file__).resolve().parents[1];out=root/'docs/real-data-verification';payload=json.loads((out/'gwr-pilot-20261208/evidence/atlanta_hom_kml/08-run/request.json').read_text(encoding='utf8'))
p=subprocess.run([str(root/'.venv/Scripts/python.exe'),'-X','utf8',str(root/'client_bridge.py'),'run'],input=json.dumps(payload,ensure_ascii=False),capture_output=True,text=True,encoding='utf8',timeout=300,cwd=root)
folder=out/'diagnosis/gwr-numeric-fixed';folder.mkdir(exist_ok=True)
(folder/'stdout.json').write_text(p.stdout,encoding='utf8');(folder/'stderr.log').write_text(p.stderr,encoding='utf8');r=json.loads(p.stdout)
print(json.dumps({'status':r.get('status'),'error':r.get('error'),'metrics':r.get('result',{}).get('metrics'),'run':r.get('id')},ensure_ascii=False,indent=2))
sys.exit(0 if r.get('status')=='success' else 1)
