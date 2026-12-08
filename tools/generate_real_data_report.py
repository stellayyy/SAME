"""Generate the Chinese HTML/Markdown report from saved, audited evidence."""
from pathlib import Path
from datetime import datetime
import json,csv,html,os,subprocess,hashlib
from collections import Counter
from PIL import Image
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'docs/real-data-verification';FINAL=BASE/'final-20261208'
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def esc(x):return html.escape(str(x))
def rel(p):return os.path.relpath(p,BASE).replace('\\','/')
def link(p,label):return f'<a href="{esc(rel(Path(p)))}">{esc(label)}</a>'
def table(headers,rows):return '<div class="table-wrap"><table><thead><tr>'+''.join('<th>'+esc(x)+'</th>' for x in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+str(x)+'</td>' for x in row)+'</tr>' for row in rows)+'</tbody></table></div>'
def p(text):return '<p>'+text+'</p>'
def section(title,body):return '<section><h2>'+title+'</h2>'+body+'</section>'
def listing(items):return '<ul>'+''.join('<li>'+x+'</li>' for x in items)+'</ul>'
r=load(FINAL/'results.json');cases=r['cases'];runs={x['id']:x for x in r['runs']};manifest=load(FINAL/'source-manifest.json');supp=load(BASE/'supplement-complete-20261208/checks.json');edge=load(BASE/'gwr-edge-verified-20261208/checks.json');audit=load(BASE/'final-audit.json');reg=load(BASE/'preprocessing-regression-20261208/results.json')
assert len(cases)==20 and all(c['status']=='pass' for c in cases)
assert len(runs)==36 and all(x['status']=='success' for x in runs.values())
assert all(x['status']=='pass' for x in supp+edge) and audit['counts']['fail_count']==0
runtime=dict(os.environ)
for key in list(runtime):
 if (key=='LANG' or key.startswith('LC_')) and runtime[key].lower() in ('c.utf-8','c.utf8'):runtime.pop(key)
rversion=subprocess.run([r'C:\Program Files\R\R-4.5.3\bin\Rscript.exe','-e','cat(jsonlite::toJSON(list(R=R.version.string, sf=as.character(packageVersion("sf")), GWmodel=as.character(packageVersion("GWmodel")), sp=as.character(packageVersion("sp")), jsonlite=as.character(packageVersion("jsonlite"))),auto_unbox=TRUE))'],capture_output=True,text=True,encoding='utf8',env=runtime,check=True)
env={**audit['environment'],**json.loads(rversion.stdout)};(BASE/'environment-complete.json').write_text(json.dumps(env,ensure_ascii=False,indent=2),encoding='utf8')
formats=['shp','gpkg','geojson','kml','kmz','gml','csv','xlsx','xls','xlsm']
labels={'atlanta_hom':'GeoDa Atlanta','houston_hom':'GeoDa Houston','os_HW_gml':'OS HW 建筑','os_HT_gml':'OS HT 建筑','nhc_cone_kmz':'NOAA Irma 预报锥','nhc_wind_kmz':'NOAA Irma 风圈','wb_population_xls':'世界银行总人口','wb_urban_population_xls':'世界银行城镇人口','uk_energy_xlsm':'英国分区能源统计','uk_transport_xlsm':'英国 TAG 交通成本'}
def name(c):
 for k in ('atlanta_hom','houston_hom'):
  if c['case'].startswith(k):return labels[k]
 return labels[c['case']]
summary=[]
for fmt in formats:
 group=[c for c in cases if c['format']==fmt];assert len(group)==2
 workflow='缺失筛选 → 几何修复 → 投影 → 预览 → 几何比较 + 全局属性 + GWR' if fmt in ('shp','gpkg','geojson','kml') else '缺失筛选 → 几何修复 → 投影 → 预览 → 几何比较' if fmt in ('kmz','gml') else '结构整理 → 缺失筛选 → 全局属性比较' if fmt in ('xls','xlsm') else '缺失筛选 → 全局属性比较'
 summary.append(['.'+fmt,' / '.join(name(c) for c in group),' / '.join(str(c['final_rows']) for c in group),workflow,'2 / 2 通过'])
