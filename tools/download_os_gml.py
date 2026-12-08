import json,urllib.request,re,concurrent.futures,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from download_real_data import OUT,DOWNLOADS,fetch
items=json.loads((DOWNLOADS/'os_products.json').read_text())
gml=sorted([i for i in items if 'GML' in i['format']],key=lambda a:a['size'])
print('GML tiles',[(i['area'],i['size'],i['fileName']) for i in gml[:12]])
extras={i['fileName']:i['url'] for i in gml if i['area'] in ('HW','HT')}
for name,url in {'gas':'https://www.data.gov.uk/dataset/6d9c276e-7d9e-4d74-af37-f0093b05f43d/sub-national-gas-consumption','gas-gov':'https://www.gov.uk/government/collections/sub-national-gas-consumption-data'}.items():
 try:
  text=urllib.request.urlopen(url,timeout=30).read().decode('utf8',errors='replace')
  (OUT/(name+'-source.html')).write_text(text,encoding='utf8')
  links=re.findall(r'href=[\"\']([^\"\']+)[\"\']',text)
  print(name,[x for x in links if '.xls' in x or ('experimental' in x.lower())])
 except Exception as e:print(name,repr(e))
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool: results=list(pool.map(fetch,extras.items()))
(OUT/'os-downloads.json').write_text(json.dumps(results,indent=2),encoding='utf8')
print(json.dumps(results,indent=2))
