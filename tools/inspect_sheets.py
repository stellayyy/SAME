import json,openpyxl,pandas as pd
from pathlib import Path
p=Path('docs/real-data-verification/downloads')
a=json.loads((p/'os_products.json').read_text())
print('OS',str(a)[:4000])
for name in ['energy_2006_2019.xlsm','tag_data_book.xlsm','electricity_2003_2004.xls']:
 x=pd.ExcelFile(p/name)
 print(name,'sheets',x.sheet_names)
 sheets=['Raw Data'] if name.startswith('energy') else (['A1.3.1','A1.3.2','Economics'] if name.startswith('tag') else x.sheet_names[:3])
 for s in sheets:
  if s not in x.sheet_names:continue
  f=pd.read_excel(x,sheet_name=s,header=None,nrows=65).iloc[:,:14]
  print('SHEET',s)
  for idx,row in f.iterrows():
   vals=['%s:%s'%(col,str(v)[:64]) for col,v in enumerate(row) if pd.notna(v)]
   if vals:print(idx+1,' | '.join(vals))