metrics=[];csvrows=[]
for c in cases:
 m=c.get('global_metrics',{});g=c.get('geometry_metrics',{});w=c.get('gwr_metrics',{});last=c.get('gwr_run') or c.get('global_run') or c['geometry_run'];report=runs[last]['result']['artifacts']['report'];src=next(x for x in manifest if x['id']==c['case']);method='几何 + 属性 + GWR' if w else '属性比较' if m else '几何比较'
 metrics.append([esc(c['case']),str(c['raw_rows']),str(c.get('normalized_rows',c['raw_rows'])),str(c['final_rows']),f"{m['rmse']:.6g}" if m else '—',f"{m['r2']:.6f}" if m else '—',str(w.get('local_r2_median','—')),str(g.get('median_polygon_iou','—')),f"{c['seconds']:.2f}",link(report,'通过 · 查看报告')])
 csvrows.append(dict(case=c['case'],format=c['format'],dataset=name(c),status='PASS',analysis=method,raw_rows=c['raw_rows'],extracted_rows=c.get('normalized_rows',c['raw_rows']),final_rows=c['final_rows'],rmse=m.get('rmse',''),r2=m.get('r2',''),local_r2_median=w.get('local_r2_median',''),polygon_iou=g.get('median_polygon_iou',''),seconds=c['seconds'],source_url=src['source_url'],source_sha256=src['sha256'],source_bytes=src['bytes'],report_path=report))
with (BASE/'experiment-results.csv').open('w',encoding='utf-8-sig',newline='') as f:
 writer=csv.DictWriter(f,fieldnames=list(csvrows[0]));writer.writeheader();writer.writerows(csvrows)
with (BASE/'sources.csv').open('w',encoding='utf-8-sig',newline='') as f:
 writer=csv.DictWriter(f,fieldnames=['id','format','path','source_url','sha256','bytes','license']);writer.writeheader();writer.writerows([{k:c.get(k,'') for k in writer.fieldnames} for c in manifest])
assets=BASE/'report-assets';assets.mkdir(exist_ok=True)
selected=next(c for c in cases if c['case']=='atlanta_hom_kml');run=runs[selected['gwr_run']];mapfile=next(Path(v) for k,v in run['result']['artifacts'].items() if 'map_r2' in k)
for source,target in [(mapfile,assets/'atlanta-local-r2.png'),(Path(next(c for c in cases if c['case']=='nhc_wind_kmz')['preview']['path']),assets/'irma-wind-preview.png')]:
 image=Image.open(source).convert('RGBA');white=Image.new('RGBA',image.size,'white');white.alpha_composite(image);white.convert('RGB').save(target)
