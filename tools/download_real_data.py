from pathlib import Path
import urllib.request, json, hashlib, concurrent.futures, zipfile
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'docs'/'real-data-verification'
DOWNLOADS=OUT/'downloads'
URLS={
 'atlanta_hom.zip':'https://geodacenter.github.io/data-and-lab/data/atlanta_hom.zip',
 'houston_hom.zip':'https://geodacenter.github.io/data-and-lab/data/houston_hom.zip',
 'energy_2006_2019.xlsm':'https://assets.publishing.service.gov.uk/media/61c36a48e90e07196d2b8373/Sub-national_electricity_and_gas_consumption_statistics_analysis_tool_2006-2019.xlsm',
 'tag_data_book.xlsm':'https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm',
}
def fetch(item):
 name,url=item
 target=DOWNLOADS/name
 try:
  if not target.exists():
   req=urllib.request.Request(url,headers={'User-Agent':'SAME-format-verification/1.0'})
   with urllib.request.urlopen(req,timeout=45) as r: content=r.read()
   target.write_bytes(content)
  content=target.read_bytes()
  result=dict(file=name,url=url,bytes=len(content),sha256=hashlib.sha256(content).hexdigest())
  if name.endswith('.zip'):
   with zipfile.ZipFile(target) as z: result['members']=z.namelist()
  return result
 except Exception as e:return dict(file=name,url=url,error=repr(e))
if __name__=='__main__':
 DOWNLOADS.mkdir(parents=True,exist_ok=True)
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool: results=list(pool.map(fetch,URLS.items()))
 (OUT/'initial-downloads.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps(results,ensure_ascii=False,indent=2))
