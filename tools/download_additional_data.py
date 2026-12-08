import sys,json,concurrent.futures,urllib.request,zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from download_real_data import OUT,DOWNLOADS,fetch
extra={
 'nhc_cone.kmz':'https://www.nhc.noaa.gov/gis/examples/AL112017_020adv_CONE.kmz',
 'nhc_wind.kmz':'https://www.nhc.noaa.gov/gis/examples/AL112017_forecastradii_020adv.kmz',
 'electricity_2003_2004.xls':'https://assets.publishing.service.gov.uk/media/63626d0de90e0705a7012923/Experimental_regional_and_local_authority_electricity_consumption_statistics_2003_and_2004.xls',
 'gas_2003_2004.xls':'https://assets.publishing.service.gov.uk/media/5a7f19b9ed915d74e33f44eb/Experimental_regional_and_local_authority_gas_consumption_statistics_2003_and_2004.xls',
 'topp_states.gml':'https://demo.geo-solutions.it/geoserver/wfs?service=WFS&version=1.0.0&request=GetFeature&typeName=topp:states&outputFormat=GML2',
 'fossgis_states.gml':'https://ows.mundialis.de/geoserver/wfs?service=WFS&version=1.0.0&request=GetFeature&typeName=TOPO-WMS:OSM-Overlay-WMS&maxFeatures=5',
 'os_products.json':'https://api.os.uk/downloads/v1/products/OpenMapLocal/downloads',
}
with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool: results=list(pool.map(fetch,extra.items()))
(OUT/'additional-downloads.json').write_text(json.dumps(results,indent=2),encoding='utf8')
print(json.dumps(results,indent=2))
for p in DOWNLOADS.glob('nhc*.kmz'):
 with zipfile.ZipFile(p) as z:print(p.name,z.namelist())