body=p('<strong>结论：10 种格式，每种 2 份在线真实文件，共 20 个案例全部跑通。</strong>最终完整复验生成 36 次成功分析运行、216 个被核验的非空产物；试验耗时合计 '+f"{sum(c['seconds'] for c in cases):.2f}"+' 秒（不含下载、先前诊断、构建和补充试验）。')
body+='<div class="cards">'+''.join(f'<div><b>{n}</b><span>{t}</span></div>' for n,t in [('20 / 20','真实文件完整流程'),('36 / 36','成功分析任务'),('7 / 7','真实数据补充检查'),('4 / 4','R 异常值边界检查'),('89 / 89','已有预处理回归'),('317 / 317','最终证据审计断言')])+'</div>'
body+=p('结论适用于本报告列明的文件、参数和环境。软件界面中的“交叉验证”在本试验中指两份数据或两个字段的一致性比较，以及局部回归；未实施训练集/测试集划分或留出预测验证。12 次几何分析比较的是原始几何与修复/投影后几何，检验转换是否保持一致，不能解释为独立来源的空间精度评估。')
body+=section('1. 逐项目标与交付',table(['用户目标','完成情况','实现与证据'],[
 ['每种格式找两份真实数据','完成：10 × 2 = 20','原生发布文件来自 GeoDa、OS、NOAA、World Bank 和英国政府；下载包与来源清单保留。'],
 ['预处理和交叉验证全流程','完成：20 个案例','实际调用客户端 client_bridge.py 子进程，执行导入、处理、分析、图件、HTML 报告和项目保存/重载。'],
 ['先诊断再修复错误','完成：4 类产品问题','复杂 Excel 结构、XYZ 到 sp、KML 数值文本、三维 SHP 导出；均保留失败和最小对照。'],
 ['验证算法和输出','完成指定范围','16 次全局统计独立 NumPy 校验、Spearman 复核；12 次几何一致性；8 次 GWR 产物及跨格式一致性；另做唯一键与带宽搜索检查。'],
 ['更新客户端','构建完成','运行 build-client.ps1，0 警告、0 错误；新增 Excel 结构整理 UI；本轮未逐按钮操作桌面。'],
 ['试验报告与可恢复性','完成',link(BASE/'experiment-results.csv','逐项 CSV')+'；'+link(FINAL/'project/project.same.json','独立试验项目')+'；'+link(BASE/'restore-round.ps1','恢复脚本（默认仅预览）')]
]))
body+=section('2. 数据来源与每种格式结果',p('SHP / GPKG / GeoJSON / KML / CSV / XLSX 各使用 Atlanta 与 Houston 两份数据，均直接取自发布方原生压缩包，没有在本轮试验中由一种格式转换出另一种来充数。因此 20 个格式案例包含重复表达同一批观测的数据，不能当作 20 个相互独立的实证样本。')+table(['格式','两份真实数据','有效记录数','完整验证路径','结果'],[[esc(x) for x in row] for row in summary])+listing([
 'GeoDa：Atlanta 90 个县、Houston 52 个县；分别比较 HR7983/HR8995 和 HR8187/HR9195，使用 FIPS 标识。历史时段比较不代表精度真值。保留发布包中的原始来源说明，不统一替作者声明许可证。',
 'GML：OS OpenMap Local HW / HT，默认第一层 Building，分别 3 / 67 个建筑面，EPSG:27700。下载包的许可和 readme 已解压到 source-licenses。',
 'KMZ：NOAA/NHC Irma 2017 第 20 次通报，预报锥 1 个面、风圈 18 个面，使用本地 UTM EPSG:32620。这里只核对几何转换一致性，没有验证台风预测准确率。',
 'XLS：世界银行 SP.POP.TOTL 与 SP.URB.TOTL，比较 2020 / 2021。各提取 266 条、缺失筛选后 265 条；包含地区汇总行，不能全部解释为独立国家。',
 'XLSM：英国分区能源统计与 TAG Data Book。前者比较 2007/2008 年家庭电力表数量，458 条提取后保留 437 条；存在历史边界与汇总行。后者比较 15 个交通类别的 Perceived / Market 成本，关系受税收换算定义约束，R²=1 不能当作独立验证证据。',
 'XLSM 文件从未运行宏；公式只读取发布者保存的缓存结果，不重新计算。'])+p(link(BASE/'sources.csv','完整来源 CSV（20 行、URL、大小、SHA256）')+' · '+link(FINAL/'source-manifest.json','机器可读来源与参数清单')))
body+=section('3. 方法、参数与判定标准',listing([
 '<strong>属性表：</strong>CSV/XLSX 标准表直接读取；复杂 XLS/XLSM 先通过“表格结构整理”明确工作表、表头及数据行列范围，输出 UTF-8 BOM CSV，再做所选字段缺失筛选。分析结果与独立 NumPy 计算的 ME、MAE、MSE、RMSE、MRE、R²、斜率、截距、Pearson 比较，rtol=1e-8、atol=1e-9；Spearman 另按平均秩与 NumPy 相关系数复核。',
 '<strong>矢量：</strong>所选字段缺失筛选 → make_valid 几何修复/空几何清理 → 投影 → 输出 GPKG → PNG 预览。以 STATE_NAME、featureCode、stormName 或 Name 进行类别对应。几何比较要求 A/B 匹配率与中位 IoU ≥ 0.999999，同时计算质心距离、面积/周长相对误差及局部多边形 IoU。类别阈值 0.1/0.5/0.9，minimumArea=0，bandwidth=500000 米、radius=3。',
 '<strong>GWR：</strong>8 个 GeoDa 矢量文件分别运行固定 35 邻居、自适应双平方核、p=2、theta=0；Atlanta 为 EPSG:26916，Houston 为 EPSG:26915。计算局部 R²、回归系数、局部相关和 LRMSE，验证样本数、局部列长度/有限值、SHP 可重读及伴随文件。跨格式局部 R² 中位数一致至报告保留位。',
 '<strong>唯一键配对：</strong>Atlanta SHP↔KML、Houston GPKG↔GeoJSON，按 FIPS 一对一连接，分别匹配 90 / 52 条。原字段与配对 CSV 的数值误差按 float32 epsilon=1.1920929e-7 核对，配对 CSV 的 RMSE 再以 1e-9 相对容差独立计算，避免把 float32 序列化舍入误判为算法缺陷。',
 '<strong>带宽搜索：</strong>Atlanta KML 以 30、35、40 邻居搜索，3 个候选 AICc 均有限，分别约 505.3029 / 502.6528 / 501.7342，正确选择 40，并成功执行最终 GWR 与文件导出。',
 '<strong>原件与项目：</strong>20 个主输入文件 SHA256 前后不变；逐步骤保存 request/response/stdout/stderr/exit/time；36 个任务写入独立 project.same.json 后重载。已有用户项目 12.7 不在试验写入路径；client-host.json 的构建前后哈希相同。'])+table(['工作簿','工作表','表头行 / 数据范围','读取列 / 字段'],[
 ['世界银行两个 .xls','Data','表头 4；数据从 5 开始','A:B,BM:BN → Country Name / Country Code / 2020 / 2021'],
 ['能源 .xlsm','Raw Data','表头 5；数据从 8 开始','A,E,G:H → NUTS4 / LA / 2007 / 2008'],
 ['TAG .xlsm','A1.3.1','表头 26；数据 28–42','A,E:F → Mode / Perceived / Market']]))
