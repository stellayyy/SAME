import urllib.request,re,concurrent.futures,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from download_real_data import OUT,DOWNLOADS,fetch
urls=['https://www.gov.uk/government/statistical-data-sets/gas-sales-and-numbers-of-customers-by-region-and-local-authority','https://www.data.gov.uk/dataset/ae882722-73f5-4c5b-8e02-6a32f120c347/regional-and-local-authority-gas-consumption-statistics','https://www.gov.uk/government/statistical-data-sets/regional-and-local-authority-electricity-consumption-statistics']
for u in urls:
 try:
  text=urllib.request.urlopen(u,timeout=30).read().decode('utf8',errors='replace')
  links=re.findall(r'href=[\"\']([^\"\']+)[\"\']',text)
  links=[x for x in links if x.lower().endswith('.xls')]
  print(u,links)
  if links:
   result=fetch(('gas_historical.xls' if 'gas' in u else 'electricity_historical.xls',links[-1]));print(result)
   (OUT/'last-xls-download.json').write_text(json.dumps(result,indent=2),encoding='utf8')
 except Exception as e:print(repr(e))