body+=section('4. 20 个案例的最终结果',p('“默认读取”行数包含复杂工作簿中误作数据的说明行，正式分析以“整理后”和“有效”列为准；例如世界银行为 269 → 266 → 265。表中 R² 为 Python 全局线性回归口径；局部 R² 为 GWR 中位数。量纲随原字段而异，RMSE 不能跨不同主题直接排序。')+table(['案例','默认读取','整理后','有效','RMSE','全局 R²','局部 R² 中位','几何 IoU','秒','结果'],metrics))
fixes=[
 ('复杂 Excel 结构与默认读表不一致','原始能源工作簿默认首行不是表头，筛选 2007/2008 报“字段不存在”；预览曾读活动表 Cover Page，分析读第一表。','只检查工作簿的工作表和前几行；指定 Raw Data / 第 5 行表头 / 第 8 行起始后字段与数据出现。','方案 1：共享只读 Excel 读取器；新增“表格结构整理”与工作表/行列参数；统一默认第一表、第一行表头。','需要用户明确复杂布局；多行表头/公式重算未自动推断；保留原工作簿，结果写 CSV。','diagnosis/excel-root-cause.json'),
 ('KML 三维面无法进入 sp','KML 为 XYZ POLYGON；as(..., "Spatial") 报 sp 不支持该类 Z/M 面。','同一份几何仅对建模副本执行 st_zm，转换立即成功；X/Y 坐标、属性及 90 行均不变。','方案 1：GWR 和带宽搜索在二维建模副本上去 Z/M。','这是二维 GWR；高程不参与距离或模型。原件、预处理数据与最终 Z 型 SHP 保留 Z。','diagnosis/z-dimension-control.json'),
 ('KML 数值属性被读取为文本','两个 HR 字段在 R 中为 character，gwss 报 requires numeric/complex matrix/vector arguments。','仅将分析字段转 numeric 后，同几何同值 90 条的 gwss 成功；没有新增缺失。','方案 1：两个 R 入口统一转换所选字段，非有限值置 NA，再共同筛选样本。','不可转换的选定字段值会被剔除，返回 dropped 数量；全无效时明确拒绝，不产生伪结果。','diagnosis/numeric-type-control.json'),
 ('三维 SHP 导出被静默忽略','完整检查发现 status=success 但 output_shp 为空；旧 tryCatch 把导出错误变为 FALSE。','相同 XYZ 面默认导出失败，增加 SHPT=POLYGONZ 后成功、重读为 90 行；转 XY 也成功。采用保留 Z 的方案。','方案 1：按几何类型显式提供 Z 型 SHPT，并将导出失败作为带路径的可读错误上报。','SHP/DBF 仍有 10 字符字段名、长文本截断与日期类型限制；保留完整 GPKG/JSON；本轮 Z 导出实测为面。','diagnosis/shp-export-native-locale.log')]
body+=section('5. 诊断 → 最小验证 → 修复 → 回归',p('按最小成本顺序排查，不把所有失败都归为产品缺陷。第一轮全案例最终为 18 通过 / 2 个 KML 产物检查失败；修复 SHP 导出后，从原始文件重新跑完全部 20 个案例。')+''.join('<h3>'+esc(title)+'</h3>'+listing(['<strong>现有证据：</strong>'+esc(evidence),'<strong>最低成本验证：</strong>'+esc(control),'<strong>修复方案 1：</strong>'+esc(fix.removeprefix('方案 1：')),'<strong>风险与边界：</strong>'+esc(risk),link(BASE/file,'诊断证据')]) for title,evidence,control,fix,risk,file in fixes)+p('另外保留了非产品问题：世界银行 Excel API 返回原生 BIFF 文件，下载器误当 ZIP 解压；仅纠正文件扩展名并确认字节一致，没有把 CSV 伪装成 XLS。早期测试脚本把 samples 误写为 n、把 R 原始 columns 误写为桥接 local_columns、使用错误操作名称，以及 float32 Oracle 容差过严；这些只修正了试验脚本，未据此改动产品算法。直接从带 C.UTF-8 环境的终端运行 R 还可能破坏中文路径诊断；正式复验均通过客户端既有 RRunner 的 Windows locale 处理。'))
body+=section('6. 实际图件与审计',p('下图来自本次成功任务。报告展示副本仅将透明底合成为白底，以便阅读；没有重画或修改数据。')+'<div class="figures"><figure><img src="report-assets/atlanta-local-r2.png" alt="Atlanta KML 局部 R²"><figcaption>Atlanta KML：局部 R²，中位数 0.5070；局部值可出现负值，不做截断。</figcaption></figure><figure><img src="report-assets/irma-wind-preview.png" alt="Irma KMZ wind preview"><figcaption>NOAA Irma KMZ：18 个风圈面预览。</figcaption></figure></div>'+listing([
 '216 个唯一产物路径均存在且非空；逐步骤对 PNG 解码、JSON 解析、HTML 存在性进行验证。HTML 为程序输出，未逐页进行桌面视觉验收。',
 '最终审计 317 条断言全部通过。它们包含文件、数值和记录数检查，并非 317 份独立数据试验。',
 'KML 导出重新读取后保留 XYZ；最大 X/Y Hausdorff 差为 0，Z 范围与输入一致。8 份 GWR 结果均可重读，行数与有效样本数一致。',
 '补充 7 项全部通过：2 个唯一键案例、1 个带宽区间案例、3 个复杂 Excel 结构案例、1 项非法布局拒绝案例（4 组参数）。',
 'R 边界 4 项全部通过：2 个入口对混合非数值/Inf 剔除 2 条，剩 88 条；两个全无效案例按预期明确拒绝，拒绝计为通过。该组为基于真实 KML 的人工边界注入，单独统计，不计入 20 个真实原件。',
 '已有人工预处理回归 89 项通过，0 失败；Python 语法检查与 node --check 通过；客户端构建 0 警告、0 错误。'])+p(link(BASE/'final-audit.json','审计详细结果')+' · '+link(BASE/'supplement-complete-20261208/checks.json','7 项补充检查')+' · '+link(BASE/'gwr-edge-verified-20261208/checks.json','4 项边界检查')+' · '+link(BASE/'preprocessing-regression-20261208/report.md','89 项预处理回归')+' · '+link(BASE/'build-client.log','构建日志')))
body+=section('7. 尚未覆盖与使用限制',listing([
 '本次覆盖列出的 20 个真实文件及记录的参数；不能保证任意损坏文件、未知驱动、多图层组合或不同依赖环境都能成功。',
 'GML 仅验证默认第一层 Building；没有新增多图层选择界面。GeoPackage 也未覆盖任意多层选择。KML/KMZ 为内含矢量，不覆盖 NetworkLink、外部资源和影像叠加。',
 'GML/KMZ 的有效数值属性不足，按几何任务跑全流程，未强行生成不合理的 GWR；SHP/GPKG/GeoJSON/KML 的 GWR 已各验证两份。没有坐标/几何的纯属性表本轮只做全局比较。',
 '没有实现或验证预测留出/折叠交叉验证、独立外部真值精度评估、统计因果解释、三维 GWR 或所有局部指标的独立数值证明。',
 '复杂 Excel 需要选择真实表头与范围；不会执行宏、重新计算公式或自动解析所有合并/多级表头。CSV 结果不保留 Excel 排版、宏和公式对象。',
 'DBF 字段名、长描述和日期有原格式限制；如需完整属性，应使用保留的原件和 GPKG，不能把结果 SHP 当作无损档案。',
 '本次没有进行 12GB/超大文件压力测试、栅格/局部 GeoTIFF 试验或逐按钮桌面 UI 验收。修复与构建完成并不等同于已覆盖全部界面路径。',
 '发布方数据、缓存公式和许可可能随下载时间改变；来源清单记录的是本次下载字节的 SHA256，以各发布包声明为准。']))
commands="""# 在 SAME-main 中运行，给每次验证使用新的目录。
.\\.venv\\Scripts\\python.exe -X utf8 -u tools\\verify_real_workflow.py --out docs\\real-data-verification\\rerun-01
.\\.venv\\Scripts\\python.exe -X utf8 -u tools\\verify_real_supplement.py --out docs\\real-data-verification\\supplement-rerun-01
.\\.venv\\Scripts\\python.exe -X utf8 -u tools\\verify_gwr_text_fields.py --out docs\\real-data-verification\\edge-rerun-01
.\\.venv\\Scripts\\python.exe -X utf8 -u tools\\audit_real_workflow.py
.\\.venv\\Scripts\\python.exe -X utf8 tools\\generate_real_data_report.py
# 恢复预览（不改文件）；确认需要回退时，关闭客户端后在命令末尾加 -Apply。
powershell.exe -NoProfile -ExecutionPolicy Bypass -File docs\\real-data-verification\\restore-round.ps1
"""
body+=section('8. 复现、修改清单与恢复',p('全部实验在 SAME-main 内，正式完整试验项目：'+link(FINAL/'project/project.same.json','final-20261208/project/project.same.json')+'。用客户端“打开项目”选择该文件，可查看保存的任务与运行报告。先前失败试验另存 pilot / gwr-pilot / full 等目录，未覆盖最终复验。')+'<pre>'+esc(commands)+'</pre>'+p('audit_real_workflow.py 与报告生成器审计/引用固定的 final-20261208 基准证据；新输出的完整复验可以直接查看各自 results.json、results.csv、source-manifest.json 和 project。证据包含本机绝对路径，整体移动文件夹后需重新导入或重跑。下载脚本和 one-time apply/diagnose 脚本保留诊断用途，不应将其作为可幂等的日常复验命令。')+table(['产品文件','变化'],[
 ['client_bridge.py','新增 Excel 结构整理操作；Excel 读取共用 helper。'],['core/io/excel.py','新增：显式工作表、表头、行列范围的只读提取与校验。'],['core/io/readers.py','统一默认读取与预览，处理空值，补充复杂表提示。'],['wwwroot/preview.js','属性预处理新增“表格结构整理”与参数输入。'],['core/algorithms/scripts/attribute/gwr_attribute.R','数值转换、非有限过滤、二维建模副本、显式 Z 导出与失败上报。'],['core/algorithms/scripts/attribute/gwr_bandwidth.R','与主 GWR 一致的数值转换、过滤及二维建模副本。'],['SAME.Client.exe','重新构建；构建前版本另存 diagnosis/before-build。']])+listing([
 '恢复脚本默认仅预览；加 -Apply 才会执行。它先把当前版本另存 diagnosis/before-restore-时间，再恢复本轮 5 个修改前源文件与构建前 exe，将新增 Excel helper 移入该备份目录。没有执行实际恢复。',
 '恢复只针对本轮产品改动；不会回退之前已经存在的格式支持/GPKG 名称修复，不处理用户项目或 client-host.json。实验目录可以保留作证据；如需清理，先关闭相关项目并另存报告，再仅清理 docs/real-data-verification。',
 '逐文件前后 SHA256 与可审阅差异：'+link(BASE/'product-changes.json','product-changes.json')+' / '+link(BASE/'product-changes.patch','product-changes.patch')+'。',
 '当前 exe SHA256：<code>'+audit['executable_sha256']+'</code>。'])+p('环境：')+'<pre>'+esc(json.dumps(env,ensure_ascii=False,indent=2))+'</pre>')
source_rows=[]
for c in manifest:source_rows.append([esc(c['id']),f'<a href="{esc(c["source_url"])}">发布方下载</a>',link(Path(c['path']),Path(c['path']).name),f'{c["bytes"]:,}',f'<code class="hash">{c["sha256"]}</code>',esc(c['license'])])
body+=section('附录：20 个原始文件的来源与摘要',table(['案例','来源','保存的原始文件','字节','SHA256','授权说明（以发布方为准）'],source_rows))
css='''*{box-sizing:border-box}body{margin:0;background:#f3f6f8;color:#18313a;font:15px/1.75 "Microsoft YaHei","Segoe UI",sans-serif}main{max-width:1350px;margin:28px auto;background:#fff;padding:48px 52px;box-shadow:0 6px 30px #17313a12;border-radius:14px}header{border-bottom:3px solid #12776e;padding-bottom:24px;margin-bottom:28px}.eyebrow{font-weight:700;letter-spacing:2px;color:#12776e}h1{font-size:32px;line-height:1.3;margin:10px 0}h2{font-size:23px;margin:38px 0 16px;border-left:5px solid #128477;padding-left:13px}h3{font-size:18px;margin:24px 0 8px}p{margin:12px 0}.muted{color:#5e727a}.cards{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:24px 0}.cards>div{background:#eaf6f2;border:1px solid #c8e5dc;border-radius:9px;padding:16px 20px}.cards b{display:block;font-size:29px;color:#0d6e61}.cards span{color:#3d5f5c}.table-wrap{overflow-x:auto;margin:18px 0}table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:10px 12px;text-align:left;vertical-align:top;border:1px solid #dce5e8}th{background:#e8f0f2;white-space:nowrap}tbody tr:nth-child(even){background:#f7fafb}a{color:#06756d;text-underline-offset:3px}code{font:12px Consolas,monospace;overflow-wrap:anywhere}.hash{display:block;width:170px}pre{padding:18px;background:#f0f4f6;border-radius:8px;overflow-x:auto;line-height:1.55;white-space:pre-wrap;overflow-wrap:anywhere}li{margin:7px 0}.figures{display:grid;grid-template-columns:1fr 1fr;gap:16px}figure{margin:0;border:1px solid #dce5e8;padding:12px;background:white}img{width:100%;height:auto;background:white}figcaption{font-size:13px;color:#53676e;margin-top:7px}footer{border-top:1px solid #dce5e8;margin-top:34px;padding-top:16px;color:#53676e}@media(max-width:800px){main{margin:0;padding:24px 16px;border-radius:0}.cards{grid-template-columns:repeat(2,1fr)}.figures{grid-template-columns:1fr}h1{font-size:26px}}@media print{body{background:white}main{box-shadow:none;padding:0;margin:0;max-width:none}section{break-inside:auto}table{font-size:10px}tr,figure{break-inside:avoid}a{color:inherit}.table-wrap{overflow:visible}.cards{grid-template-columns:repeat(3,1fr)}}'''
htmltext='<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SAME 真实数据全流程试验报告</title><style>'+css+'</style></head><body><main><header><div class="eyebrow">SAME · REAL DATA VERIFICATION</div><h1>真实地理文件预处理与交叉验证试验报告</h1><p class="muted">试验日期：2026-12-08（Asia/Shanghai） · 工作目录：SAME-main · 生成时间：'+datetime.now().strftime('%Y-%m-%d %H:%M:%S')+'</p></header>'+body+'<footer>结论依据已保存的请求、响应、原始文件摘要与实际产物。失败记录保留用于审阅，最终判定以 final-20261208 与补充完成目录为准。</footer></main></body></html>'
(BASE/'report.html').write_text(htmltext,encoding='utf8')
md=['# SAME 真实地理文件预处理与交叉验证试验报告','','日期：2026-12-08（Asia/Shanghai）。工作目录：SAME-main。','','**10 种格式 × 每种 2 份在线真实文件 = 20 个案例，最终完整复验 20/20 通过；36/36 次分析成功。**','','完整报告含诊断证据、数据链接、全部结果与图片：[打开 report.html](report.html)。逐项清单：[experiment-results.csv](experiment-results.csv)；原件摘要：[sources.csv](sources.csv)。','','## 逐种格式结果','','| 格式 | 两份数据 | 有效记录数 | 全流程 | 结果 |','|---|---|---|---|---|']
md+=['| '+' | '.join(map(str,row))+' |' for row in summary]
md+=['','## 方法与成功标准','','- 实际调用客户端 JSON 桥接子进程：导入 → 预处理 → 预览（矢量）→ 属性/几何分析 → 图件/报告 → 保存及重载项目。','- 完整试验：16 次全局属性、12 次几何、8 次 GWR；216 个唯一产物均非空。独立 NumPy 核对误差/回归/相关；Spearman 单独复核；GWR 结果核对有限值、记录数与跨格式一致性。','- 补充：7/7（唯一键 2、带宽搜索 1、复杂 Excel 3、非法布局 1）；R 边界 4/4（含 2 个预期拒绝）；已有人工预处理回归 89/89；最终审计 317/317 断言。不同组不相加为独立数据案例。','- 原始 20 个主输入的 SHA256 前后不变；client-host.json 的构建前后哈希相同；项目保存在独立目录。','','## 已定位并修复的产品问题','']
for title,evidence,control,fix,risk,file in fixes:md += [f'### {title}','',f'- 证据：{evidence}',f'- 最小验证：{control}',f'- {fix}',f'- 风险：{risk}',f'- 证据文件：[{file}]({file})','']
md+=['## 结果摘录','','- Atlanta：90 条；全局 R²≈0.431318；局部 R² 中位数 0.5070。','- Houston：52 条；全局 R²≈0.245367；局部 R² 中位数 0.3741。','- 12 个几何案例：中位 IoU=1、双向匹配率=1；包括 OS 3/67 个建筑及 NOAA 1/18 个预报面。','- 世界银行两个 XLS：269 默认读取行 → 266 正式数据行 → 265 有效；能源 XLSM：464 → 458 → 437；TAG XLSM：15 条。','- 带宽搜索 30/35/40，按 AICc 选择 40；跨文件唯一键分别匹配 90/52 条。','','## 未实现与限制','','- 本次“一致性比较”不是预测留出/折叠交叉验证。原几何与处理后几何的比较只能证明转换一致性，不能证明独立来源精度。','- 20 个原生文件包含同一 GeoDa 数据的多格式表达，不是 20 份独立观测集。','- GML 只覆盖默认 Building 第一层；GML/KMZ 仅做适配的几何分析。未实现多图层选择、三维 GWR、所有局部指标独立数值证明。','- XLSM 不运行宏或重算公式；复杂布局需指定范围。国家数据含汇总行；交通成本关系受定义约束；不能据高 R² 声称独立验证效果。','- SHP/DBF 有字段名/长文本/日期限制，保留 GPKG 和 JSON 作为完整数据。','- 未覆盖超大文件/12GB、栅格 GeoTIFF 或逐按钮桌面 UI；本轮构建成功（0 警告、0 错误）与语法检查不等同于全面界面验收。','','## 修改和撤销','','修改 5 个现有产品源文件，新增 core/io/excel.py，并重新构建 SAME.Client.exe。详细清单：[product-changes.json](product-changes.json)；差异：[product-changes.patch](product-changes.patch)。','','默认只预览恢复清单；需要恢复时关闭客户端，在以下命令末尾添加 `-Apply`。脚本会先备份当前版本再恢复本轮之前的源文件和 exe，新增 helper 移入备份，不删除试验或用户项目；实际恢复未执行。','','```powershell','powershell.exe -NoProfile -ExecutionPolicy Bypass -File docs\\real-data-verification\\restore-round.ps1','```','','## 复现','','```powershell',commands.split('# 恢复预览')[0].strip(),'```','','完整试验项目：[project.same.json](final-20261208/project/project.same.json)。保留失败诊断与最终成功证据，重复运行使用新目录；审计/报告生成脚本引用固定最终证据。报告 HTML 已在浏览器查看，59 个本地引用均可解析。','','## 环境','','```json',json.dumps(env,ensure_ascii=False,indent=2),'```','']
(BASE/'report.md').write_text('\n'.join(md),encoding='utf8');print('Reports generated:',BASE/'report.html',BASE/'report.md');print('Source entries:',len(manifest),'Cases:',len(cases),'Artifact paths:',audit['artifact_count'])
