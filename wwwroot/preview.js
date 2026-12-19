'use strict';

const $ = selector => document.querySelector(selector);
const $$ = selector => [...document.querySelectorAll(selector)];
const taskKinds = {
  attribute: {label:'属性信息交叉验证',short:'属性',folder:'属性数据'},
  raster: {label:'栅格信息交叉验证',short:'栅格',folder:'栅格数据'},
  geometry: {label:'几何信息交叉验证',short:'几何',folder:'几何信息'}
};
const metricDefinitions = {
  attribute: [
    {title:'全局误差',items:[['me','ME'],['mae','MAE'],['mse','MSE'],['rmse','RMSE'],['mre','MRE']]},
    {title:'回归分析',items:[['r2','OLS R²'],['slope','回归斜率'],['intercept','回归截距']]},
    {title:'相关分析',group:'correlation',items:[['pearson','皮尔逊相关系数'],['spearman','斯皮尔曼秩相关系数']]},
    {title:'地理加权回归',group:'gwr',items:[['local_r2','局部 R²'],['coefficient','局部回归系数'],['aicc','AICc'],['local_corr','局部相关系数'],['lme','局部 ME'],['lmae','局部 MAE'],['lmre','局部 MRE'],['lrmse','局部 RMSE']]},
    {title:'输出图件',output:true,items:[['scatter','生成散点图'],['error_hist','输出全局误差分布图'],['local_r2_hist','输出局部 R² 分布图'],['coefficient_hist','输出局部系数分布图'],['local_maps','输出局部专题图']]}
  ],
  raster: [
    {title:'有效像元统计',items:[['samples','共同有效像元数']]},
    {title:'全局像元误差',items:[['me','ME'],['mae','MAE'],['mse','MSE'],['rmse','RMSE'],['mre','MRE']]},
    {title:'相关分析',group:'correlation',items:[['pearson','像元皮尔逊相关系数'],['spearman','像元斯皮尔曼相关系数']]},
    {title:'回归分析',items:[['r2','像元 OLS R²'],['slope','像元回归斜率'],['intercept','像元回归截距']]},
    {title:'局部窗口指标',items:[['lme','局部 ME'],['lmae','局部 MAE'],['lmse','局部 MSE'],['lrmse','局部 RMSE'],['lmre','局部 MRE'],['local_corr','像元局部相关系数'],['coefficient_origin','过原点局部回归系数'],['local_r2_origin','过原点局部 R²']]},
    {title:'输出图件',output:true,items:[['scatter','生成散点图'],['difference','生成差值 GeoTIFF']]}
  ],
  geometry: [
    {title:'全局匹配与几何指标',items:[['matched_pairs','匹配要素对数'],['a_match_rate','A 数据匹配率'],['b_match_rate','B 数据匹配率'],['median_polygon_iou','面 IoU 中位数'],['median_centroid_distance_m','质心距离中位数'],['median_abs_relative_area_error','面积相对误差中位数'],['median_abs_relative_perimeter_error','周长相对误差中位数']]},
    {title:'局部地理加权指标',group:'geometry-gwr',items:[['gw_relative_area_ME','局部面积相对误差 ME'],['gw_relative_area_MAE','局部面积相对误差 MAE'],['gw_relative_area_RMSE','局部面积相对误差 RMSE'],['gw_polygon_iou','局部面 IoU'],['gw_centroid_distance_m','局部质心距离'],['gw_abs_relative_perimeter_error','局部周长相对误差']]},
    {title:'输出',output:true,items:[['report','生成综合报告'],['figures','生成空间图件']]}
  ]
};
const workflowSteps = ['明确需求','检索与选择','获取与归档','预处理与校验','执行交叉验证','结果与报告'];
const data = [];
if(localStorage.getItem('same-language-default-zh-v1')!=='1'){
  localStorage.setItem('same-language','zh-CN');
  localStorage.setItem('same-language-default-zh-v1','1');
}
function makeTask(id,name,kind,dataIds,selected,stage,chat){
  return {id,name,kind,folder:'',agentDiscovery:null,dataIds,fields:dataIds.map(dataId=>data.find(source=>source.id===dataId)?.fields[0]||''),joinKeys:['',''],coordinates:{x:'',y:'',crs:'EPSG:4326'},selected:new Set(selected),outputs:new Set(kind==='attribute'?['scatter']:kind==='geometry'?['report','figures']:[]),bandwidth:{kernel:'双平方核',neighborhood:'固定距离',strategy:'自动选择',approach:'AICc（修正 AIC）',single:'35',min:kind==='raster'?'5':'20',max:kind==='raster'?'25':'60',step:kind==='raster'?'2':'5',p:'2',theta:'0',crs:'EPSG:32650',radius:'3',window:'5',resampling:'bilinear',epsilon:'1e-12',backend:'Python / NumPy',localRasters:true,metric:''},geometry:{minimumArea:'0',thresholds:'0.1,0.2,0.3,0.4,0.5,0.6,0.7,0.8,0.9',mappings:[],bandwidth:'5000',radius:'3',crs:'EPSG:32650'},applyParametersToFuture:false,stage,chat};
}
function emptyAgentDiscovery(){return {chat:[],result:null,selectedIds:[],progress:null,progressId:''};}
function mergeChatHistories(first,second){
  const left=(Array.isArray(first)?first:[]).filter(entry=>Array.isArray(entry)&&entry.length>=2
    &&!(entry[0]==='assistant'&&isManualRunMessage(entry[1])));
  const right=(Array.isArray(second)?second:[]).filter(entry=>Array.isArray(entry)&&entry.length>=2
    &&!(entry[0]==='assistant'&&isManualRunMessage(entry[1])));
  let overlap=Math.min(left.length,right.length);
  while(overlap>0){
    const leftTail=left.slice(-overlap),rightHead=right.slice(0,overlap);
    if(leftTail.every((entry,index)=>JSON.stringify(entry)===JSON.stringify(rightHead[index])))break;
    overlap--;
  }
  return [...left,...right.slice(overlap)];
}
function normalizeTask(task){
  if(task.kind==='attribute')task={...task,selected:[...new Set([...(task.selected||[])].map(metric=>metric==='gwr_r2'?'local_r2':metric))]};
  const defaults=makeTask(task.id,task.name,task.kind,task.dataIds||[],task.selected||[],task.stage??0,task.chat||[]);
  const geometry={...defaults.geometry,...(task.geometry||{})};
  if(typeof geometry.mappings==='string')try{geometry.mappings=JSON.parse(geometry.mappings);}catch{geometry.mappings=[];}
  if(!Array.isArray(geometry.mappings))geometry.mappings=[];
  const oldDiscoveryChat=Array.isArray(task.agentDiscovery?.chat)?task.agentDiscovery.chat:[];
  const chat=mergeChatHistories(oldDiscoveryChat,task.chat);
  return {...defaults,...task,folder:task.folder||'',agentDiscovery:task.agentDiscovery||null,fields:Array.isArray(task.fields)?task.fields:defaults.fields,joinKeys:Array.isArray(task.joinKeys)?task.joinKeys:defaults.joinKeys,coordinates:{...defaults.coordinates,...(task.coordinates||{})},selected:new Set(task.selected||[]),outputs:new Set(task.outputs||defaults.outputs),bandwidth:{...defaults.bandwidth,...(task.bandwidth||{})},geometry,applyParametersToFuture:Boolean(task.applyParametersToFuture),stage:task.stage??0,chat,agentThreadId:task.agentThreadId||'',agentAwaitingConfirmation:Boolean(task.agentAwaitingConfirmation),agentPlan:task.agentPlan||null};
}
function isManualRunMessage(text){
  if(typeof text!=='string')return false;
  return text==='真实算法已完成，结果与参数已归档。'||text.includes('list index out of range')||text.includes("No module named 'rasterio'")||text.includes('Operation is not valid due to the current state of the object.');
}
if(localStorage.getItem('same-agent-panel-layout-default-v2')!=='1'){
  localStorage.setItem('same-agent-workflow-hidden','true');
  localStorage.setItem('same-agent-conversation-hidden','false');
  localStorage.setItem('same-agent-panel-layout-default-v2','1');
}
const state = {
  project:'未命名项目', data, projectLocation:'',tasks:[],
  runs:[],bandwidthGifs:[], activeTaskId:'',activeSection:'project',activeDoc:'overview',
  agentDiscovery:emptyAgentDiscovery(),
  agentWorkflowHidden:localStorage.getItem('same-agent-workflow-hidden')==='true',
  agentConversationHidden:localStorage.getItem('same-agent-conversation-hidden')==='true',
  currentDataId:'',pane:'agent',visual:{kind:'raster',a:'',b:'',position:50,tab:'swipe',bandwidthId:''},
  map:{visibleIds:new Set(),scale:1,offsetX:0,offsetY:0,dragStart:null,request:0,styles:new Map(),openTables:new Set(),previewKey:'',preview:null,error:''},
  processCategory:'raster',processTool:'栅格对齐',processDataIds:[],processOptions:{referenceId:'',resampling:'bilinear',fields:[],joinKeyA:'',joinKeyB:'',targetCrs:''},preprocessHistory:[],theme:localStorage.getItem('same-theme')||'green',language:localStorage.getItem('same-language')||'zh-CN',
  widths:{explorer:Number(localStorage.getItem('same-explorer-width'))||250,panel:Number(localStorage.getItem('same-panel-width'))||330},
  activeReportId:''
};
const dataKinds=['attribute','raster','geometry'];
const definitions={
  overview:{id:'overview',label:'项目概览',icon:'▦',page:'overview',pinned:true},
  preprocess:{id:'preprocess',label:'数据预处理',icon:'◫',page:'preprocess'},
  visual:{id:'visual',label:'可视化',icon:'◧',page:'visual'},
  report:{id:'report',label:'运行结果与报告',icon:'▤',page:'report'},
  history:{id:'history',label:'历史运行',icon:'◷',page:'history'},
  outputs:{id:'outputs',label:'结果文件',icon:'⇩',page:'outputs'},
  settings:{id:'settings',label:'设置',icon:'⚙',page:'settings'}
};
let documents=[definitions.overview];
let activeDocument=definitions.overview;
let currentResize=null;
let languageObserver=null;
const translationOriginals=new WeakMap();
const attributeOriginals=new WeakMap();
const pendingDesktopRequests=new Map();
let desktopRequestCounter=0;
const englishText={
'空间数据工作台':'Spatial Data Workbench','项目与数据':'Project & Data','项目数据':'Project Data','项目任务':'Project Tasks','数据预处理':'Data Preprocessing','预处理':'Preprocessing','可视化':'Visualization','结果与报告':'Results & Reports','历史运行':'Run History','结果文件':'Output Files','项目概览':'Project Overview','概览':'Overview','设置':'Settings','语言':'Language','显示语言':'Display language','简体中文':'Chinese (Simplified)','英文':'English','当前界面文案为简体中文':'The interface language is Chinese (Simplified).','外观与主题':'Appearance & Theme','主题应用于整套工作台，窗口标题栏保持同一色彩层级':'The theme applies across the workbench. The title bar follows the same color scheme.','海松青':'Pine Green','测绘蓝':'Survey Blue','暮色靛':'Indigo Dusk','浅色工作区 · 青绿色强调':'Light workspace · teal accents','浅色工作区 · 蓝色强调':'Light workspace · blue accents','深色工作区 · 靛蓝强调':'Dark workspace · indigo accents','项目与存储':'Project & Storage','当前项目尚未保存到磁盘':'The current project has not been saved to disk.','新建项目':'New Project','打开项目':'Open Project','创建项目':'Create Project','项目名称':'Project name','项目位置':'Project folder','取消':'Cancel','关闭':'Close','收起':'Collapse','展开':'Expand','收起右侧栏':'Collapse right panel','展开右侧栏':'Expand right panel','人工调参':'Manual Parameters','智能体':'Agent','工作流进度':'Workflow Progress','需求对话':'Request Chat','发送':'Send','明确需求':'Clarify request','描述数据需求、比较目标或补充口径…':'Describe your data needs, comparison goals, or criteria…','描述智能体任务需求':'Describe the task for the agent','新建交叉验证任务':'New Validation Task','任务类型':'Task type','任务名称':'Task name','属性信息交叉验证':'Attribute Validation','栅格信息交叉验证':'Raster Validation','几何信息交叉验证':'Geometry Validation','比较数据与字段':'Data and Field Selection','数据类型决定可选输入和算法分支':'Data type determines the inputs and algorithm branch.','指标与图件':'Metrics & Outputs','本次任务只运行已选择且当前分支支持的项目':'Only selected items supported by this analysis branch will run.','地理加权回归参数':'Geographically Weighted Regression','仅在启用地理加权回归时需要设置':'Required only when geographically weighted regression is enabled.','运行交叉验证':'Run Validation','运行当前任务':'Run Current Task','参考数据':'Reference dataset','比较数据':'Comparison dataset','请选择数据':'Select a dataset','比较字段 A':'Comparison field A','比较字段 B':'Comparison field B','选择参考数据和比较数据后，可继续配置指标。':'Select reference and comparison datasets to configure metrics.','请选择参考数据和比较数据':'Select reference and comparison datasets.','参考数据和比较数据需要不同':'Choose two different datasets.','请至少勾选一项指标或图件':'Select at least one metric or output.','选择或创建项目任务后，参数会显示在这里。':'Parameters appear here after you select or create a task.','全局误差':'Global Errors','全局像元误差':'Global Raster Errors','相关分析':'Correlation Analysis','回归分析':'Regression Analysis','地理加权回归':'Geographically Weighted Regression','局部地理加权指标':'Local Geographically Weighted Metrics','局部窗口指标':'Local Window Metrics','有效像元统计':'Valid Pixel Statistics','全局匹配与几何指标':'Global Matching & Geometry Metrics','输出图件':'Charts','输出选项':'Output Options','核函数':'Kernel','邻域类型':'Neighborhood','带宽策略':'Bandwidth Strategy','自动选择':'Automatic','指定单值':'Single Value','搜索区间':'Search Range','自动选择准则':'Automatic Selection Criterion','AIC（赤池信息量准则）':'AIC','AICc（修正 AIC）':'AICc','CV（交叉验证）':'Cross-Validation (CV)','自适应邻居数':'Adaptive Neighbors','固定距离':'Fixed Distance','指定带宽（':'Bandwidth (','带宽下限（':'Bandwidth Minimum (','带宽上限（':'Bandwidth Maximum (','个邻居）':'neighbors)','米）':'m)','搜索步长':'Search Step','Minkowski 距离阶数 p':'Minkowski Distance Order (p)','距离旋转角 θ（度）':'Distance Rotation Angle θ (degrees)','投影坐标系 CRS':'Projected Coordinate System (CRS)','地理加权带宽（米）':'GWR Bandwidth (m)','搜索半径倍数':'Search Radius Multiplier','栅格计算后端':'Raster Backend','局部窗口大小（奇数像元）':'Local Window Size (odd pixels)','栅格重采样方法':'Raster Resampling Method','相对误差零值阈值':'Relative Error Zero Threshold','输出局部 GeoTIFF':'Export Local GeoTIFFs','最小面面积（平方米）':'Minimum Polygon Area (m²)','候选匹配 IoU 阈值（逗号分隔）':'Candidate Match IoU Thresholds (comma separated)','类别映射 JSON':'Category Mapping JSON','生成散点图':'Generate Scatter Plot','生成综合报告':'Generate Summary Report','生成空间图件':'Generate Spatial Figures','共同有效像元数':'Common Valid Pixel Count','匹配要素对数':'Matched Feature Pairs','A 数据匹配率':'A Match Rate','B 数据匹配率':'B Match Rate','面 IoU 中位数':'Median Polygon IoU','质心距离中位数':'Median Centroid Distance','面积相对误差中位数':'Median Relative Area Error','周长相对误差中位数':'Median Relative Perimeter Error','皮尔逊相关系数':'Pearson Correlation','斯皮尔曼秩相关系数':'Spearman Rank Correlation','像元皮尔逊相关系数':'Pixel Pearson Correlation','像元斯皮尔曼相关系数':'Pixel Spearman Correlation','局部决定系数':'Local R²','局部回归系数':'Local Regression Coefficient','局部相关系数':'Local Correlation','回归斜率':'Regression Slope','回归截距':'Regression Intercept','局部面积相对误差':'Local Relative Area Error','局部面 IoU':'Local Polygon IoU','局部质心距离':'Local Centroid Distance','局部周长相对误差':'Local Relative Perimeter Error','查看字段':'View Fields','导入':'Import','导入数据':'Import Data','数据格式':'Format','数据来源':'Source','空间范围':'Spatial Extent','时间跨度':'Time Span','尺度 / 分辨率':'Scale / Resolution','坐标系 / 单位':'CRS / Units','结果摘要':'Summary','基础报告':'Standard Report','AI 解读':'AI Interpretation','导出报告':'Export Report','拉帘式图层对比':'Swipe Comparison','历史运行':'Run History','尚无运行记录。创建任务后可查看历史结果。':'No runs yet. Create a task to view run history.','项目中还没有数据或任务。':'This project has no data or tasks yet.','就绪':'Ready','新建项目任务':'New Task','新建项目后将按类型整理数据并建立任务空间。':'Create a project to organize data by type and set up tasks.','项目概览':'Project Overview','比较字段':'Comparison Fields','图件':'Figures','任务草稿':'Task Draft','已有运行记录':'Run Available','从当前任务执行跨数据校验。':'Run cross-dataset validation for the current task.','已选择':'Selected','输出':'Outputs','属性':'Attributes','栅格':'Raster','几何':'Geometry','确定':'OK','运行':'Run','文件':'File','处理中':'Processing','均值误差':'Mean Error','平均绝对误差':'Mean Absolute Error','均方误差':'Mean Squared Error','均方根误差':'Root Mean Squared Error','当前':'Current','完成':'Complete','待执行':'Pending','历史记录':'History','局部 ME':'Local ME','局部 MAE':'Local MAE','局部 MSE':'Local MSE','局部 RMSE':'Local RMSE'
};
Object.assign(englishText,{
'未命名项目':'Untitled Project','暂无数据':'No data','暂无任务':'No tasks','暂无运行记录':'No runs','空目录':'Empty folder','项目内还没有交叉验证任务。':'No validation tasks in this project yet.','SAME 设置':'SAME Settings','在此配置工作台外观与项目体验':'Configure the workbench appearance and project preferences.','选择工作台的显示语言；数据字段与算法参数值保持不变。':'Choose the interface language. Data fields and algorithm values are unchanged.','切换语言立即生效，并自动保留到下次启动。':'Language changes apply immediately and are saved for the next session.','请先新建或打开项目。':'Create or open a project first.','创建时选择父文件夹；数据、任务和结果将保存在项目内。':'Choose a parent folder when creating the project. Data, tasks, and results are stored in the project.','算法运行环境':'Algorithm Runtime','配置 Rscript.exe':'Configure Rscript.exe','取消当前计算':'Cancel Current Calculation','本地算法工作台':'Local Analysis Workbench','项目已创建并保存':'Project created and saved','项目已加载':'Project loaded','项目中暂无运行记录。':'No runs in this project yet.','尚无结果文件。':'No output files yet.','局部统计':'Local Statistics','运行配置':'Run Configuration','正在执行本地算法…':'Running local algorithms…','交叉验证完成':'Validation completed','真实算法已完成，结果与参数已归档。':'Algorithms completed. Results and parameters have been archived.','执行失败：':'Execution failed: ','请选择不同数据，或同一表中的不同字段':'Choose different datasets, or different fields in the same table.','请选择唯一连接键':'Select a unique join key','参考表连接键':'Reference table join key','比较表连接键':'Comparison table join key','请选择字段':'Select a field','请选择坐标字段':'Select a coordinate field','X 坐标字段':'X Coordinate Field','Y 坐标字段':'Y Coordinate Field','坐标字段 CRS':'Coordinate Field CRS','类别字段 A':'Category Field A','类别字段 B':'Category Field B','比较波段 A':'Comparison Band A','比较波段 B':'Comparison Band B','未选择局部回归指标，无需设置带宽。':'No local regression selected. Bandwidth settings are not required.','已启用地理加权回归；带宽参数只在此分支生效。':'Geographically weighted regression is enabled. Bandwidth settings only apply to this branch.','已启用几何地理加权指标；带宽和搜索半径仅用于该分支。':'Local geometry weighting is enabled. Bandwidth and search radius only apply to this branch.','双平方核':'Bisquare','高斯核':'Gaussian','指数核':'Exponential','三次核':'Tricube','盒状核':'Boxcar','任务运行时不能切换项目':'Cannot switch projects while a task is running.','数据已导入并按类型归档':'Data imported and organized by type','请核对空间单元、时间范围、单位与字段口径。':'Verify spatial units, dates, measurement units, and field definitions.','请输入有效的带宽值':'Enter a valid bandwidth.','请输入有效的带宽区间':'Enter a valid bandwidth range.','带宽下限需小于或等于上限':'The minimum bandwidth must not exceed the maximum.','按数据类型归档，选择条目可在工作台打开':'Organized by data type. Select an entry to open it in the workbench.','尚无已完成的运行':'No completed runs','运行任务后，平台会保存结果摘要和基础报告。':'Run a task to save the result summary and standard report.','选择一次成功运行查看结果':'Select a completed run to view results','运行结果与报告':'Run Results & Reports','运行参数、算法分支、状态与关联报告可从此处追溯':'Review parameters, analysis branches, status, and associated reports.','项目记录':'Project Records','项目文件':'Project Files','列出预处理与交叉验证运行产生的图件和数据':'Charts and datasets produced by preprocessing and validation.','工作区':'Workspace','收起项目侧栏':'Collapse project sidebar','调整右侧栏宽度':'Resize right panel','调整左侧栏宽度':'Resize left sidebar','项目操作':'Project actions','最小化':'Minimize','最大化':'Maximize','还原':'Restore','输出选项':'Output Options','全局回归指标':'Global Regression Metrics','分析字段（至少两个）':'Analysis Fields (at least two)','生成类别映射':'Build Category Mapping','类别映射':'Category Mapping','使用':'Use','显示名称':'Display Name','A 值':'A Value','B 值':'B Value','添加映射':'Add Mapping','设色字段':'Color Field','分层设色':'Graduated Colors','分类方法':'Classification Method','分级数':'Number of Classes','自然间断点':'Natural Breaks (Jenks)','等间隔':'Equal Interval','分位数':'Quantiles','应用设色':'Apply Colors','自动对齐到参考网格':'Align to Reference Grid','生成差值图':'Export Difference Raster','像元局部相关系数':'Local Pixel Correlation','过原点局部回归系数':'Local Through-origin Coefficient','过原点局部 R²':'Local Through-origin R²','局部 MRE':'Local MRE','输入数据':'Input Datasets','方法分支':'Analysis Branch','已选输出':'Selected Outputs','本地导入':'Local Import','元数据':'Metadata','记录 / 像元':'Records / Pixels','存储路径':'Storage Path','输入任务名称':'Enter a task name','例如：区县人口数据对照':'Example: Population Dataset Comparison','任务会记录数据、指标选择和每次运行状态。':'Tasks retain input data, selected metrics, and run history.','智能体服务尚未配置。基础报告使用真实计算结果，不生成虚构 AI 结论。':'No agent service is configured. The standard report uses real results; no AI conclusions are fabricated.'
});
Object.assign(englishText,{
  '参数调整':'Parameter Tuning','数据处理工具':'Preprocessing Tools','可用':'Available','缺失值筛选':'Missing-Value Filtering','矢量修复':'Vector Geometry Repair','项目工具':'Project Tools','统一输入条件，处理结果作为新数据登记回项目':'Standardize inputs and register processed outputs as new project datasets.','工具已接入':'Tools Connected','原始数据不会被覆盖。':'Source datasets are never overwritten.','左右图层共用地图范围，可拖动中央分割线浏览':'Both layers share the same map extent. Drag the divider to compare them.','视觉对照':'Visual Comparison','双语切换将在统一术语和翻译校对后加入。':'English and Chinese interface translations are available in Settings.','界面评审客户端 · 算法服务待接入':'Interface review client · algorithm service pending','创建任务':'Create Task','数据类型':'Data Type','矢量':'Vector','数据 A':'Dataset A','数据 B':'Dataset B','选择字段':'Select a field','查看全部':'View All','低　━━━━　高':'Low　━━━━　High','已切换为':'Switched to ',' · 青绿色强调':' · teal accents',' · 蓝色强调':' · blue accents',' · 靛蓝强调':' · indigo accents','右侧辅助面板，':'right auxiliary panel, ',' 项':' items','从数据值生成映射':'Generate mappings from data values','已按相同类别值生成映射，请核对后确认':'Mappings were generated from shared category values. Review them before confirming.','请启动更新后的 SAME.Client.exe':'Please launch the updated SAME.Client.exe.','全屏':'Full Screen','退出全屏':'Exit Full Screen','多源空间数据对照':'Multi-Source Spatial Data Comparison','缺失值筛选':'Missing-Value Filtering','栅格重采样方法':'Raster Resampling Method','参考栅格':'Reference Raster','重采样方法':'Resampling Method','最近邻（类别数据）':'Nearest Neighbor (categorical data)','双线性（连续数据）':'Bilinear (continuous data)','三次卷积（连续数据）':'Cubic (continuous data)','平均值':'Average','选择要检查缺失值的字段':'Select fields to check for missing values','第二份数据':'Second Dataset','参考数据连接键':'Reference Dataset Join Key','比较数据连接键':'Comparison Dataset Join Key','目标坐标系 CRS':'Target Coordinate Reference System (CRS)','请选择栅格数据':'Select raster datasets','请选择属性表或矢量数据':'Select an attribute table or vector dataset','请选择矢量数据':'Select a vector dataset','请选择项目数据':'Select project data','选择参考栅格':'Select a reference raster','缺失值筛选完成':'Missing-value filtering complete','空间单元匹配完成':'Spatial-unit matching complete','坐标系转换完成':'CRS transformation complete','矢量修复完成':'Vector geometry repair complete','栅格预处理完成':'Raster preprocessing complete','处理历史':'Processing History','尚无预处理记录。':'No preprocessing history yet.','来源':'Source','产物':'Output','运行时间':'Run Time','失败':'Failed','完成':'Complete','移除':'Removed','保留':'Retained','修复':'Repaired','要素':'features','条':'rows','个':'','未知操作':'Unknown operation','缺少输出名称':'Output name is required','请至少选择两份栅格数据':'Select at least two raster datasets.','请选择一份数据':'Select a dataset.','请选择第二份数据':'Select a second dataset.','请至少勾选一个字段':'Select at least one field.','请填写目标坐标系':'Enter a target coordinate reference system.','请选择连接键':'Select join keys for both datasets.','请选择参考栅格':'Select a reference raster.'
});
englishText['参数调整']='Parameter Tuning';delete englishText['人工调参'];delete englishText['个'];
Object.assign(englishText,{
  '可视化工具':'Visualization Tools',
  '打开可视化':'Open Visualization',
  '通过拉帘对比与带宽变化查看空间数据和局部指标':'Explore spatial data and local metrics with swipe comparison and bandwidth animation.',
  'GIF 文件已生成，但客户端无法加载。请检查项目结果目录或重新生成。':'The GIF was generated, but the client could not load it. Check the project results folder or regenerate it.'
});
Object.assign(englishText,{
  '栅格对齐统一栅格坐标系、分辨率与研究范围。':'Align raster coordinate systems, resolution, and spatial extent.','缺失值筛选按选定字段移除含空值记录。':'Remove records with missing values in selected fields.','字段与空间单元匹配按唯一连接键合并两份数据，仅保留匹配记录。':'Join two datasets using unique keys and retain matched records only.','坐标系转换将矢量数据转换到指定坐标参考系。':'Reproject vector data to the specified coordinate reference system.','矢量修复修复无效几何，并移除空几何。':'Repair invalid geometries and remove empty geometries.','输入栅格（可多选）':'Input rasters (select multiple)','请输入处理结果名称':'Enter an output name','正在执行本地预处理…':'Running local preprocessing…','来源：':'Source: ','产物：':'Output: ','参数调整':'Parameter Tuning','SAME · 本地算法工作台':'SAME · Local Analysis Workbench','就绪':'Ready','数据':'data','匹配':'matched','筛选':'filtering','坐标参考系':'coordinate reference system','空':'Empty','当前':'Current','待执行':'Pending','开始':'Start'
});
Object.assign(englishText,{'常住人口':'Resident Population','人口数量':'Population Count','有效地理加权回归':'Geographically Weighted Regression','输入属性数据':'Input Attribute Data','参考数据连接键':'Reference Dataset Join Key','比较数据连接键':'Comparison Dataset Join Key'});
Object.assign(englishText,{
  '需求已整理。智能体服务尚未配置，请导入符合范围和口径的数据。':'Request recorded. The agent service is not configured; import data that matches your scope and criteria.','请检查已导入数据并确认后再继续。':'Review the imported datasets and confirm them before continuing.','当前智能体服务未配置；数据归档由项目导入功能完成。':'The agent service is not configured. Import data through the project data tools.','请核对年份、空间单元和单位；可用工具已在数据预处理中列出。':'Check years, spatial units, and measurement units. Available tools are listed under Data Preprocessing.','请确认数据、指标和参数后运行交叉验证。':'Confirm datasets, metrics, and parameters before running validation.','预处理工具':'Preprocessing Tools','栅格数据（可多选）':'Raster Datasets (select multiple)','空目录':'Empty Folder','项目：':'Project: ','本地导入':'Imported locally','记录 / 像元':'Records / Pixels','存储路径':'Storage Path','数据格式':'Data Format','坐标系 / 单位':'CRS / Units','地理数据':'Geospatial Data','失败：':'Failed: ','保存失败：':'Save failed: ','缺少 rasterio':'Missing rasterio','缺少 rasterio，无法执行栅格坐标系、分辨率和范围统一。请安装 rasterio 后重试。':'rasterio is required to align raster CRS, resolution, and extent. Install rasterio and try again.','缺少':'Missing','无法读取':'Unable to read'
});
Object.assign(englishText,{
  '属性数据':'Attribute Data','栅格数据':'Raster Data','几何信息':'Geometry Data','几何数据':'Geometry Data',' 项数据':' datasets',
  '检索与选择':'Discover & Select','获取与归档':'Acquire & Archive','预处理与校验':'Preprocess & Validate','执行交叉验证':'Run Validation','尚未选择任务':'No task selected','当前任务':'Current Task','待执行':'Pending','选择项目任务':'Select a Project Task','你':'You',
  '创建或打开项目任务后，智能体会围绕该任务持续推进。':'Create or open a project task to follow its complete workflow.','工作流持续绑定当前任务。可确认候选、补充口径，或切回人工调参。':'The workflow stays linked to this task. Review inputs, refine criteria, or adjust parameters manually.','当前没有对话。可在下方描述需求，或先新建交叉验证任务。':'No messages yet. Describe your needs below or create a validation task first.','已将需求保存到当前工作流。智能体服务尚未配置，请按步骤确认数据、指标和参数。':'Request saved to this workflow. The agent service is not configured; review data, metrics, and parameters manually.','先创建项目任务，再将需求绑定到完整工作流':'Create a project task before attaching a request to its workflow.','需求已整理。下一步会检索符合范围和口径的候选数据。':'Request recorded. The agent service is not configured; import the datasets you want to compare.','候选数据需要你确认。确认后才会进入项目数据目录。':'Review the imported candidate datasets and fields before continuing.','此界面演示数据归档步骤，真实下载和元数据抽取尚未连接。':'Imported files are organized in the project. Automated web downloads and metadata extraction are not connected.','请核对年份、空间单元和单位。预处理服务尚未接入。':'Check dates, spatial units, and measurement units. Confirm the inputs before running local algorithms.','输入校验预览完成。点击运行只保存配置检查记录，不会调用算法。':'Input review complete. The next step runs the selected local validation algorithms.','确认候选并继续':'Review Inputs & Continue','完成数据归档预览':'Review Archived Data','确认输入校验':'Confirm Input Review','预演任务并打开报告':'Run Validation & Open Report','打开本次结果与报告':'Open Results & Report','明确需求':'Clarify Request',
  '项目：':'Project: ','SAME 窗口标题栏':'SAME Window Title Bar','SAME 空间数据工作台':'SAME Spatial Data Workbench','多源空间数据对照':'Multi-source Spatial Data Comparison','本地导入':'Local Import','元数据':'Metadata',' · 元数据':' · Metadata',' · 局部统计':' · Local Statistics',' · 界面预演':' · Completed','演示':'Completed','已完成':'Completed','失败':'Failed','打开':'Open','新建任务':'New Task','交叉验证':'Validation','交叉验证任务':'Validation Task','字段与空间单元匹配':'Match Fields and Spatial Units','核对连接键与字段口径。':'Verify join keys and field definitions.','坐标系转换':'Coordinate Transformation','为距离或面积计算选取坐标系。':'Select a coordinate system for distance or area calculations.','矢量修复':'Vector Repair','检查几何有效性与匹配关系。':'Check geometry validity and feature matches.','栅格对齐':'Raster Alignment','统一栅格坐标系、分辨率与研究范围。':'Align raster coordinate systems, resolution, and analysis extent.','处理工具和属性会依据已连接算法逐步启用。':'Only connected preprocessing tools are available. Other tools are reserved for future integrations.','当前为界面演示，尚未执行数据转换。':'This tool is a preview and has not transformed any data.','拉帘对比':'Swipe Comparison','拉帘视图已复位到示例共同范围':'The comparison view has been reset to the sample extent.','拉帘只帮助观察图层差异，不替代交叉验证指标。':'Swipe comparison visualizes layer differences; it does not replace validation metrics.','选择两份数据后，在中央地图拖动分割线查看图层差异。拉帘用于视觉对照，定量结论请运行交叉验证。':'Select two datasets, then drag the divider to compare them. Run validation for quantitative results.','请选择数据 A 和数据 B':'Select dataset A and dataset B.','请选择项目数据':'Select project data.','请选择两份几何数据':'Select two geometry datasets.','请先选择项目数据。':'Select project data first.','请先运行 setup_client.bat 安装算法环境':'Run setup_client.bat to configure the algorithm environment.','局部窗口至少为 3 个像元':'The local window must contain at least 3 pixels.','地理加权带宽和搜索半径倍数必须大于 0':'Geographically weighted bandwidth and search radius must be greater than 0.','请输入有效的带宽区间和搜索步长':'Enter a valid bandwidth range and search step.','全局回归指标':'Global Regression Metrics','像元 OLS R²':'Pixel OLS R²','像元回归斜率':'Pixel Regression Slope','像元回归截距':'Pixel Regression Intercept','比较波段 ':'Comparison Band ','类别字段 ':'Category Field ','个邻居':'neighbors','米':'m','主题':'Theme','输入处理结果名称':'Enter a name for the processed output','基础报告与 AI 解读':'Standard Report & AI Interpretation','处理产物和来源关系记录在项目中':'Processed outputs and their sources are recorded in the project.','处理历史':'Processing History','按当前数据分支选择适用操作':'Choose an operation for the selected data type.','确认输入':'Confirm Inputs','生成差值 GeoTIFF':'Create Difference GeoTIFF','添加类别映射':'Add Category Mapping','删除映射':'Remove Mapping','数据预览':'Data Preview','工作流':'Workflow','打开拉帘对比':'Open Swipe Comparison','算法接口预留':'Algorithm Integration Reserved','待连接':'Not Connected','操作':'Action','属性字段':'Attribute Field','项目文件':'Project Files','报告':'Report','拉帘分割位置':'Swipe Divider Position','复位分割线':'Reset Divider','显示全部范围':'Show Full Extent','示例图层':'Sample Layer','示例空间范围 · 缩放、平移预览':'Sample extent · zoom and pan preview','输出名称':'Output Name','数值字段':'Numeric Field','项目数据':'Project Data','空间范围':'Spatial Extent','数据格式':'Data Format','数据来源':'Data Source','坐标系 / 单位':'Coordinate System / Units','存储路径':'Storage Path','属性检验':'Attribute Validation','栅格检验':'Raster Validation','几何检验':'Geometry Validation','未选择局部回归指标，无需设置带宽。':'No local regression metric is selected; bandwidth settings are not required.','已启用地理加权回归；带宽参数只在此分支生效。':'Geographically weighted regression is enabled. Bandwidth settings only apply to this branch.','已启用几何地理加权指标；带宽和搜索半径仅用于该分支。':'Local geometry weighting is enabled. Bandwidth and search radius only apply to this branch.','结果与报告保存在项目历史中':'Results and reports are saved in the project history.','每个任务记录比较对象、指标和运行':'Each task records its inputs, metrics, and runs.','在此配置工作台外观与项目体验':'Configure the workbench appearance and project preferences.','选择工作台的显示语言；数据字段与算法参数值保持不变。':'Choose the interface language. Data fields and algorithm values remain unchanged.','选择参考数据和比较数据后，可继续配置指标。':'Select reference and comparison datasets to configure metrics.','尚无运行记录。创建任务后可查看历史结果。':'No run history yet. Create and run a task to view results.','运行任务后，平台会保存结果摘要和基础报告。':'Run a task to save its result summary and standard report.','运行配置':'Run Configuration','局部统计':'Local Statistics','执行失败：':'Execution failed: ','正在执行本地算法…':'Running local algorithms…','交叉验证完成':'Validation completed','真实算法已完成，结果与参数已归档。':'Algorithms completed. Results and parameters have been archived.','运行任务':'Run Task','暂未连接':'Not Connected','确认并继续':'Confirm & Continue','切换语言立即生效，并自动保留到下次启动。':'Language changes apply immediately and are saved for the next session.','请输入有效的带宽值':'Enter a valid bandwidth.','带宽下限需小于或等于上限':'The minimum bandwidth must not exceed the maximum.','请至少勾选一项指标或图件':'Select at least one metric or output.','参考表连接键':'Reference Table Join Key','比较表连接键':'Comparison Table Join Key','请选择唯一连接键':'Select a unique join key','坐标字段 CRS':'Coordinate Field CRS','X 坐标字段':'X Coordinate Field','Y 坐标字段':'Y Coordinate Field','类别字段 A':'Category Field A','类别字段 B':'Category Field B','比较字段 A':'Comparison Field A','比较字段 B':'Comparison Field B','参考数据':'Reference Dataset','比较数据':'Comparison Dataset','选择或创建项目任务后，参数会显示在这里。':'Parameters appear here after you select or create a task.','报告':'Report','请核对空间单元、时间范围、单位与字段口径。':'Verify spatial units, dates, measurement units, and field definitions.','当前没有对话。可在下方描述需求，或先新建交叉验证任务。':'No messages yet. Describe your needs below or create a validation task first.'
});
Object.assign(englishText,{
  '分析运行':'Analysis Runs','最近运行':'Recent Runs','导入或检索数据':'Import or Discover Data','校验与预处理':'Validation & Preprocessing','用于新建任务':'Use in New Task','选择预处理操作':'Select a Preprocessing Tool','选择操作、输入数据和参数，运行后将生成项目派生数据。':'Choose a tool and configure its inputs and parameters. Running it creates derived project data.','右侧辅助面板':'Right Auxiliary Panel','调整项目侧栏宽度':'Resize the Project Sidebar','请从 SAME.Client 桌面程序中执行此操作。':'Run this operation from the SAME.Client desktop application.','操作超时 / Operation timed out':'Operation timed out',' · 选择比较对象、指标和输出图件。':' · Select comparison datasets, metrics, and outputs.','请先选择两份几何数据':'Select two vector datasets first.','已创建项目任务':'Validation task created.','按选定字段移除含空值记录。':'Remove records with missing values in selected fields.','按唯一连接键合并两份数据，仅保留匹配记录。':'Join two datasets using unique keys and retain matched records only.','将矢量数据转换到指定坐标参考系。':'Reproject vector data to the specified coordinate reference system.','修复无效几何，并移除空几何。':'Repair invalid geometries and remove empty geometries.','工作流持续绑定当前任务。可确认候选、补充口径，或切回参数调整。':'The agent workflow remains linked to the active task. Review candidate inputs, refine criteria, or adjust parameters.','正在执行本地算法 / Running local algorithms':'Running local algorithms','项目已创建并保存':'Project created and saved.','项目已加载':'Project loaded.','数据已导入并按类型归档':'Data imported and organized by type.','请先新建或打开项目。':'Create or open a project first.','交叉验证完成':'Validation completed','请先运行 setup_client.bat 安装算法环境':'Run setup_client.bat to install the algorithm environment first.','这会在当前预览中创建空项目状态。项目文件夹和数据复制尚未接入。':'This creates an empty project state in the current preview. Project folder creation and data copying are not connected.'
  ,'显示第 ':'Rows ',' 行，共 ':' of ',' 行':' rows','上一页':'Previous','下一页':'Next','正在读取表格…':'Loading table…','表格读取失败':'Could not read the table'
});
Object.assign(englishText,{
  '请至少选择两个栅格数据集后再执行预处理。':'Select at least two raster datasets before preprocessing.','不支持的重采样方法：':'Unsupported resampling method: ','参考栅格没有可读取波段：':'Reference raster has no readable bands: ','参考栅格缺少坐标系定义：':'Reference raster has no coordinate reference system: ','栅格缺少坐标系定义：':'Raster has no coordinate reference system: ','对齐输出路径与源文件冲突，已拒绝覆盖：':'Alignment output matches its input; overwriting was prevented: ','栅格必须是单波段：':'Raster must contain one band: ',' 当前为 ':'; found ',' 个波段':' band(s)','栅格预处理完成：已对齐 ':'Raster preprocessing complete: aligned ',' 个数据集。':' datasets.','缺少 rasterio，无法执行栅格坐标系、分辨率和范围统一。请安装 rasterio 后重试。':'rasterio is required to align raster coordinate systems, resolution, and extent. Install rasterio and try again.','运行预处理':'Run Preprocessing','右侧辅助面板，展开右侧栏':'Right auxiliary panel, Expand right panel','右侧辅助面板，收起右侧栏':'Right auxiliary panel, Collapse right panel'
});
Object.assign(englishText,{
  '输出全局误差分布图':'Export Global Error Distribution',
  '输出局部 R² 分布图':'Export Local R² Distribution',
  '输出局部系数分布图':'Export Local Coefficient Distribution',
  '输出局部专题图':'Export Local Thematic Maps',
  '生成差值 GeoTIFF':'Export Difference GeoTIFF',
  '生成综合报告':'Generate Summary Report',
  '生成空间图件':'Generate Spatial Figures'
});
Object.assign(englishText,{
  '当前地图图层':'Visible Map Layers','请选择两份空间数据用于拉帘对比':'Select two spatial datasets for swipe comparison',
  '请选择两份不同的空间数据':'Select two different spatial datasets','连接键':'Join Key','局部 R² 中位数':'Local R² (median)',
  '局部回归系数中位数':'Local Coefficient (median)','局部相关系数中位数':'Local Correlation (median)',
  '局部 ME 中位数':'Local ME (median)','局部 MAE 中位数':'Local MAE (median)','局部 MRE 中位数':'Local MRE (median)',
  '局部 RMSE 中位数':'Local RMSE (median)','有效样本数':'Valid Samples','剔除样本数':'Dropped Samples',
  '正在按地理坐标生成图层预览':'Rendering Georeferenced Layers','正在统一可见图层的坐标系和联合范围，请稍候。':'Aligning visible layers to one CRS and union extent. Please wait.',
  '未选择空间图层':'No Spatial Layers Selected','勾选左侧图层后，将按真实地理位置显示。':'Select layers on the left to display their geographic positions.',
  '空间图层加载失败':'Spatial Layer Preview Failed','请检查数据与坐标系，点击“刷新”重试。':'Check the data and CRS, then click Refresh to retry.',
  '请在 SAME 桌面客户端中查看真实空间图层。':'Open the SAME desktop client to view real spatial layers.',
  '预览缩放':'Preview Zoom','共同坐标系':'Shared CRS','联合范围':'Union Extent',
  '单独导入两份数据时，请选择能够唯一标识同一空间单元的连接键。':'For separate datasets, select unique keys identifying the same spatial units.'
});
Object.assign(englishText,{
  '表格结构整理':'Table Layout Preparation',
  '从 Excel 指定工作表、表头和行列范围提取属性表；公式使用已缓存值。':'Extract an attribute table from an Excel sheet with a selected header and cell range. Formulas use cached values.',
  '按唯一连接键合并属性表或矢量数据，仅保留匹配记录。':'Join tables or vector attributes using unique keys; retain matched records only.',
  '对带几何信息的属性数据转换坐标系，保留字段并输出属性数据 GPKG。':'Reproject spatial attribute data, preserve fields, and export an attribute GeoPackage.',
  '整理空间属性数据的无效或空几何，保留属性并输出属性数据 GPKG。':'Repair invalid or empty geometry, preserve attributes, and export an attribute GeoPackage.',
  '按唯一连接键匹配 Shapefile，输出属性数据 GPKG 用于属性交叉验证，避免长字段名被截断。':'Match Shapefiles by unique keys and export an attribute GeoPackage, preserving long field names for attribute validation.',
  '转换 Shapefile 坐标系，输出仍为几何数据 SHP。':'Reproject a Shapefile and retain the geometry-data SHP format.',
  '修复 Shapefile 无效几何并移除空几何，输出仍为几何数据 SHP。':'Repair invalid Shapefile geometry and remove empty features; retain the geometry-data SHP format.',
  '未选择项目任务':'No Project Task Selected','请先创建或选择项目任务，再开始智能体工作流。':'Create or select a project task before starting the agent workflow.',
  '重新加载':'Reload','刷新':'Refresh','请先导入两份空间数据，并选择数据 A 和数据 B。':'Import two spatial datasets, then select datasets A and B.',
  '空间图层预览响应不完整':'Incomplete spatial layer preview response','图层预览图像无法读取':'Unable to load layer preview image',
  '请在 SAME 桌面客户端中导入真实数据后进行拉帘对比。':'Import real data in the SAME desktop client to use swipe comparison.',
  '地图文档 / 项目数据':'Map Document / Project Data','图层已按共同坐标系与联合范围显示。':'Layers are displayed using one CRS and union extent.'
});
Object.assign(englishText,{
  '局部 R²':'Local R²','地图':'Map','全图':'Full Extent','隐藏图层':'Hide Layers','显示图层':'Show Layers',
  '项目数据保存在左侧项目目录。此处管理当前地图中的图层显示。':'Project datasets are listed on the left. Manage visible map layers here.',
  '添加项目数据':'Add Project Data','添加图层':'Add Layer','将项目数据添加到地图':'Add Project Data to the Map',
  '栅格图层会在此显示。滚轮缩放地图，按住拖动平移。':'Spatial layers appear here. Scroll to zoom and drag to pan.',
  '勾选项目图层即可添加到当前地图。':'Select a project layer to add it to the current map.',
  '描述你希望比较的数据和分析目标。':'Describe the datasets and analysis goals you want to compare.'
});
Object.assign(englishText,{
  '运行成功':'Run Succeeded','运行失败':'Run Failed','属性数据预处理':'Attribute Data Preprocessing',
  '栅格数据预处理':'Raster Data Preprocessing','几何数据预处理':'Geometry Data Preprocessing'
});
Object.assign(englishText,{
  '参考数据与比较数据':'Reference and Comparison Datasets','有效样本数':'Valid Samples','均值':'Mean','中位数':'Median',
  '标准差':'Standard Deviation','最小值':'Minimum','下四分位数':'Q1','上四分位数':'Q3','最大值':'Maximum','打开图层':'Open Layer'
});
const translationKeys=Object.keys(englishText).filter(key=>key.length>1).sort((left,right)=>right.length-left.length);
const translationPattern=new RegExp(translationKeys.map(key=>key.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|'),'g');
function translateValue(value){
  if(state.language!=='en')return value;
  if(typeof value!=='string')return value;
  if(englishText[value])return englishText[value];
  if(/^第 \d+ 步 \/ \d+$/.test(value))return value.replace(/^第 (\d+) 步 \/ (\d+)$/,'Step $1 / $2');
  const separator=value.indexOf(' / ');
  if(separator>=0&&/[\u3400-\u9fff]/.test(value.slice(0,separator))&&/^[A-Za-z]+\s+[A-Za-z]/.test(value.slice(separator+3))&&!/[\u3400-\u9fff]/.test(value.slice(separator+3)))return value.slice(separator+3);
  const translated=value.replace(translationPattern,key=>englishText[key]);
  return /[\u3400-\u9fff]/.test(translated)?value:translated;
}
function translateNode(node){
  if(node.nodeType===Node.TEXT_NODE){
    if(node.parentElement?.closest('[translate="no"]'))return;
    const current=node.nodeValue||'',previous=translationOriginals.get(node);
    const original=previous&&(current===previous.translated||current===previous.original)?previous.original:current,translated=translateValue(original);
    translationOriginals.set(node,{original,translated});
    if(node.nodeValue!==translated)node.nodeValue=translated;
    return;
  }
  if(node.nodeType!==Node.ELEMENT_NODE)return;
  if(node.closest('[translate="no"]'))return;
  for(const attribute of ['title','aria-label','placeholder']){
    if(!node.hasAttribute(attribute))continue;
    let originals=attributeOriginals.get(node);if(!originals){originals={};attributeOriginals.set(node,originals);}
    const current=node.getAttribute(attribute),previous=originals[attribute];
    const original=previous&&(current===previous.translated||current===previous.original)?previous.original:current,translated=translateValue(original);
    originals[attribute]={original,translated};if(current!==translated)node.setAttribute(attribute,translated);
  }
  for(const child of node.childNodes)translateNode(child);
}
function changeLanguage(language){
  state.language=language==='en'?'en':'zh-CN';localStorage.setItem('same-language',state.language);
  document.documentElement.lang=state.language;document.title=state.language==='en'?'SAME Spatial Data Workbench':'SAME 空间数据工作台';renderAll();if(state.activeDoc==='data')renderData();translateNode(document.body);$('#settings-language select').value=state.language;
}
function initializeLanguage(){
  const selector=$('#settings-language select');selector.disabled=false;selector.replaceChildren(new Option('简体中文','zh-CN'),new Option('English','en'));selector.value=state.language;
  selector.addEventListener('change',()=>changeLanguage(selector.value));
  $('#page-overview .page-kicker').textContent='工作区';
  document.documentElement.lang=state.language;document.title=state.language==='en'?'SAME Spatial Data Workbench':'SAME 空间数据工作台';translateNode(document.body);
  languageObserver=new MutationObserver(records=>{for(const record of records){if(record.type==='characterData'||record.type==='attributes')translateNode(record.target);else for(const node of record.addedNodes)translateNode(node);}});
  languageObserver.observe(document.body,{childList:true,characterData:true,attributes:true,attributeFilter:['title','aria-label','placeholder'],subtree:true});
}
function desktopRequest(method,payload={},timeout=300000){
  if(!window.chrome?.webview)return Promise.reject(new Error('请从 SAME.Client 桌面程序中执行此操作。'));
  const id='same-rpc-'+(++desktopRequestCounter);
  return new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>{pendingDesktopRequests.delete(id);reject(new Error('操作超时 / Operation timed out'));},timeout);
    pendingDesktopRequests.set(id,{resolve,reject,timer});window.chrome.webview.postMessage({type:'rpc',id,method,payload});
  });
}

function startDownloadProgressPolling(progressId){
  clearTimeout(downloadProgressTimer);
  const poll=async()=>{
    if(!discoveryBusy||state.agentDiscovery.progressId!==progressId)return;
    try{
      const progress=await desktopRequest('downloadProgress',{progressId},10000);
      if(discoveryBusy&&state.agentDiscovery.progressId===progressId&&progress?.progressId===progressId){
        state.agentDiscovery.progress=progress;updateAgent();
      }
    }catch{}
    if(discoveryBusy&&state.agentDiscovery.progressId===progressId)
      downloadProgressTimer=setTimeout(poll,500);
  };
  poll();
}

function formatTransferSize(value){
  const bytes=Number(value)||0;
  if(bytes>=1024**3)return `${(bytes/1024**3).toFixed(2)} GB`;
  if(bytes>=1024**2)return `${(bytes/1024**2).toFixed(1)} MB`;
  if(bytes>=1024)return `${(bytes/1024).toFixed(0)} KB`;
  return `${bytes} B`;
}

function downloadProgressItems(discovery){
  const progress=discovery?.progress;
  if(Array.isArray(progress?.items)&&progress.items.length)return progress.items;
  return (discovery?.result?.downloads||[]).map(record=>({
    candidateId:record.candidate_id,
    title:record.title||'公开栅格数据',
    portal:record.portal||'',
    status:record.status==='success'?'complete':'error',
    transferredBytes:record.transferred_bytes||record.bytes||0,
    totalBytes:record.bytes||0,
    percent:record.status==='success'?100:null,
    message:record.status==='success'?'下载并通过 GeoTIFF 校验':record.message||'下载失败',
  }));
}

function renderDownloadProgress(discovery){
  const items=downloadProgressItems(discovery);
  const card=makeElement('div','','download-progress-card');
  const completed=items.filter(item=>item.status==='complete').length;
  const active=discoveryBusy&&['download','retry'].includes(discovery?.phase);
  card.append(makeElement('div',`下载进度　${completed} / ${items.length} 份完成`,'download-progress-heading'));
  if(!items.length){
    const row=makeElement('div','','download-progress-item');
    row.append(makeElement('span','已确认数据，正在连接下载服务…','download-progress-name'));
    row.append(makeElement('span','','download-progress-track indeterminate'));
    card.append(row);
    return card;
  }
  for(const item of items){
    const status=item.status||'queued';
    const row=makeElement('div','','download-progress-item '+status);
    const label=makeElement('span',item.title||'公开栅格数据','download-progress-name');
    const hasPercent=item.percent!==null&&item.percent!==undefined&&Number.isFinite(Number(item.percent));
    const percent=hasPercent?`${Math.round(Number(item.percent))}%`:'';
    row.append(label,makeElement('strong',percent,'download-progress-percent'));
    const track=makeElement('span','','download-progress-track');
    const fill=makeElement('span','','download-progress-fill');
    if(status==='downloading'&&item.percent==null)track.classList.add('indeterminate');
    else fill.style.width=`${Math.max(0,Math.min(100,Number(item.percent)||0))}%`;
    track.append(fill);row.append(track);
    const transferText=item.totalBytes
      ?`${formatTransferSize(item.transferredBytes)} / ${formatTransferSize(item.totalBytes)}`
      :Number(item.transferredBytes)>0?`已接收 ${formatTransferSize(item.transferredBytes)}`:'';
    row.append(makeElement('small',[item.message||'',transferText].filter(Boolean).join(' · '),'download-progress-detail'));
    card.append(row);
  }
  if(!active&&discovery?.result?.status==='download_partial')
    card.append(makeElement('small','失败项可在对话中的检索卡片重试。','download-progress-note'));
  return card;
}

function activeTask(){return state.tasks.find(item=>item.id===state.activeTaskId)||null;}
function getData(id){return state.data.find(item=>item.id===id)||null;}
function makeElement(tag,text='',className=''){
  const node=document.createElement(tag);node.textContent=text;if(className)node.className=className;return node;
}
function makeLiteral(tag,text='',className=''){
  const node=makeElement(tag,text,className);node.setAttribute('translate','no');return node;
}
function postToDesktop(message){if(window.chrome&&window.chrome.webview)window.chrome.webview.postMessage(message);}
function setStatus(message){$('#status-label').textContent=message;translateNode($('#status-label'));}
function applyTheme(theme,notify=true){
  const valid=['green','blue','dark'].includes(theme)?theme:'green';
  state.theme=valid;document.documentElement.dataset.theme=valid;localStorage.setItem('same-theme',valid);
  $$('[data-theme-choice]').forEach(button=>button.classList.toggle('selected',button.dataset.themeChoice===valid));
  postToDesktop({type:'theme',value:valid});
  if(notify)setStatus('已切换为'+{green:'海松青',blue:'测绘蓝',dark:'暮色靛'}[valid]+'主题');
}
function resizeSides(){
  const explorer = $('#explorer'), panel = $('#right-panel');
  const compact = window.innerWidth <= 820;
  const total = Math.max(0, window.innerWidth - 52 - 365);
  const left = Math.min(state.widths.explorer, panel.classList.contains('closed') ? total : total-255);
  const right = Math.min(state.widths.panel, total-(explorer.hidden ? 0 : left));
  for(const [element,width,side] of [[explorer,left,'explorer'],[panel,right,'panel']]){
    const closed=side==='panel'&&panel.classList.contains('closed');
    element.style.width = compact ? '' : closed ? '0px' : Math.max(0,width)+'px';
    $('#'+side+'-resize').setAttribute('aria-valuenow',String(Math.round(width)));
  }
  $('#explorer-resize').hidden=compact||explorer.hidden;
  $('#panel-resize').hidden=compact||panel.classList.contains('closed');
}
function setSideWidth(side,width){
  const min=side==='explorer'?178:255, max=side==='explorer'?390:500;
  state.widths[side]=Math.round(Math.max(min,Math.min(max,width)));
  localStorage.setItem('same-'+side+'-width',String(state.widths[side]));
  resizeSides();
}
function beginResize(event,side){
  if(window.innerWidth<=820||event.button!==0)return;
  event.preventDefault();event.currentTarget.setPointerCapture(event.pointerId);
  const element=side==='explorer'?$('#explorer'):$('#right-panel');
  currentResize={side,pointerId:event.pointerId,startX:event.clientX,startWidth:element.offsetWidth};
  document.body.classList.add('body-resizing');
}
function moveResize(event){
  if(!currentResize||event.pointerId!==currentResize.pointerId)return;
  const delta=event.clientX-currentResize.startX;
  setSideWidth(currentResize.side,currentResize.startWidth+(currentResize.side==='explorer'?delta:-delta));
}
function endResize(event){if(!currentResize||event.pointerId!==currentResize.pointerId)return;currentResize=null;document.body.classList.remove('body-resizing');}
function setPanelVisible(visible){
  const panel=$('#right-panel'),toggle=$('#panel-toggle');
  panel.classList.toggle('closed',!visible);panel.setAttribute('aria-hidden',String(!visible));
  $('#panel-resize').hidden=!visible||window.innerWidth<=820;
  toggle.setAttribute('aria-expanded',String(visible));const toggleTitle=visible?'收起右侧栏':'展开右侧栏';toggle.title=state.language==='en'?translateValue(toggleTitle):toggleTitle;toggle.setAttribute('aria-label',state.language==='en'?translateValue('右侧辅助面板，'+toggleTitle):'右侧辅助面板，'+toggleTitle);
  if(visible && window.innerWidth<=820)showExplorer(false);
  resizeSides();
}
function showExplorer(visible){$('#explorer').hidden=!visible;if(visible&&window.innerWidth<=820)setPanelVisible(false);resizeSides();}
function activateSection(section,forceOpen=false){
  const wasActive=state.activeSection===section;state.activeSection=section;
  $$('.activity-button').forEach(button=>button.classList.toggle('active',button.dataset.section===section));
  $$('.explorer-view').forEach(view=>view.hidden=view.dataset.explorerView!==section);
  $('#explorer-title').textContent={project:'项目与数据',process:'预处理',visual:'可视化',results:'结果与报告',settings:'设置'}[section];
  if(wasActive&&!forceOpen){showExplorer($('#explorer').hidden);return;}
  showExplorer(true);renderExplorer();
  if(section==='settings')openDocument('settings');
  if(section==='process')openDocument('preprocess');
  if(section==='visual'){renderVisualSources();openDocument('visual');}
  if(section==='results')openDocument('history');
}
function docLabel(doc){
  if(doc.id==='task')return state.tasks.find(task=>task.id===doc.taskId)?.name||'交叉验证任务';
  if(doc.id==='data')return getData(doc.dataId)?.name||'数据预览';
  if(doc.id==='run')return state.runs.find(run=>run.id===doc.runId)?.id||definitions.report.label;
  return definitions[doc.id]?.label||doc.label;
}
function renderTabs(){
  const root=$('#document-tabs');root.replaceChildren();
  for(const doc of documents){
    const button=makeElement('button','', 'document-tab'+(doc===activeDocument?' active':''));button.type='button';button.dataset.docIndex=String(documents.indexOf(doc));
    const label=makeElement('span',(doc.icon||definitions[doc.id]?.icon||'▦')+'　'+docLabel(doc));if(doc.id==='task'||doc.id==='data')label.setAttribute('translate','no');button.append(label);
    if(!doc.pinned)button.append(makeElement('span','×','tab-close'));root.append(button);
  }
}
function activateDocument(doc){
  if(doc.id==='task'&&(agentBusy||taskRunning)&&doc.taskId!==state.activeTaskId){setStatus('当前任务仍在运行，请先取消或等待任务结束。');return;}
  activeDocument=doc;
  state.activeDoc=doc.id==='run'?'report':doc.id;
  if(doc.id==='task'){
    const task=state.tasks.find(value=>value.id===doc.taskId);
    if(task&&task.id!==state.activeTaskId)selectTaskContext(task);
    renderTask();updateAgent();
  }
  if(doc.id==='run')state.activeReportId=doc.runId;
  if(state.activeDoc==='report')renderReport();
  if(doc.id==='history')renderHistory();
  if(doc.id==='outputs')renderOutputs();
  if(doc.id==='settings')renderSettings();
  $$('.document-page').forEach(page=>page.hidden=page.id!=='page-'+state.activeDoc);
  if(doc.id==='data'){state.currentDataId=doc.dataId;renderData();}
  else updateAttributeDock(false);
  if(doc.id==='visual'){renderVisualSources();setVisualTab(state.visual.tab||'swipe');}
  if(window.innerWidth<=820)showExplorer(false);
  renderExplorer();renderTabs();
  $('.document-tab.active')?.scrollIntoView({block:'nearest',inline:'nearest'});
}
function openDocument(id,label='',extra={}){
  let doc=documents.find(item=>item.id===id&&item.taskId===extra.taskId&&item.dataId===extra.dataId&&item.runId===extra.runId);
  if(!doc){doc={...definitions[id],id,label:label||definitions[id]?.label||id,...extra};documents.push(doc);}
  activateDocument(doc);
  if(id==='settings'&&extra.tab==='language')$('#settings-language').scrollIntoView({block:'center'});
  return doc;
}
function closeDocument(doc){
  if(doc.pinned)return;
  const index=documents.indexOf(doc);documents.splice(index,1);
  if(activeDocument===doc)activateDocument(documents[Math.max(0,index-1)]);
  else renderTabs();
}
function renderDataTree(){
  const root=$('#data-tree');root.replaceChildren();
  for(const kind of dataKinds){
    const group=document.createElement('details');group.className='data-group';group.open=true;group.dataset.kind=kind;
    const summary=makeElement('summary',taskKinds[kind].folder+' ('+state.data.filter(item=>item.kind===kind).length+')');group.append(summary);
    const entries=state.data.filter(item=>item.kind===kind);
    if(!entries.length)group.append(makeElement('div','暂无数据','tree-empty'));
    for(const item of entries){
      const row=makeElement('button','', 'tree-row'+(state.currentDataId===item.id?' selected':''));row.type='button';row.dataset.dataId=item.id;
      row.append(makeElement('span',kind==='attribute'?'▤':kind==='raster'?'▦':'◇','tree-file-icon'),makeLiteral('span',item.name),makeElement('small',item.format));group.append(row);
    }
    root.append(group);
  }
}
function renderExplorer(){
  renderDataTree();
  const tasks=$('#task-tree');tasks.replaceChildren();
  for(const item of state.tasks){
    const row=makeElement('button','', 'tree-row'+(item.id===state.activeTaskId?' selected':''));row.type='button';row.dataset.taskId=item.id;
    row.append(makeElement('span','●','tree-file-icon'),makeLiteral('span',item.name),makeElement('small',taskKinds[item.kind].short));tasks.append(row);
  }
  if(!state.tasks.length)tasks.append(makeElement('div','暂无任务','tree-empty'));
  $('#project-empty').hidden=Boolean(state.data.length||state.tasks.length);
  const runs=$('#run-tree');runs.replaceChildren();
  if(!state.runs.length)runs.append(makeElement('div','暂无运行记录','tree-empty'));
  for(const run of [...state.runs].reverse().slice(0,5)){
    const row=makeElement('button','', 'tree-row');row.type='button';row.dataset.runId=run.id;
    row.append(makeElement('span','◷','tree-file-icon'),makeLiteral('span',run.taskName+' · '+run.id),makeElement('small','演示'));runs.append(row);
  }
  renderOverview();
}
function renderOverview(){
  const projectLabel=state.language==='en'&&state.project==='未命名项目'?'Untitled Project':state.project;
  for(const selector of ['#project-name','#overview-title','#caption-project'])$(selector).setAttribute('translate','no');
  $('#project-name').textContent=projectLabel;$('#overview-title').textContent=projectLabel;$('#caption-project').textContent=projectLabel;
  $('#status-project').replaceChildren(makeElement('span',state.language==='en'?'Project: ':'项目：'),makeLiteral('span',projectLabel));postToDesktop({type:'title',value:projectLabel});
  const root=$('#overview-data');root.replaceChildren();
  for(const kind of dataKinds){
    const card=makeElement('article','','data-category-card'),items=state.data.filter(item=>item.kind===kind);
    card.append(makeElement('strong',(kind==='attribute'?'▤':kind==='raster'?'▦':'◇')+'　'+taskKinds[kind].folder));
    card.append(makeElement('p',items.length+' 项数据'));
    for(const item of items.slice(0,3)){
      const button=makeElement('button','','data-preview-link');button.type='button';button.dataset.dataId=item.id;
      button.append(makeLiteral('span',item.name),makeElement('small','打开'));card.append(button);
    }
    if(!items.length)card.append(makeElement('span','空目录','tree-empty'));root.append(card);
  }
  const taskRoot=$('#overview-tasks');taskRoot.replaceChildren();
  if(!state.tasks.length)taskRoot.append(makeElement('p','项目内还没有交叉验证任务。','muted-note'));
  for(const item of state.tasks){
    const button=makeElement('button','','overview-task-link');button.type='button';button.dataset.taskId=item.id;
    button.append(makeLiteral('strong',item.name),makeElement('small',taskKinds[item.kind].short));taskRoot.append(button);
  }
  const runRoot=$('#overview-runs');runRoot.replaceChildren();
  if(!state.runs.length)runRoot.append(makeElement('p','尚无运行记录。创建任务后可查看历史结果。','muted-note'));
  for(const run of [...state.runs].reverse().slice(0,4)){
    const button=makeElement('button','','run-link');button.type='button';button.dataset.runId=run.id;
    button.append(makeLiteral('strong',run.taskName),makeElement('small',run.id+' · '+runStatusLabel(run)));runRoot.append(button);
  }
}
function isVectorData(item){return Boolean(item&&(item.hasGeometry||['SHP','GPKG','GEOJSON','JSON','KML','KMZ','GML'].includes(String(item.format||'').toUpperCase())));}
function hasMapPreview(item){return Boolean(item&&(item.kind==='raster'||isVectorData(item)));}
function canPageAttributes(item){return Boolean(item&&(isVectorData(item)||String(item.format).toUpperCase()==='CSV'));}
let dataPreviewState={id:'',offset:0,pageSize:50,total:0,request:0};
function renderDataPreviewRows(fields,records){
  const headers=$('#data-columns'),body=$('#data-rows');headers.replaceChildren();body.replaceChildren();
  const header=document.createElement('tr');for(const field of fields||[])header.append(makeLiteral('th',field));headers.append(header);
  for(const record of records||[]){const row=document.createElement('tr');for(const field of fields||[])row.append(makeLiteral('td',String(record[field]??'')));body.append(row);}
}
function renderDataPagination(){
  const root=$('#data-pagination');root.replaceChildren();
  if(!dataPreviewState.id||!Number.isFinite(dataPreviewState.total)){root.hidden=true;return;}
  root.hidden=false;
  const start=dataPreviewState.total?dataPreviewState.offset+1:0;
  const end=Math.min(dataPreviewState.offset+dataPreviewState.pageSize,dataPreviewState.total);
  const label=makeElement('span',`显示第 ${start}–${end} 行，共 ${dataPreviewState.total.toLocaleString()} 行`,'data-pagination-label');
  const previous=makeElement('button','上一页','secondary-button');previous.type='button';previous.dataset.dataPage='previous';previous.disabled=dataPreviewState.offset===0;
  const next=makeElement('button','下一页','secondary-button');next.type='button';next.dataset.dataPage='next';next.disabled=end>=dataPreviewState.total;
  root.append(label);
  if(dataPreviewState.total>dataPreviewState.pageSize)root.append(previous,next);
}
async function loadDataPreviewPage(item,offset){
  if(!canPageAttributes(item))return;
  const request=++dataPreviewState.request;dataPreviewState.id=item.id;dataPreviewState.offset=offset;
  const root=$('#data-pagination');root.hidden=false;root.replaceChildren(makeElement('span','正在读取表格…','data-pagination-label'));
  try{
    const page=await desktopRequest('dataPreviewPage',{id:item.id,offset,pageSize:dataPreviewState.pageSize});
    if(request!==dataPreviewState.request||state.currentDataId!==item.id||$('#data-table').hidden)return;
    dataPreviewState.total=page.row_count;
    renderDataPreviewRows(page.fields,page.rows);
    renderDataPagination();
  }catch(error){
    if(request!==dataPreviewState.request||state.currentDataId!==item.id||$('#data-table').hidden)return;
    root.replaceChildren(makeElement('span',error.message||'表格读取失败','data-pagination-label'));
  }
}
function updateAttributeDock(open){
  const dock=$('#attribute-dock'),table=$('#data-table');
  const target=open?dock:$('#inline-data-table');
  if(table.parentElement!==target)target.append(table);
  dock.hidden=!open;
}
function bindAttributeDockResize(){
  const handle=$('#attribute-dock-resize'),dock=$('#attribute-dock');
  function resize(height){
    const max=dock.parentElement.clientHeight*.55;
    dock.style.setProperty('--attribute-dock-height',Math.min(max,Math.max(112,height))+'px');
  }
  let drag=null;
  handle.addEventListener('pointerdown',event=>{
    if(event.button!==0)return;
    drag={id:event.pointerId,y:event.clientY,height:dock.clientHeight};
    handle.setPointerCapture(event.pointerId);event.preventDefault();
  });
  handle.addEventListener('pointermove',event=>{
    if(drag?.id===event.pointerId)resize(drag.height+drag.y-event.clientY);
  });
  handle.addEventListener('lostpointercapture',()=>{drag=null;});
  handle.addEventListener('keydown',event=>{
    if(!['ArrowUp','ArrowDown'].includes(event.key))return;
    event.preventDefault();resize(dock.clientHeight+(event.key==='ArrowUp'?24:-24));
  });
}
function renderData(){
  const item=getData(state.currentDataId);if(!item)return;
  if(dataPreviewState.id!==item.id)dataPreviewState={id:item.id,offset:0,pageSize:50,total:0,request:dataPreviewState.request};
  $('#data-title').setAttribute('translate','no');$('#data-preview-heading').setAttribute('translate','no');
  $('#data-title').textContent=item.name;$('#data-preview-heading').textContent=item.name;
  $('#data-subtitle').textContent=taskKinds[item.kind].label+' · '+item.source;
  const spatial=isVectorData(item),tableOpen=spatial&&state.map.openTables.has(item.id);
  $('#data-preview-description').textContent=item.format+' · '+(item.records||'')+(tableOpen?' · 属性表':'');
  $('#data-table').hidden=spatial?!tableOpen:item.kind!=='attribute';
  $('#data-table-close').hidden=!tableOpen;
  updateAttributeDock(tableOpen);
  $('.map-workspace').hidden=!hasMapPreview(item);
  $('#map-layer-panel').hidden=!hasMapPreview(item);
  $$('.map-document-toolbar').forEach(toolbar=>toolbar.hidden=!hasMapPreview(item));
  $('.map-document-footer').hidden=!hasMapPreview(item);
  const readPage=!$('#data-table').hidden&&canPageAttributes(item)&&Boolean(window.chrome?.webview);
  renderDataPreviewRows(readPage?[]:item.fields,readPage?[]:item.preview);
  $('#data-pagination').hidden=true;
  const values=[['数据格式',item.format],['数据来源',item.source],['空间范围',item.extent||'—'],['记录 / 像元',item.records||'—'],['坐标系 / 单位',item.unit||'—'],['存储路径',item.path||'—']];
  const meta=$('#metadata-grid');meta.replaceChildren();
  for(const [name,value] of values){const cell=makeElement('div','','metadata-item');cell.append(makeElement('small',name),makeLiteral('strong',value));meta.append(cell);}
  if(readPage)loadDataPreviewPage(item,dataPreviewState.offset);
  if(hasMapPreview(item))renderMapWorkspace(item);
}
function renderMapWorkspace(activeItem){
  const sources=state.data.filter(hasMapPreview);
  const list=$('#map-layer-list'),scene=$('#map-data-layers');
  const selectedSources=sources.filter(source=>state.map.visibleIds.has(source.id));
  $('#map-layer-count').textContent='当前地图图层 · '+selectedSources.length;
  const styles=selectedSources.map(source=>state.map.styles.get(source.id)||null);
  const key=JSON.stringify([state.projectLocation,selectedSources.map(source=>[source.id,source.path]),styles]);
  const rows=document.createDocumentFragment();
  for(const source of sources){
    const selected=state.map.visibleIds.has(source.id);
    const entry=makeElement('div','','map-layer-entry');entry.dataset.layerId=source.id;
    const row=makeElement('div','','map-layer-row'+(source.id===activeItem.id?' selected':''));
    const label=makeElement('label','','map-layer-choice');
    const checkbox=document.createElement('input');checkbox.type='checkbox';checkbox.checked=selected;checkbox.dataset.mapLayer=source.id;
    const swatch=makeElement('span','',source.kind==='raster'?'map-layer-swatch raster':'map-layer-swatch vector');
    const name=makeLiteral('span',source.name,'map-layer-name');
    label.append(checkbox,swatch,name,makeElement('small',source.format));row.append(label);
    if(isVectorData(source)&&source.fields?.length){
      const style=makeElement('button','设色','map-tool map-style-button');
      style.type='button';style.dataset.layerStyle=source.id;style.title='分层设色';style.setAttribute('aria-label','分层设色');
      row.append(style);
    }
    entry.append(row);
    const layer=selected&&state.map.previewKey===key?state.map.preview?.layers[selectedSources.indexOf(source)]:null;
    if(layer?.legend||layer?.styleError)entry.append(renderMapLegend(layer));
    rows.append(entry);
  }
  list.replaceChildren(rows);
  renderMapTransform();
  if($('#page-data').hidden)return;
  if(state.map.previewKey!==key){
    state.map.previewKey=key;state.map.request++;state.map.preview=null;state.map.error='';scene.replaceChildren();
    if(selectedSources.length&&window.chrome?.webview)requestMapPreview(key,state.map.request,selectedSources,styles);
  }
  const preview=state.map.preview;
  $('#map-placeholder').hidden=Boolean(preview);
  if(preview){
    $('#map-attribution').textContent=preview.crs+' · '+preview.bounds.map(value=>Number(value).toFixed(4)).join(', ');
    $('#map-status').textContent=(state.language==='en'?preview.note_en:preview.note)||preview.note;
  }else{
    $('#map-placeholder strong').textContent=state.map.error?'空间图层加载失败':selectedSources.length?'正在按地理坐标生成图层预览':'未选择空间图层';
    $('#map-placeholder p').textContent=state.map.error?'请检查数据与坐标系，点击“刷新”重试。':selectedSources.length?'正在统一可见图层的坐标系和联合范围，请稍候。':'勾选左侧图层后，将按真实地理位置显示。';
    $('#map-status').textContent=state.map.error||(!window.chrome?.webview?'请在 SAME 桌面客户端中查看真实空间图层。':$('#map-placeholder p').textContent);
    $('#map-attribution').textContent='';
  }
}
function renderMapLegend(layer){
  const root=makeElement('div','','map-layer-legend');
  if(layer.styleError){root.append(makeLiteral('p',layer.styleError));return root;}
  const {field,classes,missingColor}=layer.legend;
  root.append(makeLiteral('strong',field));
  const format=value=>Number(value.toPrecision(8)).toLocaleString(undefined,{maximumSignificantDigits:8});
  function append(color,label){
    const row=makeElement('div','','map-legend-item'),swatch=makeElement('span','','map-layer-swatch');
    swatch.style.backgroundColor=color;row.append(swatch,makeLiteral('span',label));root.append(row);
  }
  classes.forEach(({color,min,max},index)=>{
    const range=min===max?format(min):`${format(min)} ≤ 值 ${index===classes.length-1?'≤':'<'} ${format(max)}`;
    append(color,range);
  });
  if(missingColor)append(missingColor,'无数值');
  return root;
}
function openLayerStyle(id){
  const item=getData(id);if(!isVectorData(item)||!item.fields?.length)return;
  const dialog=$('#layer-style-dialog'),field=$('#layer-style-field'),saved=state.map.styles.get(id);
  dialog.dataset.layerId=id;$('#layer-style-name').textContent=item.name;
  field.replaceChildren(new Option('请选择字段',''),...item.fields.map(name=>new Option(name,name)));
  for(const option of field.options)if(option.value)option.setAttribute('translate','no');
  field.value=saved?.field||'';$('#layer-style-method').value=saved?.method||'分位数';
  $('#layer-style-classes').value=saved?.classes||5;
  $('#layer-style-reset').disabled=!saved;
  dialog.showModal();
}
function applyLayerStyle(reset=false){
  const dialog=$('#layer-style-dialog'),id=dialog.dataset.layerId;
  if(reset)state.map.styles.delete(id);
  else{
    const field=$('#layer-style-field').value,method=$('#layer-style-method').value,classes=Number($('#layer-style-classes').value);
    state.map.styles.set(id,{field,method,classes});state.map.visibleIds.add(id);
  }
  dialog.close();
  const active=getData(state.currentDataId);if(active)renderMapWorkspace(active);
}
async function requestMapPreview(key,request,sources,styles){
  try{
    const preview=await desktopRequest('mapPreview',{dataIds:sources.map(source=>source.id),styles},180000);
    if(state.map.previewKey!==key||state.map.request!==request)return;
    if(preview?.layers?.length!==sources.length)throw new Error('空间图层预览响应不完整 / Incomplete spatial layer preview response');
    const images=await Promise.all(preview.layers.map((layer,index)=>new Promise((resolve,reject)=>{
      const image=new Image();image.className=isVectorData(sources[index])?'map-vector-layer':'map-raster-layer';image.alt=sources[index].name;image.dataset.mapLayer=sources[index].id;
      image.onload=()=>resolve(image);image.onerror=()=>reject(new Error('图层预览图像无法读取 / Unable to load layer preview image'));image.src=layer.url;
    })));
    if(state.map.previewKey!==key||state.map.request!==request)return;
    state.map.preview=preview;$('#map-data-layers').replaceChildren(...images);
  }catch(error){
    if(state.map.previewKey!==key||state.map.request!==request)return;
    state.map.error=error.message;$('#map-data-layers').replaceChildren();
  }
  const active=getData(state.currentDataId);if(active&&state.map.previewKey===key&&state.map.request===request)renderMapWorkspace(active);
}
function renderMapTransform(){
  $('#map-scene').style.transform=`translate(calc(-50% + ${state.map.offsetX}px), calc(-50% + ${state.map.offsetY}px)) scale(${state.map.scale})`;
  const percent=Math.round(state.map.scale*100);$('#map-zoom-indicator').textContent=percent+'%';
  $('#map-scale-indicator').textContent=translateValue('预览缩放')+' '+percent+'%';
}
function zoomMap(factor){state.map.scale=Math.max(.25,Math.min(8,state.map.scale*factor));renderMapTransform();}
function fitMap(){state.map.scale=1;state.map.offsetX=0;state.map.offsetY=0;renderMapTransform();}
function openData(id){
  const item=getData(id);if(!item)return;
  state.currentDataId=id;
  if(hasMapPreview(item))state.map.visibleIds.add(id);
  openDocument('data',item.name,{dataId:id});
}
function openAttributeTable(id){
  const item=getData(id);if(!canPageAttributes(item))return;
  if(isVectorData(item))state.map.openTables.add(id);
  openData(id);
  if(isVectorData(item))$('#data-table-close').focus({preventScroll:true});
  else $('#data-table').scrollIntoView({block:'nearest'});
}
function openAgentLayer(id,otherIds){
  for(const other of otherIds)state.map.visibleIds.delete(other);
  openData(id);
}
function showProjectInfo(){activateSection('project',true);openDocument('overview','项目概览');}
function hideDataContextMenu(){const menu=$('#data-context-menu');menu.hidden=true;delete menu.dataset.dataId;}
function showDataContextMenu(event,id){
  event.preventDefault();
  const menu=$('#data-context-menu');menu.dataset.dataId=id;
  menu.querySelector('[data-data-action="table"]').hidden=!canPageAttributes(getData(id));
  menu.hidden=false;
  const bounds=menu.getBoundingClientRect();menu.style.left=Math.max(6,Math.min(event.clientX,window.innerWidth-bounds.width-6))+'px';
  menu.style.top=Math.max(6,Math.min(event.clientY,window.innerHeight-bounds.height-6))+'px';
}
async function deleteProjectData(id){
  const item=getData(id);if(!item)return;
  if(!window.confirm('删除“'+item.name+'”？该文件将从当前项目中移除。'))return;
  try{
    await desktopRequest('removeData',{id});state.data.splice(state.data.findIndex(source=>source.id===id),1);
    for(const task of state.tasks)task.dataIds=task.dataIds.map(sourceId=>sourceId===id?'':sourceId);
    state.map.visibleIds.delete(id);state.map.openTables.delete(id);state.map.styles.delete(id);
    if(state.currentDataId===id)state.currentDataId='';
    hideDataContextMenu();renderAll();await saveProjectState();
    if(!state.currentDataId)openDocument('overview','项目概览');
    setStatus('项目数据已删除');
  }catch(error){setStatus(error.message);}
}
function preprocessProjectData(id){
  const item=getData(id);if(!item)return;
  selectProcessTool(item.kind==='raster'?'栅格对齐':item.kind==='geometry'?'坐标系转换':'缺失值筛选',item.kind);
  state.processDataIds=[id];activateSection('process',true);renderProcess();hideDataContextMenu();
}
function taskDataSources(kind){return state.data.filter(item=>kind==='attribute'?item.kind==='attribute'||item.kind==='geometry':item.kind===kind&&(kind!=='geometry'||String(item.format).toUpperCase()==='SHP'));}
function defaultData(kind,index){return taskDataSources(kind)[index]?.id||'';}
function renderTask(){
  const item=activeTask();if(!item)return;
  item.outputs??=new Set();item.joinKeys??=['',''];item.coordinates??={x:'',y:'',crs:'EPSG:4326'};item.geometry??={minimumArea:'0',thresholds:'0.1,0.3,0.5,0.7,0.9',mappings:'[]',bandwidth:'5000',radius:'3',crs:'EPSG:32650'};
  $('#task-title').setAttribute('translate','no');$('#task-title').textContent=item.name;
  $('#task-status').textContent=item.lastRun?'已有运行记录':'任务草稿';$('#task-branch').textContent=taskKinds[item.kind].short;
  const inputs=$('#task-inputs');inputs.replaceChildren();const sources=taskDataSources(item.kind);
  ['参考数据','比较数据'].forEach((title,index)=>{
    const field=makeElement('label',title,'field-label'),select=document.createElement('select');select.dataset.source=String(index);select.add(new Option('请选择数据',''));
    for(const source of sources){const option=new Option(source.name,source.id);option.setAttribute('translate','no');select.add(option);}select.value=item.dataIds[index]||'';
    select.addEventListener('change',()=>{item.dataIds[index]=select.value;item.fields[index]='';renderTask();scheduleSave();});field.append(select);inputs.append(field);
  });
  ['比较字段 A','比较字段 B'].forEach((title,index)=>{
    const field=makeElement('label',item.kind==='raster'?'比较波段 '+String.fromCharCode(65+index):item.kind==='geometry'?'类别字段 '+String.fromCharCode(65+index):title,'field-label');
    const fields=getData(item.dataIds[index])?.fields||[];
    if(!fields.includes(item.fields[index]))item.fields[index]=fields[0]||'';
    const select=document.createElement('select');select.dataset.field=String(index);select.add(new Option('请选择字段',''));for(const option of fields){const fieldOption=new Option(option,option);fieldOption.setAttribute('translate','no');select.add(fieldOption);}
    select.value=item.fields[index]||'';select.addEventListener('change',()=>{item.fields[index]=select.value;updateTaskValidation();scheduleSave();});field.append(select);inputs.append(field);
  });
  if(item.kind==='attribute'){
    for(let index=0;index<2;index++){
      const field=makeElement('label',index===0?'参考表连接键':'比较表连接键','field-label'),select=document.createElement('select');select.add(new Option('请选择唯一连接键',''));
      for(const option of getData(item.dataIds[index])?.fields||[]){const fieldOption=new Option(option,option);fieldOption.setAttribute('translate','no');select.add(fieldOption);}select.value=item.joinKeys[index]||'';
      select.addEventListener('change',()=>{item.joinKeys[index]=select.value;updateTaskValidation();scheduleSave();});field.append(select);inputs.append(field);
    }
    if(gwrIsSelected(item)){
      for(const [title,key] of [['X 坐标字段','x'],['Y 坐标字段','y']]){
        const field=makeElement('label',title,'field-label'),select=document.createElement('select');select.add(new Option('请选择坐标字段',''));
        for(const option of getData(item.dataIds[0])?.fields||[]){const fieldOption=new Option(option,option);fieldOption.setAttribute('translate','no');select.add(fieldOption);}select.value=item.coordinates[key]||'';
        select.addEventListener('change',()=>{item.coordinates[key]=select.value;updateTaskValidation();scheduleSave();});field.append(select);inputs.append(field);
      }
      inputs.append(makeTextField('坐标字段 CRS',item.coordinates,'crs'));
    }
  }
  renderMetrics();renderBandwidth();updateTaskValidation();renderManual();
}
function renderMetrics(){
  const item=activeTask();if(!item)return;const root=$('#task-metrics');root.replaceChildren();
  for(const group of metricDefinitions[item.kind]){
    const section=makeElement('div','','metric-group'),heading=makeElement(group.group?'label':'div','','metric-group-heading');
    if(group.group){
      const toggle=document.createElement('input');toggle.type='checkbox';
      const count=group.items.filter(([key])=>(group.output?item.outputs:item.selected).has(key)).length;toggle.checked=count===group.items.length;toggle.indeterminate=count>0&&!toggle.checked;
      toggle.addEventListener('change',()=>{const target=group.output?item.outputs:item.selected;for(const [key] of group.items){if(toggle.checked)target.add(key);else target.delete(key);}if(group.group==='gwr'&&toggle.checked)for(const key of ['r2','slope','intercept'])item.selected.add(key);if(group.group==='correlation'&&toggle.checked)for(const [key] of group.items)item.selected.add(key);renderMetrics();renderBandwidth();renderManual();updateTaskValidation();scheduleSave();});
      heading.append(toggle);
    }
    heading.append(makeElement('span',group.title));section.append(heading);
    const options=makeElement('div','','metric-options');
    for(const [key,name] of group.items){
      const label=makeElement('label','','metric-choice'),input=document.createElement('input');input.type='checkbox';input.checked=(group.output?item.outputs:item.selected).has(key);
      input.addEventListener('change',()=>{const target=group.output?item.outputs:item.selected;if(input.checked)target.add(key);else target.delete(key);if(group.group==='gwr'&&input.checked)for(const regressionKey of ['r2','slope','intercept'])item.selected.add(regressionKey);renderMetrics();renderBandwidth();renderManual();updateTaskValidation();scheduleSave();});
      label.append(input,makeElement('span',name));options.append(label);
    }
    section.append(options);root.append(section);
  }
}
function gwrIsSelected(item=activeTask()){
  return Boolean(item&&((item.kind==='attribute'&&metricDefinitions.attribute.find(group=>group.group==='gwr').items.some(([key])=>item.selected.has(key)))||(item.kind==='geometry'&&metricDefinitions.geometry.find(group=>group.group==='geometry-gwr').items.some(([key])=>item.selected.has(key)))));
}
const bandwidthMetricKeys={attribute:['local_r2','coefficient','local_corr','lme','lmae','lmre','lrmse'],raster:['lme','lmae','lmse','lrmse','lmre','local_corr','coefficient_origin','local_r2_origin']};
function bandwidthExploreEnabled(item=activeTask()){return Boolean(item&&bandwidthMetricKeys[item.kind]?.some(key=>item.selected.has(key)));}
function bandwidthMetricLabel(item,key){for(const group of metricDefinitions[item.kind]||[])for(const [metric,label] of group.items)if(metric===key)return label;return key;}
function renderBandwidth(){
  const item=activeTask();const card=$('#bandwidth-card'),root=$('#bandwidth-fields');root.replaceChildren();card.hidden=!(gwrIsSelected(item)||bandwidthExploreEnabled(item));
  const button=$('#generate-bandwidth-gif');if(button)button.remove();
  if(card.hidden)return;
  if(item.kind==='geometry')appendGeometryBandwidthFields(root,item);
  else if(item.kind==='attribute'){
    appendBandwidthFields(root,item);
  }
  if(item.kind!=='geometry'){
    const choices=bandwidthMetricKeys[item.kind].filter(key=>item.selected.has(key));
    if(!choices.length)return;
    if(!choices.includes(item.bandwidth.metric))item.bandwidth.metric=choices[0];
    const section=makeElement('section','','bandwidth-gif-config');
    const heading=makeElement('div','','bandwidth-gif-heading');
    heading.append(makeElement('h3',item.kind==='attribute'?'GIF 带宽区间（米）':'GIF 带宽区间（像元窗口）'));
    const actionButton=makeElement('button','生成带宽变化 GIF','secondary-button');actionButton.type='button';actionButton.id='generate-bandwidth-gif';actionButton.addEventListener('click',generateBandwidthGif);heading.append(actionButton);
    const fields=makeElement('div','','bandwidth-gif-fields');
    if(item.kind==='attribute'){
      if(item.bandwidth.strategy!=='搜索区间')fields.append(makeNumberField('起始带宽（米）',item.bandwidth,'min'),makeNumberField('结束带宽（米）',item.bandwidth,'max'),makeNumberField('步长（米）',item.bandwidth,'step'));
    }else{
      appendSelectField(fields,'栅格计算后端','backend',['Python / NumPy','R / terra'],item.bandwidth);
      fields.append(makeNumberField('窗口起始值（奇数像元）',item.bandwidth,'min'),makeNumberField('窗口结束值（奇数像元）',item.bandwidth,'max'),makeNumberField('窗口步长（正偶数）',item.bandwidth,'step'));
      appendSelectField(fields,'栅格重采样方法','resampling',['bilinear','near','cubic','average'],item.bandwidth);
      fields.append(makeNumberField('相对误差零值阈值',item.bandwidth,'epsilon'));
    }
    appendSelectField(fields,'GIF 指标','metric',choices.map(key=>bandwidthMetricLabel(item,key)),item.bandwidth);
    const metricField=fields.lastElementChild;metricField.querySelector('select').replaceChildren(...choices.map(key=>new Option(bandwidthMetricLabel(item,key),key)));metricField.querySelector('select').value=item.bandwidth.metric;
    section.append(heading,fields);root.append(section);
  }
}
function appendBandwidthFields(root,item){
  item.bandwidth??={kernel:'双平方核',neighborhood:'自适应邻居数',strategy:'自动选择',approach:'AICc（修正 AIC）',single:'35',min:'20',max:'60',step:'5',p:'2',theta:'0',crs:''};
  appendSelectField(root,'核函数','kernel',['双平方核','高斯核','指数核','三次核','盒状核'],item.bandwidth);
  appendSelectField(root,'邻域类型','neighborhood',['自适应邻居数','固定距离'],item.bandwidth);
  appendSelectField(root,'带宽策略','strategy',['自动选择','指定单值','搜索区间'],item.bandwidth);
  if(item.bandwidth.strategy==='自动选择')appendSelectField(root,'自动选择准则','approach',['AIC（赤池信息量准则）','AICc（修正 AIC）','CV（交叉验证）'],item.bandwidth);
  const unit=item.bandwidth.neighborhood==='自适应邻居数'?'个邻居':'米';
  if(item.bandwidth.strategy==='指定单值')root.append(makeNumberField('指定带宽（'+unit+'）',item.bandwidth,'single'));
  if(item.bandwidth.strategy==='搜索区间')root.append(makeNumberField('带宽下限（'+unit+'）',item.bandwidth,'min'),makeNumberField('带宽上限（'+unit+'）',item.bandwidth,'max'),makeNumberField('搜索步长',item.bandwidth,'step'));
  root.append(makeNumberField('Minkowski 距离阶数 p',item.bandwidth,'p'),makeNumberField('距离旋转角 θ（度）',item.bandwidth,'theta'));
  root.append(makeTextField('投影坐标系 CRS（留空按范围自动选择）',item.bandwidth,'crs'));
}
function appendGeometryBandwidthFields(root,item){
  item.geometry??={minimumArea:'0',thresholds:'0.1,0.2,0.3,0.4,0.5,0.6,0.7,0.8,0.9',mappings:'[]',bandwidth:'5000',radius:'3',crs:'EPSG:32650'};
  root.append(makeNumberField('地理加权带宽（米）',item.geometry,'bandwidth'),makeNumberField('搜索半径倍数',item.geometry,'radius'));
  root.append(makeTextField('投影坐标系 CRS',item.geometry,'crs'));
}
function appendSelectField(root,title,key,options,object){
  const field=makeElement('label',title,'field-label'),select=document.createElement('select');
  for(const option of options)select.add(new Option(option,option));select.value=object[key]||options[0];
  select.addEventListener('change',()=>{object[key]=select.value;renderBandwidth();renderManual();updateTaskValidation();});field.append(select);root.append(field);
}
function makeTextField(title,object,key){
  const field=makeElement('label',title,'field-label'),input=document.createElement('input');input.type='text';input.value=object[key]||'';
  input.addEventListener('input',()=>{object[key]=input.value;updateTaskValidation();});field.append(input);return field;
}
function makeNumberField(title,object,key){
  const field=makeElement('label',title,'field-label'),input=document.createElement('input');input.type='number';input.min=object.neighborhood==='自适应邻居数'?'1':'0.001';input.step=object.neighborhood==='自适应邻居数'?'1':'any';input.value=object[key];
  input.dataset.parameterKey=key;
  input.addEventListener('input',()=>{object[key]=input.value;for(const other of $$('[data-parameter-key]'))if(other!==input&&other.dataset.parameterKey===key)other.value=input.value;updateTaskValidation();});field.append(input);return field;
}
function issueForTask(item){
  if(!item.dataIds.every(Boolean))return '请选择参考数据和比较数据';
  if(item.dataIds.some(id=>!getData(id)))return '任务引用的数据已不存在，请重新选择数据';
  if(item.kind==='geometry'&&item.dataIds.some(id=>String(getData(id)?.format).toUpperCase()!=='SHP'))return '几何数据任务仅支持 .shp；其他矢量格式请新建属性数据任务并选择数值字段。历史结果不变。';
  if(item.dataIds[0]===item.dataIds[1]&&(item.kind!=='attribute'||item.fields[0]===item.fields[1]))return '请选择不同数据，或同一表中的不同字段';
  if(!item.selected.size&&!item.outputs.size)return '请至少勾选一项指标或图件';
  if(item.kind==='attribute'&&gwrIsSelected(item)&&item.bandwidth.strategy==='指定单值'&&!(Number(item.bandwidth.single)>0))return '请输入有效的带宽值';
  if(item.kind==='attribute'&&gwrIsSelected(item)&&item.bandwidth.strategy==='搜索区间'){
    if(!(Number(item.bandwidth.min)>0&&Number(item.bandwidth.max)>0&&Number(item.bandwidth.step)>0))return '请输入有效的带宽区间和搜索步长';
    if(Number(item.bandwidth.min)>Number(item.bandwidth.max))return '带宽下限需小于或等于上限';
  }
  if(item.kind==='attribute'&&bandwidthExploreEnabled(item)){
    if(!(Number.isInteger(Number(item.bandwidth.min))&&Number.isInteger(Number(item.bandwidth.max))&&Number.isInteger(Number(item.bandwidth.step))&&Number(item.bandwidth.min)>0&&Number(item.bandwidth.max)>=Number(item.bandwidth.min)&&Number(item.bandwidth.step)>0))return '属性 GIF 带宽区间需使用正整数米数';
  }
  if(item.kind==='attribute'&&bandwidthExploreEnabled(item)&&item.bandwidth.metric&&!bandwidthMetricKeys.attribute.includes(item.bandwidth.metric))return '请选择有效的属性局部指标';
  if(item.kind==='raster'&&bandwidthExploreEnabled(item)){
    const start=Number(item.bandwidth.min),end=Number(item.bandwidth.max),step=Number(item.bandwidth.step);
    if(!(Number.isInteger(start)&&Number.isInteger(end)&&Number.isInteger(step)&&start>=3&&end>=start&&start%2===1&&end%2===1&&step>0&&step%2===0))return '栅格带宽区间需使用不小于 3 的奇数起止值和正偶数步长';
  }
  if(item.kind==='raster'&&Number(item.bandwidth.window)<3)return '局部窗口至少为 3 个像元';
  if(item.kind==='geometry'&&gwrIsSelected(item)&&!(Number(item.geometry.bandwidth)>0&&Number(item.geometry.radius)>0))return '地理加权带宽和搜索半径倍数必须大于 0';
  return '';
}
function updateTaskValidation(){
  const item=activeTask();if(!item)return;const issue=issueForTask(item);
  $('#task-validation').textContent=issue||'请核对空间单元、时间范围、单位与字段口径。';
  $('#task-validation').classList.toggle('validation-error',Boolean(issue));
  $('#task-selection-note').textContent=issue||'已选择 '+(item.selected.size+item.outputs.size)+' 项';
  $('#run-task').disabled=$('#manual-run').disabled=Boolean(issue)||taskRunning;
}
function renderManual(){
  const root=$('#manual-parameters');root.replaceChildren();const item=activeTask();
  if(!item){$('#manual-run').disabled=true;root.append(makeElement('div','选择或创建项目任务后，参数会显示在这里。','manual-blank'));return;}
  root.append(makeElement('h2',item.name),makeElement('p',taskKinds[item.kind].label));
  if(item.kind==='attribute'){
    if(gwrIsSelected(item)){root.append(makeElement('div','已启用地理加权回归；带宽参数只在此分支生效。','parameter-tip'));appendBandwidthFields(root,item);}
    else root.append(makeElement('div','未选择局部回归指标，无需设置带宽。','parameter-tip'));
    appendOutputOptions(root,item,['scatter','error_hist','local_r2_hist','coefficient_hist','local_maps']);
  }else if(item.kind==='raster'){
    appendSelectField(root,'栅格计算后端','backend',['Python / NumPy','R / terra'],item.bandwidth);
    root.append(makeNumberField('局部窗口大小（奇数像元）',item.bandwidth,'window'));
    appendSelectField(root,'栅格重采样方法','resampling',['bilinear','near','cubic','average'],item.bandwidth);
    root.append(makeNumberField('相对误差零值阈值',item.bandwidth,'epsilon'));
    root.append(makeBooleanField('自动对齐到参考网格',item.bandwidth,'align'));
    root.append(makeBooleanField('输出局部 GeoTIFF',item.bandwidth,'localRasters'));
    appendOutputOptions(root,item,['scatter','difference']);
  }else{
    root.append(makeTextField('投影坐标系 CRS',item.geometry,'crs'),makeNumberField('最小面面积（平方米）',item.geometry,'minimumArea'),makeTextField('候选匹配 IoU 阈值（逗号分隔）',item.geometry,'thresholds'));
    const mappingSection=makeElement('div','','geometry-mapping-editor');mappingSection.append(makeElement('h3','类别映射'));
    const values=makeElement('div','','mapping-values');mappingSection.append(values);
    const add=makeElement('button','添加类别映射','secondary-button');add.type='button';add.addEventListener('click',()=>{item.geometry.mappings.push({enabled:true,a_value:'',b_value:'',label:''});renderCategoryMappings(item,values);scheduleSave();});
    mappingSection.append(add);root.append(mappingSection);renderCategoryMappings(item,values);
    const fetch=makeElement('button','从数据值生成映射','secondary-button');fetch.type='button';fetch.addEventListener('click',()=>loadCategoryMappings(item));root.append(fetch);
    if(gwrIsSelected(item)){root.append(makeElement('div','已启用几何地理加权指标；带宽和搜索半径仅用于该分支。','parameter-tip'));appendGeometryBandwidthFields(root,item);}
    appendOutputOptions(root,item,['report','figures']);
  }
  const applyFutureLabel=makeElement('label','','metric-choice'),applyFutureInput=document.createElement('input');applyFutureInput.type='checkbox';applyFutureInput.checked=Boolean(item.applyParametersToFuture);
  applyFutureInput.addEventListener('change',()=>{item.applyParametersToFuture=applyFutureInput.checked;scheduleSave();});
  applyFutureLabel.append(applyFutureInput,makeElement('span','是否将参数设置应用到后续所有任务'));
  root.append(applyFutureLabel,makeElement('p','新建任务会继承可适用的指标、图件及算法参数；数据、字段、连接键和类别映射仍需单独设置。','parameter-tip'));
}
function renderCategoryMappings(item,root){
  root.replaceChildren();item.geometry.mappings??=[];const table=makeElement('table','','mapping-table');
  const headings=document.createElement('tr');for(const label of ['使用','A 值','B 值','显示名称','操作'])headings.append(makeElement('th',label));table.append(headings);
  item.geometry.mappings.forEach((mapping,index)=>{
    const row=document.createElement('tr'),enabled=document.createElement('input');enabled.type='checkbox';enabled.checked=mapping.enabled!==false;
    enabled.addEventListener('change',()=>{mapping.enabled=enabled.checked;scheduleSave();});row.append(makeCell(enabled));
    for(const key of ['a_value','b_value','label']){const input=document.createElement('input');input.type='text';input.value=mapping[key]||'';input.addEventListener('input',()=>{mapping[key]=input.value;scheduleSave();});row.append(makeCell(input));}
    const remove=makeElement('button','×','icon-button');remove.type='button';remove.title='删除映射';remove.addEventListener('click',()=>{item.geometry.mappings.splice(index,1);renderCategoryMappings(item,root);scheduleSave();});row.append(makeCell(remove));table.append(row);
  });
  root.append(table);
}
function makeCell(content){const cell=document.createElement('td');if(content instanceof Node)cell.append(content);else cell.textContent=String(content);return cell;}
async function loadCategoryMappings(item){
  if(!item.dataIds.every(Boolean)){setStatus('请先选择两份几何数据');return;}
  try{
    item.fields=[item.geometry.categoryField0||item.fields[0],item.geometry.categoryField1||item.fields[1]];
    const task={...serializeTask(item),fields:item.fields};const result=await desktopRequest('categories',{task});
    const left=result.values[0]||[],right=new Set(result.values[1]||[]);
    item.geometry.mappings=left.filter(value=>right.has(value)).map(value=>({enabled:true,a_value:value,b_value:value,label:value}));
    renderManual();scheduleSave();setStatus('已按相同类别值生成映射，请核对后确认');
  }catch(error){setStatus(error.message);}
}
function makeBooleanField(title,object,key){
  const field=makeElement('label','','metric-choice'),input=document.createElement('input');input.type='checkbox';input.checked=Boolean(object[key]);
  input.addEventListener('change',()=>{object[key]=input.checked;});field.append(input,makeElement('span',title));return field;
}
function appendOutputOptions(root,item,keys){
  const group=metricDefinitions[item.kind].find(section=>section.output);if(!group)return;
  root.append(makeElement('h3','输出选项'));
  for(const [key,label] of group.items){if(keys.includes(key))root.append(makeBooleanField(label,{get selected(){return item.outputs.has(key);},set selected(enabled){if(enabled)item.outputs.add(key);else item.outputs.delete(key);}},'selected'));}
}
function selectTaskContext(item){
  const previous=activeTask();if(previous)previous.agentDiscovery=state.agentDiscovery;
  state.activeTaskId=item.id;state.agentDiscovery=item.agentDiscovery||emptyAgentDiscovery();
  state.agentDiscovery.chat=item.chat;
  scheduleSave();
}
function openTask(id){
  if((agentBusy||taskRunning)&&id!==state.activeTaskId){setStatus('当前任务仍在运行，请先取消或等待任务结束。');return;}
  const item=state.tasks.find(value=>value.id===id);if(!item)return;
  if(item.id!==state.activeTaskId)selectTaskContext(item);
  renderTask();renderExplorer();openDocument('task',item.name,{taskId:id});updateAgent();scheduleSave();
}
function copyTaskParameters(source,target){
  const groups=metricDefinitions[target.kind]||[];
  const selectedKeys=new Set(groups.filter(group=>!group.output).flatMap(group=>group.items.map(([key])=>key)));
  const outputKeys=new Set(groups.filter(group=>group.output).flatMap(group=>group.items.map(([key])=>key)));
  target.selected=new Set([...source.selected].filter(key=>selectedKeys.has(key)));
  const outputs=[...source.outputs].filter(key=>outputKeys.has(key));
  if(outputs.length)target.outputs=new Set(outputs);
  if(source.kind===target.kind){
    target.bandwidth={...target.bandwidth,...source.bandwidth};
    const {categoryField0,categoryField1,...geometryParameters}=source.geometry;
    target.geometry={...target.geometry,...geometryParameters,mappings:[]};
  }
}
async function createTask(kind,name){
  if(agentBusy||taskRunning){setStatus('请先取消或等待当前操作结束，再新建任务。');return false;}
  const id='task-'+Date.now()+'-'+Math.random().toString(16).slice(2,7);
  const dataIds=[defaultData(kind,0),defaultData(kind,1)];
  const item=makeTask(id,name,kind,dataIds,[],0,[]);
  const template=[...state.tasks].reverse().find(task=>task.applyParametersToFuture);
  if(template)copyTaskParameters(template,item);
  try{
    const created=await desktopRequest('createTaskFolder',{id,name,kind});
    item.folder=created.folder;
  }catch(error){setStatus('无法创建项目任务文件夹：'+error.message);return false;}
  const previous=activeTask();if(previous)previous.agentDiscovery=state.agentDiscovery;
  item.agentDiscovery=emptyAgentDiscovery();
  state.tasks.push(item);state.activeTaskId=id;
  state.agentDiscovery=item.agentDiscovery;
  state.agentDiscovery.chat=item.chat;
  renderTask();renderExplorer();openDocument('task',name,{taskId:id});activateSection('project',true);if(window.innerWidth<=820)showExplorer(false);updateAgent();scheduleSave();setStatus('已创建项目任务，工作流已重置');return true;
}
function renderVisualSources(){
  const vector=$('#visual-kind').value==='vector';
  const options=state.data.filter(item=>vector?isVectorData(item):item.kind==='raster');
  for(const key of ['a','b']){
    const select=$('#visual-'+key),previous=state.visual[key];
     select.replaceChildren(new Option('请选择数据',''));for(const option of options){const dataOption=new Option(option.name,option.id);dataOption.setAttribute('translate','no');select.add(dataOption);}
    select.value=options.some(option=>option.id===previous)?previous:(key==='a'?options[0]?.id:options.find(item=>item.id!==state.visual.a)?.id)||'';
    state.visual[key]=select.value;select.onchange=()=>{state.visual[key]=select.value;drawSwipe();};
  }
  $('.vector-style').hidden=$('#visual-kind').value!=='vector';drawSwipe();
}
function setVisualTab(tab){
  state.visual.tab=tab==='bandwidth'?'bandwidth':'swipe';
  $$('[data-visual-tab]').forEach(button=>button.classList.toggle('active',button.dataset.visualTab===state.visual.tab));
  $('#visual-swipe-panel').hidden=state.visual.tab!=='swipe';$('#visual-bandwidth-panel').hidden=state.visual.tab!=='bandwidth';
  if(state.visual.tab==='bandwidth')renderBandwidthGifs();
}
function renderBandwidthGifs(){
  const select=$('#bandwidth-gif-select'),image=$('#bandwidth-gif-image'),status=$('#bandwidth-gif-status');if(!select||!image||!status)return;
  select.replaceChildren();
  const records=state.bandwidthGifs.filter(record=>record?.url||record?.path);
  if(!records.length){select.append(new Option('暂无带宽 GIF',''));image.hidden=true;image.removeAttribute('src');status.hidden=false;status.textContent='请先在具体任务中设置区间并生成 GIF。';return;}
  for(const record of records){const unit=record.mode==='raster'?'像元':'米';const label=`${record.taskName||'任务'} · ${record.metric||'局部指标'} · ${record.bandwidths?.[0]??''}–${record.bandwidths?.at(-1)??''} ${unit}`;select.add(new Option(label,record.id));}
  if(!records.some(record=>record.id===state.visual.bandwidthId))state.visual.bandwidthId=records[0].id;
  select.value=state.visual.bandwidthId;const record=records.find(value=>value.id===state.visual.bandwidthId)||records[0];
  image.onload=()=>{image.hidden=false;status.hidden=true;};
  image.onerror=()=>{image.hidden=true;status.hidden=false;status.textContent='GIF 文件已生成，但客户端无法加载。请检查项目结果目录或重新生成。';};
  image.hidden=true;status.hidden=false;status.textContent='正在加载带宽变化 GIF…';
  const imageUrl=new URL(record.url||'',window.location.href);imageUrl.searchParams.set('v',record.id||String(Date.now()));
  image.alt=record.taskName||'带宽变化 GIF';image.src=imageUrl.href;
  select.onchange=()=>{state.visual.bandwidthId=select.value;renderBandwidthGifs();};
}
function drawSwipe(){
  const a=getData(state.visual.a),b=getData(state.visual.b),ready=Boolean(a&&b&&a.id!==b.id);
  if(ready)$('#swipe-caption').setAttribute('translate','no');else $('#swipe-caption').removeAttribute('translate');
  $('#swipe-caption').textContent=ready?a.name+'  ↔  '+b.name:'请选择数据 A 和数据 B';
  for(const [selector,value] of [['#source-label-a',ready?'A · '+a.name:'A'],['#source-label-b',ready?'B · '+b.name:'B']]){const label=$(selector);if(ready)label.setAttribute('translate','no');else label.removeAttribute('translate');label.textContent=value;}
  $('#swipe-layer-a').style.clipPath='inset(0 '+(100-state.visual.position)+'% 0 0)';
  $('#swipe-layer-b').style.clipPath='inset(0 0 0 '+state.visual.position+'%)';
  $('#swipe-line').style.left=state.visual.position+'%';
  $('#swipe-position').value=state.visual.position;
  $('#swipe-position').disabled=!state.visual.ready;
  $('#swipe-line').hidden=!state.visual.ready;
  if($('#page-visual').hidden)return;
  const key=JSON.stringify([state.projectLocation,a?.id,b?.id]);
  if(state.visual.previewKey===key)return;
  state.visual.previewKey=key;state.visual.request=(state.visual.request||0)+1;
  state.visual.ready=false;
  $('#swipe-position').disabled=true;$('#swipe-line').hidden=true;
  for(const side of ['a','b']){$('#swipe-image-'+side).hidden=true;$('#swipe-image-'+side).removeAttribute('src');}
  $('#swipe-map').removeAttribute('data-preview-key');
  $('#swipe-note').textContent='拉帘只帮助观察图层差异，不替代交叉验证指标。';
  if(!ready){showSwipeStatus(a&&b?'请选择两份不同的空间数据。':'请先导入两份空间数据，并选择数据 A 和数据 B。');return;}
  if(!window.chrome?.webview){showSwipeStatus('请在 SAME 桌面客户端中导入真实数据后进行拉帘对比。');return;}
  showSwipeStatus('正在统一坐标系与范围并生成真实图层预览…');
  loadSwipePreview(key,state.visual.request,[a.id,b.id]);
}
function showSwipeStatus(message){$('#swipe-status').hidden=false;$('#swipe-status').textContent=message;}
async function loadSwipePreview(key,request,dataIds){
  try{
    const preview=await desktopRequest('swipePreview',{dataIds},180000);
    if(state.visual.previewKey!==key||state.visual.request!==request)return;
    if(!preview?.layers||preview.layers.length!==2)throw new Error('真实图层预览响应不完整');
    await Promise.all(preview.layers.map(layer=>new Promise((resolve,reject)=>{const image=new Image();image.onload=resolve;image.onerror=()=>reject(new Error('图层预览图像无法读取：'+layer.name));image.src=layer.url;})));
    if(state.visual.previewKey!==key||state.visual.request!==request)return;
    for(const [index,side] of ['a','b'].entries()){const image=$('#swipe-image-'+side);image.src=preview.layers[index].url;image.alt=preview.layers[index].name;image.hidden=false;}
    $('#swipe-status').hidden=true;$('#swipe-map').dataset.previewKey=preview.key;
    $('#swipe-note').textContent=preview.note+' 共同坐标系：'+preview.crs+'；联合范围：'+preview.bounds.map(value=>Number(value).toFixed(4)).join(', ')+(preview.overlap?'':'；注意：两份数据的外包范围不重叠。');
    state.visual.ready=true;drawSwipe();
  }catch(error){
    if(state.visual.previewKey!==key||state.visual.request!==request)return;
    showSwipeStatus('真实图层加载失败：'+error.message+'。请检查数据与坐标系后点击“重新加载”。');
    setStatus('拉帘预览失败：'+error.message);
  }
}
async function importSwipeData(){
  const response=await handleImport();
  const spatial=response?.data?.find(hasMapPreview);
  if(spatial){$('#visual-kind').value=spatial.kind==='raster'?'raster':'vector';state.visual.a=spatial.id;state.visual.b='';}
  activateSection('visual',true);
  if(response?.data?.length&&!spatial)setStatus('文件已导入；拉帘仅支持栅格或带几何信息的矢量数据，不能直接显示普通 CSV/Excel。');
}
const processToolDefinitions=[
  {category:'raster',name:'栅格对齐',description:'统一栅格坐标系、分辨率与研究范围。',accepts:['raster'],multiple:true},
  {category:'attribute',name:'表格结构整理',description:'从 Excel 指定工作表、表头和行列范围提取属性表；公式使用已缓存值。',accepts:['attribute'],formats:['XLSX','XLS','XLSM']},
  {category:'attribute',name:'缺失值筛选',description:'按选定字段移除含空值记录。',accepts:['attribute']},
  {category:'attribute',name:'字段与空间单元匹配',description:'按唯一连接键合并属性表或矢量数据，仅保留匹配记录。',accepts:['attribute','geometry']},
  {category:'attribute',name:'连接属性表与边界',description:'将 CSV 连接到项目边界，或按行政区划代码从 DataV 获取边界，生成地图图层。',accepts:['attribute'],formats:['CSV']},
  {category:'attribute',name:'坐标系转换',description:'对带几何信息的属性数据转换坐标系，保留字段并输出属性数据 GPKG。',accepts:['attribute'],requiresGeometry:true},
  {category:'attribute',name:'矢量修复',description:'整理空间属性数据的无效或空几何，保留属性并输出属性数据 GPKG。',accepts:['attribute'],requiresGeometry:true},
  {category:'geometry',name:'缺失值筛选',description:'按选定字段移除含空值记录。',accepts:['geometry']},
  {category:'geometry',name:'字段与空间单元匹配',description:'按唯一连接键匹配 Shapefile，输出属性数据 GPKG 用于属性交叉验证，避免长字段名被截断。',accepts:['attribute','geometry']},
  {category:'geometry',name:'坐标系转换',description:'转换 Shapefile 坐标系，输出仍为几何数据 SHP。',accepts:['geometry']},
  {category:'geometry',name:'矢量修复',description:'修复 Shapefile 无效几何并移除空几何，输出仍为几何数据 SHP。',accepts:['geometry']}
];
const processCategoryLabels={attribute:'属性数据',raster:'栅格数据',geometry:'几何数据'};
function processToolDefinition(){return processToolDefinitions.find(tool=>tool.name===state.processTool&&tool.category===state.processCategory)||processToolDefinitions[0];}
function processSources(){const tool=processToolDefinition();return state.data.filter(item=>item.kind===state.processCategory&&tool.accepts.includes(item.kind)&&(!tool.formats||tool.formats.includes(String(item.format).toUpperCase()))&&(!tool.requiresGeometry||isVectorData(item)));}
function selectProcessTool(name,category){
  const tool=processToolDefinitions.find(item=>item.name===name&&item.category===category)||processToolDefinitions.find(item=>item.name===name);if(!tool)return;
  state.processCategory=tool.category;state.processTool=name;state.processDataIds=[];
  state.processOptions={referenceId:'',resampling:'bilinear',fields:[],joinKeyA:'',joinKeyB:'',targetCrs:''};
}
function processSelect(root,title,id,options,value){
  const label=makeElement('label',title,'field-label'),select=document.createElement('select');select.id=id;
  for(const [text,optionValue] of options)select.add(new Option(text,optionValue));
  select.value=value||'';label.append(select);root.append(label);return select;
}
function renderProcess(){
  const root=$('#process-tools'),sidebar=$('#process-tree'),rightStack=makeElement('div','','process-tool-stack');root.replaceChildren();sidebar.replaceChildren();
  for(const category of dataKinds){
    const group=makeElement('section','','process-tool-group'),treeGroup=makeElement('details','','data-group');group.dataset.category=category;treeGroup.open=true;
    group.append(makeElement('h3',processCategoryLabels[category]+'预处理'));treeGroup.append(makeElement('summary',processCategoryLabels[category]+'预处理'));
    for(const tool of processToolDefinitions.filter(item=>item.category===category)){
      const selected=state.processCategory===category&&state.processTool===tool.name;
      const button=makeElement('button','','process-tool'+(selected?' selected':'')),label=makeElement('span');button.type='button';button.setAttribute('aria-pressed',String(selected));
      label.append(makeElement('strong',tool.name),makeElement('small',tool.description));button.append(makeElement('span','◈','tool-symbol'),label);
      button.addEventListener('click',()=>{selectProcessTool(tool.name,category);renderProcess();});group.append(button);
      const entry=makeElement('button','','tree-item'+(selected?' selected':''));entry.type='button';entry.dataset.openDoc='preprocess';entry.dataset.processTool=tool.name;entry.dataset.processCategory=category;
      entry.append(makeElement('span','◈','tree-file-icon'),makeElement('span',tool.name));treeGroup.append(entry);
    }
    if(category==='attribute')root.append(group);else rightStack.append(group);sidebar.append(treeGroup);
  }
  if(rightStack.childElementCount)root.append(rightStack);
  const tool=processToolDefinition(),available=processSources(),select=$('#process-input');
  select.multiple=Boolean(tool.multiple);select.replaceChildren(new Option('请选择项目数据',''));
  for(const item of available){const option=new Option(item.name,item.id);option.setAttribute('translate','no');select.add(option);}
  const currentIds=state.processDataIds.filter(id=>available.some(item=>item.id===id));
  if(!currentIds.length&&available.length&&!tool.multiple)currentIds.push(available[0].id);
  state.processDataIds=tool.multiple?currentIds:currentIds.slice(0,1);
  for(const option of select.options)option.selected=state.processDataIds.includes(option.value);
  if(!tool.multiple)select.value=state.processDataIds[0]||'';
  $('#process-input-field').replaceChildren(makeElement('span',tool.multiple?'输入栅格（可多选）':tool.name==='字段与空间单元匹配'?'参考数据':'输入数据'),select);
  $('#process-title').textContent=taskKinds[state.processCategory].short+'数据 · '+tool.name;$('#process-detail-text').textContent=tool.description;
  $('#process-output').value=state.processOptions.outputName||'';
  select.onchange=()=>{state.processDataIds=[...select.selectedOptions].map(option=>option.value).filter(Boolean);renderProcessOptions();};
  $('#process-output').oninput=()=>{state.processOptions.outputName=$('#process-output').value;};
  renderProcessOptions();renderProcessHistory();
}
function renderProcessOptions(){
  const root=$('#process-options');root.replaceChildren();
  const item=getData(state.processDataIds[0]),options=state.processOptions;
  if(state.processTool==='栅格对齐'){
    const chosen=state.processDataIds.map(getData).filter(Boolean);
    if(chosen.length){
      if(!chosen.some(source=>source.id===options.referenceId))options.referenceId=chosen[0].id;
      const reference=processSelect(root,'参考栅格','process-reference',chosen.map(source=>[source.name,source.id]),options.referenceId);
      for(const option of reference.options)option.setAttribute('translate','no');
      reference.onchange=()=>{options.referenceId=reference.value;};
      const method=processSelect(root,'重采样方法','process-resampling',[
        ['最近邻（类别数据）','near'],['双线性（连续数据）','bilinear'],['三次卷积（连续数据）','cubic'],['平均值','average']
      ],options.resampling||'bilinear');
      method.onchange=()=>{options.resampling=method.value;};
    }
  }
  if(state.processTool==='表格结构整理'&&item){
    for(const [title,key,fallback] of [['工作表名称（留空为第一张）','sheetName',''],['表头行号（从 1 开始）','headerRow','1'],['数据起始行（留空为表头下一行）','firstDataRow',''],['数据结束行（可选）','lastDataRow',''],['Excel 列范围（如 A,C:F；留空为全部）','usecols','']]){
      options[key]??=fallback;const label=makeElement('label',title,'field-label'),input=document.createElement('input');input.type='text';input.value=options[key];
      input.addEventListener('input',()=>{options[key]=input.value;});label.append(input);root.append(label);
    }
    root.append(makeElement('p','保留原文件，输出 CSV 后可继续缺失值筛选、字段匹配及交叉验证。不会执行宏或重新计算公式。','parameter-tip'));
  }
  if(state.processTool==='缺失值筛选'&&item){
    const heading=makeElement('div','选择要检查缺失值的字段','process-field-heading');root.append(heading);
    const fields=makeElement('div','','process-field-list');
    for(const name of item.fields||[]){
      const label=makeElement('label','','process-field-choice'),checkbox=document.createElement('input');checkbox.type='checkbox';checkbox.value=name;checkbox.checked=options.fields.includes(name);
      checkbox.addEventListener('change',()=>{options.fields=[...fields.querySelectorAll('input:checked')].map(input=>input.value);});
      label.append(checkbox,makeLiteral('span',name));fields.append(label);
    }
    root.append(fields);
  }
  if(state.processTool==='字段与空间单元匹配'&&item){
    const candidates=state.data.filter(source=>processToolDefinition().accepts.includes(source.kind)&&source.id!==item.id);
    if(!candidates.some(source=>source.id===options.secondId))options.secondId=candidates[0]?.id||'';
    const second=processSelect(root,'第二份数据','process-second',candidates.map(source=>[source.name,source.id]),options.secondId);
    for(const option of second.options)option.setAttribute('translate','no');
    second.onchange=()=>{options.secondId=second.value;options.joinKeyA='';options.joinKeyB='';renderProcessOptions();};
    const comparison=getData(options.secondId);
    if(comparison){
      const left=processSelect(root,'参考数据连接键','process-join-a',(item.fields||[]).map(field=>[field,field]),options.joinKeyA);
      const right=processSelect(root,'比较数据连接键','process-join-b',(comparison.fields||[]).map(field=>[field,field]),options.joinKeyB);
      for(const option of [...left.options,...right.options])option.setAttribute('translate','no');
      left.onchange=()=>{options.joinKeyA=left.value;};right.onchange=()=>{options.joinKeyB=right.value;};
    }
  }
  if(state.processTool==='连接属性表与边界'&&item)renderBoundaryJoinOptions(root,item,options);
  if(state.processTool==='坐标系转换'&&item){
    if(!options.targetCrs)options.targetCrs=item.crs||'EPSG:32650';
    const label=makeElement('label','目标坐标系 CRS','field-label'),input=document.createElement('input');input.type='text';input.value=options.targetCrs;
    input.addEventListener('input',()=>{options.targetCrs=input.value;});label.append(input);root.append(label);
  }
  $('#run-process').disabled=!state.projectLocation;
}
function renderBoundaryJoinOptions(root,item,options){
  const mode=processSelect(root,'边界来源','process-boundary-mode',
    [['选择项目边界','project'],['按行政区划代码从 DataV 获取','datav']],options.boundaryMode||'project');
  mode.onchange=()=>{options.boundaryMode=mode.value;renderProcessOptions();};
  const fields=item.fields||[];
  const preferred=fields.find(field=>['adcode','region_code','行政区划代码'].includes(field))||'';
  if(!fields.includes(options.tableKey))options.tableKey=mode.value==='datav'?preferred:'';
  const key=processSelect(root,'CSV 连接字段','process-boundary-table-key',
    [['请选择字段',''],...fields.map(field=>[field,field])],options.tableKey);
  key.onchange=()=>{options.tableKey=key.value;};
  if(mode.value==='project'){
    const choices=state.data.filter(source=>source.id!==item.id&&isVectorData(source));
    if(!choices.some(source=>source.id===options.boundaryId)){options.boundaryId='';options.boundaryKey='';}
    const select=processSelect(root,'项目边界','process-boundary-source',
      [['请选择面边界',''],...choices.map(source=>[source.name,source.id])],options.boundaryId);
    select.onchange=()=>{options.boundaryId=select.value;options.boundaryKey='';renderProcessOptions();};
    const boundary=getData(options.boundaryId);
    if(boundary){
      const key=processSelect(root,'边界连接字段','process-boundary-key',
        [['请选择字段',''],...(boundary.fields||[]).map(field=>[field,field])],options.boundaryKey);
      key.onchange=()=>{options.boundaryKey=key.value;};
    }
    root.append(makeElement('p','可先在项目数据中导入 GeoJSON 等面边界，再选择两侧的连接字段。','parameter-tip'));
  }else{
    root.append(makeElement('p','所选字段须包含六位行政区划代码。按表中的代码获取对应边界。','parameter-tip'));
  }
  if(options.boundaryFieldsFor!==item.id){options.boundaryFieldsFor=item.id;options.keepFields=null;}
  const details=document.createElement('details');details.append(makeElement('summary','保留属性字段（默认全部）'));
  const choices=makeElement('div','','process-field-list');
  for(const field of fields){
    const label=makeElement('label','','process-field-choice'),checkbox=document.createElement('input');
    checkbox.type='checkbox';checkbox.value=field;checkbox.checked=options.keepFields===null||options.keepFields.includes(field);
    checkbox.onchange=()=>{options.keepFields=[...choices.querySelectorAll('input:checked')].map(input=>input.value);};
    label.append(checkbox,makeLiteral('span',field));choices.append(label);
  }
  details.append(choices);root.append(details);
}
function renderProcessHistory(){
  const root=$('#process-history');root.replaceChildren();
  if(!state.preprocessHistory.length){root.append(makeElement('p','尚无预处理记录。','empty-state'));return;}
  for(const record of state.preprocessHistory){
    const row=makeElement('article','','process-history-entry');
    const heading=makeElement('div','','process-history-heading');heading.append(makeElement('strong',(processCategoryLabels[record.category]?processCategoryLabels[record.category]+' · ':'')+record.tool),makeElement('small',record.status==='failed'?'失败':'完成'));
    const sources=makeLiteral('p',(record.inputNames||[]).join('、'),'process-history-paths');
    const outputs=makeLiteral('p',(record.outputNames||[]).join('、')||'—','process-history-paths');
    const message=state.language==='en'?(record.message_en||translateValue(record.message||'')):(record.message||'');
    row.append(heading,makeElement('small',new Date(record.createdAt).toLocaleString(state.language==='en'?'en-US':'zh-CN'),'process-history-date'),makeElement('span','来源：','process-history-label'),sources,makeElement('span','产物：','process-history-label'),outputs,makeLiteral('p',message,'parameter-tip'));
    root.append(row);
  }
}
function processValidation(ids){
  if(state.processTool==='栅格对齐'&&ids.length<2)return '请至少选择两份栅格数据';
  if(!ids.length)return '请选择一份数据';
  if(state.processTool==='表格结构整理'&&!/\.(xlsx|xls|xlsm)$/i.test(getData(ids[0])?.path||getData(ids[0])?.name||''))return '请选择 Excel 工作簿';
  if(state.processTool==='缺失值筛选'&&!state.processOptions.fields.length)return '请至少勾选一个字段';
  if(state.processTool==='字段与空间单元匹配'){
    if(!state.processOptions.secondId)return '请选择第二份数据';
    if(!state.processOptions.joinKeyA||!state.processOptions.joinKeyB)return '请选择连接键';
  }
  if(state.processTool==='连接属性表与边界'){
    const options=state.processOptions;
    if(!options.tableKey)return '请选择 CSV 连接字段';
    if(options.boundaryMode!=='datav'&&(!options.boundaryId||!options.boundaryKey))return '请选择项目边界及其连接字段';
  }
  if(state.processTool==='坐标系转换'&&!state.processOptions.targetCrs.trim())return '请填写目标坐标系';
  if(state.processTool==='栅格对齐'&&!state.processOptions.referenceId)return '请选择参考栅格';
  return '';
}
async function previewProcess(){
  const ids=[...state.processDataIds];
  if(state.processTool==='字段与空间单元匹配'&&state.processOptions.secondId)ids.push(state.processOptions.secondId);
  const boundaryJoin=state.processTool==='连接属性表与边界',options=state.processOptions;
  if(boundaryJoin&&options.boundaryMode!=='datav'&&options.boundaryId)ids.push(options.boundaryId);
  const issue=processValidation(ids);if(issue){$('#process-status').textContent=translateValue(issue);setStatus(issue);return;}
  const inputNames=ids.map(id=>getData(id)?.name||id),task={tool:state.processTool,dataIds:ids,outputName:state.processOptions.outputName||$('#process-output').value.trim()};
  if(state.processTool==='栅格对齐')Object.assign(task,{referenceId:state.processOptions.referenceId,resampling:state.processOptions.resampling});
  if(state.processTool==='表格结构整理')task.tableLayout=Object.fromEntries(['sheetName','headerRow','firstDataRow','lastDataRow','usecols'].map(key=>[key,state.processOptions[key]||'']));
  if(state.processTool==='缺失值筛选')task.fields=[...state.processOptions.fields];
  if(state.processTool==='字段与空间单元匹配')task.joinKeys=[state.processOptions.joinKeyA,state.processOptions.joinKeyB];
  if(state.processTool==='坐标系转换')task.targetCrs=state.processOptions.targetCrs.trim();
  if(boundaryJoin)Object.assign(task,{boundaryMode:options.boundaryMode||'project',tableKey:options.tableKey,
    boundaryKey:options.boundaryKey,keepFields:options.keepFields});
  const button=$('#run-process');button.disabled=true;$('#process-status').textContent='正在执行本地预处理…';
  try{
    const result=await desktopRequest('preprocess',task),produced=result.data||[];
    for(const item of produced){const existing=state.data.findIndex(source=>source.id===item.id);if(existing>=0)state.data[existing]=item;else state.data.push(item);}
    const message=state.language==='en'?(result.message_en||translateValue(result.message||'')):(result.message||'');
    state.preprocessHistory.unshift({id:'preprocess-'+Date.now(),category:state.processCategory,tool:state.processTool,inputNames,outputNames:produced.map(item=>item.name),outputs:produced.map(({id,name,path,format})=>({id,name,path,format})),createdAt:new Date().toISOString(),status:'complete',message:result.message||'',message_en:result.message_en||'',details:result.details||{}});
    state.preprocessHistory=state.preprocessHistory.slice(0,100);$('#process-status').textContent=message;
    renderExplorer();renderVisualSources();renderProcessHistory();
    if(boundaryJoin&&produced.length){activateSection('project',true);openData(produced[0].id);}
    await saveProjectState();setStatus(message);
  }catch(error){
    const message=error.message||String(error),messageEn=translateValue(message);
    state.preprocessHistory.unshift({id:'preprocess-'+Date.now(),category:state.processCategory,tool:state.processTool,inputNames,outputNames:[],createdAt:new Date().toISOString(),status:'failed',message,message_en:messageEn});
    state.preprocessHistory=state.preprocessHistory.slice(0,100);renderProcessHistory();$('#process-status').textContent=state.language==='en'?messageEn:message;setStatus($('#process-status').textContent);
    try{await saveProjectState();}catch(saveError){setStatus(message+' · 保存失败：'+saveError.message);}
  }finally{button.disabled=false;}
}
function reportPairLabel(result,pair){
  const label=result.pairs?.find(item=>item.key===pair)?.label||pair.replace('__vs__',' ~ ');
  return label==='reference_Y ~ comparison_X' ? translateValue('参考数据与比较数据') : label;
}
function renderLocalStatistics(root,result,kind){
  const groups=Object.entries(result.local_statistics||{}).filter(([,metrics])=>
    metrics&&Object.values(metrics).some(stats=>stats&&Object.keys(stats).length));
  if(!groups.length)return;
  const section=makeElement('section','','report-local-statistics');
  section.append(makeElement('h2','局部统计'));
  const labels={count:'有效样本数',mean:'均值',median:'中位数',sd:'标准差',min:'最小值',q1:'下四分位数',q3:'上四分位数',max:'最大值'};
  const numberFormat=new Intl.NumberFormat(state.language,{maximumSignificantDigits:6,useGrouping:false});
  const scientificFormat=new Intl.NumberFormat(state.language,{notation:'scientific',maximumSignificantDigits:6});
  const formatValue=value=>{
    const number=typeof value==='number'||(typeof value==='string'&&value.trim())?Number(value):NaN;
    if(!Number.isFinite(number))return '—';
    return number!==0&&Math.abs(number)<0.0001?scientificFormat.format(number):numberFormat.format(number);
  };
  for(const [pair,metrics] of groups){
    const rows=Object.entries(metrics).filter(([,stats])=>stats&&Object.keys(stats).length);
    const keys=new Set(rows.flatMap(([,stats])=>Object.keys(stats)));
    const columns=[...Object.keys(labels).filter(key=>keys.has(key)),...[...keys].filter(key=>!Object.hasOwn(labels,key))];
    const heading=reportPairLabel(result,pair);
    const scroll=makeElement('div','','report-statistics-scroll');
    scroll.tabIndex=0;scroll.setAttribute('role','region');scroll.setAttribute('aria-label',heading);
    const table=makeElement('table','','report-statistics-table');
    const header=document.createElement('tr');
    for(const text of ['指标',...columns.map(key=>labels[key]||key)]){
      const cell=makeElement('th',text);cell.scope='col';header.append(cell);
    }
    table.createTHead().append(header);
    const body=table.createTBody();
    for(const [metric,stats] of rows){
      const row=body.insertRow(),label=makeElement('th',metricLabel(kind,metric));
      label.scope='row';row.append(label);
      for(const key of columns)row.append(makeElement('td',formatValue(stats[key])));
    }
    scroll.append(table);
    section.append(makeLiteral('h3',heading),scroll);
  }
  root.append(section);
}
function renderReport(){
  const run=state.runs.find(item=>item.id===state.activeReportId);$('#report-empty').hidden=Boolean(run);$('#report-content').hidden=!run;$('#report-status').hidden=!run;$('#export-report').disabled=true;if(!run)return;
  $$('.report-tab').forEach(button=>button.classList.toggle('active',button.dataset.reportTab==='summary'));
  $('#report-summary').hidden=false;$('#report-baseline').hidden=true;$('#report-ai').hidden=true;
  const succeeded=!run.status||run.status==='success';$('#report-status').textContent=runStatusLabel(run);$('#report-status').className='status-chip '+(succeeded?'run-success':'run-failed');
  $('#report-run-title').setAttribute('translate','no');$('#report-run-title').textContent=run.taskName+' · '+run.id;
  const result=run.result||{},root=$('#report-summary');root.replaceChildren();
  root.append(makeElement('p',result.message||run.error||'','parameter-tip'));
  if(!succeeded){
    const diagnostic=run.diagnostics||result.diagnostics||{},file=diagnostic.file||diagnostic.script||'';
    const location=file?file+(diagnostic.line?':'+diagnostic.line:'（算法日志未提供行号）')+(diagnostic.function?' · '+diagnostic.function:''):'未能从运行日志中提取文件位置';
    const block=makeElement('section','','run-error-block');block.append(makeElement('h2','错误位置'),makeElement('p',location,'run-error-location'));
    const details=document.createElement('details'),summary=makeElement('summary','查看异常堆栈与算法日志');
    const log=[diagnostic.traceback,diagnostic.stderr?'算法标准错误：\n'+diagnostic.stderr:'',diagnostic.stdout?'算法标准输出：\n'+diagnostic.stdout:''].filter(Boolean).join('\n\n')||JSON.stringify(diagnostic,null,2)||run.error||'暂无错误堆栈';
    details.append(summary,makeElement('pre',log));block.append(details);root.append(block);
    const baseline=$('#report-baseline');baseline.replaceChildren(makeElement('h2','失败运行配置'));renderConfiguration(baseline,run.configuration||result.configuration||{});
    const ai=$('#report-ai');ai.replaceChildren(makeElement('p','当前运行失败，建议先根据错误位置与日志检查输入数据、依赖和算法参数。','parameter-tip'));
    return;
  }
  const groups=result.metrics_by_pair&&Object.keys(result.metrics_by_pair).length?result.metrics_by_pair:result.pairwise_metrics&&Object.keys(result.pairwise_metrics).length?result.pairwise_metrics:{Summary:result.metrics||{}};
  const selectedMetrics=new Set(run.configuration?.selected_metrics||result.configuration?.selected_metrics||run.selected||[]);
  const alwaysDisplayMetrics=new Set(['samples','dropped']);
  for(const [pair,values] of Object.entries(groups)){
    root.append(makeLiteral('h2',reportPairLabel(result,pair),'report-pair-heading'));const cards=makeElement('div','','report-metrics');
    for(const [key,value] of Object.entries(values)){
      const selectionKey=key.replace(/_median$/,'');
      if(selectedMetrics.size&&!selectedMetrics.has(selectionKey)&&!alwaysDisplayMetrics.has(key))continue;
      const label=metricLabel(run.kind,selectionKey)+(key!==selectionKey?' · 中位数':'');
      const card=makeElement('div','','report-metric');
      card.append(makeElement('small',label),makeElement('strong',value===null?'—':typeof value==='number'?value.toLocaleString(state.language,{maximumSignificantDigits:7}):String(value)));
      cards.append(card);
    }
    root.append(cards);
  }
  renderLocalStatistics(root,result,run.kind);
  const baseline=$('#report-baseline');baseline.replaceChildren(makeElement('h2','运行配置'));renderConfiguration(baseline,run.configuration||result.configuration||{});
  const ai=$('#report-ai');ai.replaceChildren();
  const interpretation=result.ai_interpretation;
  if(interpretation?.status==='success'){
    ai.append(makeElement('p','AI 辅助解读，仅供参考。请结合算法指标、局部统计和空间图件进行判断。','parameter-tip'));
    ai.append(makeElement('h2','摘要'),makeElement('p',interpretation.summary||''));
    if(interpretation.observations?.length){ai.append(makeElement('h2','结果观察'));const list=makeElement('ul');for(const item of interpretation.observations)list.append(makeElement('li',item));ai.append(list);}
    if(interpretation.limitations?.length){ai.append(makeElement('h2','解释边界'));const list=makeElement('ul');for(const item of interpretation.limitations)list.append(makeElement('li',item));ai.append(list);}
    ai.append(makeElement('small','生成模型：'+(interpretation.model||'DeepSeek')));
  }else ai.append(makeElement('p','本次未生成 AI 解读。算法计算结果与基础报告仍可使用。','parameter-tip'));
  $('#export-report').disabled=!result.artifacts?.report;
}
function renderConfiguration(root,configuration){
  const labels={data_names:'参与比较的数据',data_ids:'数据记录',fields:'比较字段',join_keys:'空间单元配对字段',selected_metrics:'计算指标',outputs:'生成图件',analysis_type:'分析类型',gwr_enabled:'局部分析',bandwidth:'带宽设置',window_size:'局部窗口',window:'局部窗口',bandwidth_strategy:'带宽策略',strategy:'带宽策略',bandwidth_min:'带宽下限',bandwidth_max:'带宽上限',min:'带宽下限',max:'带宽上限',step:'搜索步长',kernel:'核函数',adaptive:'自适应带宽',crs:'坐标系',nodata:'NoData处理',resampling:'重采样方法',output_dir:'结果目录',data_path:'分析数据文件',comparison_rows:'比较表记录数',reference_rows:'参考表记录数',matched:'配对记录数',unmatched_reference:'未匹配参考记录数',unmatched_comparison:'未匹配比较记录数',join_keys_inferred:'自动识别连接键',coordinate_x:'X 坐标字段',coordinate_y:'Y 坐标字段',coordinate_crs:'坐标系',bandwidth_mode:'邻域类型',bandwidth_approach:'自动选择准则',gwr_bandwidth_used:'实际使用带宽',gwr_projection_method:'投影选择方式',gwr_valid_samples:'GWR 有效样本数',gwr_distinct_locations:'不同空间位置数'};
  const rows=[];
  const visit=(value,path)=>{
    if(value===null||value===undefined||value===''||(Array.isArray(value)&&value.length===0))return;
    if(Array.isArray(value)){
      if(value.length)rows.push([labels[path.at(-1)||'']||(path.at(-1)||'配置项').replaceAll('_',' '),value.join('、')]);
      return;
    }
    if(typeof value==='object'){
      const entries=Object.entries(value).filter(([,child])=>child!==null&&child!==undefined&&child!==''&&!(Array.isArray(child)&&child.length===0)&&!(child&&typeof child==='object'&&!Array.isArray(child)&&Object.keys(child).length===0));
      if(!entries.length)return;
      for(const [key,child] of entries)visit(child,[...path,key]);
      return;
    }
    const key=path.at(-1)||'配置项';
    if((key==='coordinate_x'||key==='coordinate_y')&&value==='coord_')return;
    if(key==='coordinate_crs'&&![configuration.coordinate_x,configuration.coordinate_y].every(axis=>axis&&axis!=='coord_'))return;
    let display=typeof value==='boolean'?(value?'是':'否'):String(value);
    if((key==='gwr_bandwidth_used'||key==='bandwidth')&&configuration.gwr_enabled&&Number.isFinite(Number(value))){
      const units={'距离（米）':'米','最近邻个数':'个邻居'};
      const unit=units[configuration.bandwidth_mode];
      if(unit)display=Number(value).toLocaleString(state.language,{maximumFractionDigits:unit==='米'?2:0})+' '+translateValue(unit);
    }
    if(key.endsWith('_path')||key==='output_dir')display=display.split(/[\\/]/).filter(Boolean).at(-1)||display;
    rows.push([labels[key]||key.replaceAll('_',' '),display]);
  };
  visit(configuration,[]);
  if(!rows.length){root.append(makeElement('p','本次运行没有需要展示的额外参数。','parameter-tip'));return;}
  const table=makeElement('table','', 'result-table configuration-table');
  for(const [label,value] of rows){const row=document.createElement('tr');row.append(makeElement('th',label),makeElement('td',value));table.append(row);}
  root.append(table);
}
function metricLabel(kind,key){
  const aliases={samples:'有效样本数',dropped:'剔除样本数',coefficient_median:'局部回归系数中位数',local_r2_median:'局部 R² 中位数',local_corr_median:'局部相关系数中位数',lme_median:'局部 ME 中位数',lmae_median:'局部 MAE 中位数',lmre_median:'局部 MRE 中位数',lrmse_median:'局部 RMSE 中位数'};
  if(key in aliases)return aliases[key];
  if(kind==='attribute'&&key==='gwr_r2')return 'GWR R²（全局）';
  for(const group of metricDefinitions[kind]||[])for(const [metric,label] of group.items)if(metric===key)return label;
  return key;
}
function runStatusLabel(run){return !run.status||run.status==='success'?'运行成功':'运行失败';}
let taskRunning=false;
let agentBusy=false;
let discoveryBusy=false;
let discoveryCancelRequested=false;
let discoveryCleanupBusy=false;
let agentCancelRequested=false;
let forceAgentScroll=false;
let agentWorkflowShare=Number(localStorage.getItem('same-agent-workflow-share'))||55;
let downloadProgressTimer=0;
function ensureAgentRasterTask(){
  const rasterData=state.data.filter(source=>source.kind==='raster');
  const active=activeTask();
  if(!active){setStatus('请先新建或选择一个项目任务，再开始智能体工作流。');return null;}
  if(active.kind!=='raster'){setStatus('当前智能体原型仅接入栅格交叉验证，请选择栅格项目任务。');return null;}
  const item=active;
  if(item.dataIds.filter(id=>rasterData.some(source=>source.id===id)).length<2){
    if(rasterData.length<2){setStatus('项目内至少需要两份栅格数据才能继续。');return null;}
    item.dataIds=rasterData.map(source=>source.id);
    item.fields=item.dataIds.map(()=> '1');
  }
  if(!item.selected.size)item.selected=new Set(['samples','me','mae','rmse','pearson','lme','lmae']);
  if(!item.outputs.size)item.outputs=new Set(['scatter','difference']);
  return item;
}
async function runConfiguration(){
  const item=activeTask();if(!item||taskRunning||agentBusy)return;const issue=issueForTask(item);if(issue){setStatus(issue);return;}
  taskRunning=true;$('#run-task').disabled=$('#manual-run').disabled=true;setStatus('正在执行本地算法…');
  try{
    const snapshot=serializeTask(item);let run;
    try{
      await saveProjectState();run=await desktopRequest('run',snapshot,7200000);
      if(!run||!run.status)run={...run,status:run?.result?.status==='success'?'success':'failed'};
    }catch(error){
      if(agentCancelRequested){setStatus('当前算法运行已取消。');return;}
      const message=error.message||String(error);
      run={id:'client-failure-'+Date.now(),taskId:item.id,taskName:item.name,kind:item.kind,dataNames:item.dataIds.map(id=>getData(id)?.name||id),selected:snapshot.selected,createdAt:new Date().toISOString(),status:'failed',error:message,configuration:snapshot,diagnostics:{stage:'桌面端运行请求',exception_type:'ClientError',message,traceback:error.stack||message}};
    }
    state.runs.push(run);item.lastRun=run.id;state.activeReportId=run.id;
    try{await saveProjectState();}catch(error){setStatus('运行记录已保留在当前界面，但保存项目记录失败：'+error.message);}
    renderAll();openDocument('run',run.id,{runId:run.id});setStatus(runStatusLabel(run));
  }finally{taskRunning=false;agentCancelRequested=false;updateTaskValidation();updateAgent();}
}
async function generateBandwidthGif(){
  const item=activeTask();if(!item||taskRunning||agentBusy)return;
  const issue=issueForTask(item);if(issue){setStatus(issue);return;}
  const button=$('#generate-bandwidth-gif');if(button)button.disabled=true;
  taskRunning=true;setStatus('正在生成带宽区间 GIF…');
  try{
    await saveProjectState();
    const result=await desktopRequest('bandwidthGif',serializeTask(item),7200000);
    const record={...result,id:'bandwidth-'+Date.now(),taskId:item.id,taskName:item.name,createdAt:new Date().toISOString()};
    state.bandwidthGifs=[record,...state.bandwidthGifs.filter(value=>value.id!==record.id)].slice(0,100);
    state.visual.bandwidthId=record.id;item.bandwidth.lastGif=record.id;
    await saveProjectState();state.visual.tab='bandwidth';activateSection('visual',true);setVisualTab('bandwidth');setStatus('带宽变化 GIF 已生成');
  }catch(error){setStatus('带宽 GIF 生成失败：'+(error.message||String(error)));}
  finally{taskRunning=false;renderBandwidth();updateTaskValidation();}
}
function renderHistory(){
  const root=$('#history-list');root.replaceChildren();
  if(!state.runs.length){root.append(makeElement('div','项目中暂无运行记录。','empty-state'));return;}
  for(const run of [...state.runs].reverse()){
    const row=makeElement('button','','history-row');row.type='button';row.dataset.runId=run.id;
    const summary=makeElement('span','');summary.append(makeLiteral('strong',run.taskName),makeLiteral('small',run.id+' · '+run.createdAt));
    const status=makeElement('span',runStatusLabel(run),'status-chip '+(!run.status||run.status==='success'?'run-success':'run-failed'));
    row.append(summary,status);root.append(row);
  }
}
function renderOutputs(){
  const root=$('#output-list');root.replaceChildren();
  for(const run of [...state.runs].reverse())for(const [name,artifactPath] of Object.entries(run.result?.artifacts||{})){
    const row=makeElement('button','','output-row');row.type='button';row.append(makeElement('span','▤','tree-file-icon'),makeLiteral('span',name),makeLiteral('small',run.id));
    row.title=artifactPath;row.addEventListener('click',()=>desktopRequest('openArtifact',{path:artifactPath}).catch(error=>setStatus(error.message)));root.append(row);
  }
  for(const record of [...state.preprocessHistory].reverse())for(const output of record.outputs||[]){
    const row=makeElement('button','','output-row');row.type='button';row.dataset.dataId=output.id;
    row.append(makeElement('span','▤','tree-file-icon'),makeLiteral('span',output.name),makeElement('small',record.tool));root.append(row);
  }
  if(!root.children.length)root.append(makeElement('div','尚无结果文件。','empty-state'));
}
function getDiscoveryTransitionLabel(index,discovery,result,stage,downloading){
  if(index===0)return stage>0?'需求已整理':discoveryBusy?'正在解析检索需求':'等待需求描述';
  if(index===1){
    const count=discovery.selectedIds?.length||result?.selectedIds?.length||0;
    if(result?.status==='interrupted')return `找到 ${(result.candidates||[]).length} 份候选 · 等待确认`;
    if(count&&['confirmed','downloaded','download_partial'].includes(result?.status))return `已确认 ${count} 份候选数据`;
    if(stage>1)return '候选数据已确认';
    return discoveryBusy?'正在检索公开数据门户':'等待检索';
  }
  if(index===2){
    if(downloading&&discovery.progress?.status==='complete')return '下载完成，正在校验并准备分析';
    if(downloading&&discovery.progress?.status==='partial')return '有数据下载失败，正在整理已完成文件';
    if(downloading)return '正在下载并归档到项目数据';
    if(result?.status==='downloaded')return '数据已下载并归档';
    if(result?.status==='download_partial')return '部分数据已归档，可重试失败项';
    if(stage>2)return '数据获取与归档已完成';
    return '等待候选确认';
  }
  if(index===3){
    if(stage>3)return result?.kind==='attribute'?'属性配对与校验已完成':'栅格对齐与校验已完成';
    if(result?.analysis_status==='preprocess_failed'&&!discoveryBusy)return '预处理失败，可在对话中重试';
    if(result?.analysis_status==='needs_more_data')return '至少需要两份数据';
    return stage===3&&discoveryBusy?'正在校验数据并生成分析计划':stage===3?'等待预处理':'等待数据归档';
  }
  if(index===4){
    if(stage>4)return '交叉验证计算已完成';
    if(stage===4&&discoveryBusy)return '正在生成分析计划';
    if(result?.analysis_status==='plan_failed')return '分析计划生成失败，可在对话中重试';
    return stage===4?'等待确认分析方案':'等待数据校验';
  }
  return stage>=6?'报告已生成':stage===5?'正在整理结果并生成报告':'等待交叉验证完成';
}
function getTaskTransitionLabel(index,item,stage){
  if(index===0)return stage>0?'需求已整理':stage===0?'正在明确分析需求':'等待需求';
  if(index===1)return stage>1?'比较数据已确定':stage===1?'正在确认比较数据':'等待需求整理';
  if(index===2)return stage>2?'数据已获取并归档':stage===2?'正在获取与归档数据':'等待比较数据确认';
  if(index===3)return stage>3?'预处理与校验已完成':stage===3?'正在预处理与校验数据':'等待数据归档';
  if(index===4)return stage>4?'交叉验证已完成':stage===4?'等待确认分析方案':'等待预处理完成';
  return stage>=6?'报告已生成':stage===5?'正在生成结果与报告':'等待交叉验证完成';
}
function updateAgent(){
  const item=activeTask(), discovery=state.agentDiscovery;
  if(item&&discovery)discovery.chat=item.chat;
  const searching=Boolean(discovery?.result||discoveryBusy);
  const result=discovery?.result;
  const acquiring=searching&&discoveryBusy&&discovery.remoteOperationActive&&['download','retry'].includes(discovery.phase);
  const downloading=acquiring&&discovery.progress?.status!=='complete';
  const preparing=(acquiring&&!downloading)||(searching&&discoveryBusy&&discovery.phase==='analysis'&&discovery.remoteOperationActive);
  const planning=preparing&&discovery.phase==='analysis'&&result?.preprocess?.data?.length>=2;
  const failureStage=searching&&!discoveryBusy
    ?{preprocess_failed:3,plan_failed:4}[result?.analysis_status]:undefined;
  const stage=searching
    ?downloading?2:planning?4:preparing?3:failureStage!==undefined?failureStage
      :result?.status==='downloaded'
        ?result.analysis_status==='completed'?6:result.analysis_status==='interrupted'?4:3
        :result?.status==='download_partial'?2
          :result?.status==='confirmed'?2
            :result?.status==='interrupted'?1
              :discoveryBusy?0:null
    :(item?.stage??null);
  $('#agent-project-line').replaceChildren(makeLiteral('span',state.project+'  /  '+(item?.name||'未选择项目任务')));
  const root=$('#agent-steps'),workflowScrollTop=root.parentElement.scrollTop;root.replaceChildren();
  workflowSteps.forEach((label,index)=>{
    const complete=stage!==null&&index<stage,current=index===stage;
    const failed=current&&index===failureStage;
    const running=current&&!failed&&(searching?discoveryBusy:taskRunning&&index===4);
    const row=makeElement('li','','agent-step'+(complete?' complete':failed?' failed':current?' current':''));
    row.append(makeElement('span',String(index+1),'step-number'));
    const content=makeElement('div','','agent-step-content');
    const main=makeElement('div','','agent-step-main');
    main.append(makeElement('span',label,'step-label'));
    main.append(makeElement('small',complete?'完成':failed?'失败':running?'进行中':current?'等待':'待执行','step-status'));
    content.append(main);
    const belongsToDownloadedTask=!searching&&item?.id===result?.analysis_task?.id;
    if(index===2&&(searching||belongsToDownloadedTask)&&(
      discovery?.progress||['confirmed','downloaded','download_partial'].includes(result?.status)||downloading
    ))content.append(renderDownloadProgress(discovery));
    if(index<workflowSteps.length-1){
      const transition=makeElement('div','','workflow-transition');
      const transitionLabel=searching
        ?getDiscoveryTransitionLabel(index,discovery,result,stage,downloading)
        :getTaskTransitionLabel(index,item,stage);
      transition.append(makeElement('span',transitionLabel,'workflow-transition-label'));
      const transitionState=complete?'complete':failed?'failed':running?'active':'pending';
      transition.classList.add(transitionState);
      if(transitionState==='active'&&index!==2){
        const miniTrack=makeElement('span','','workflow-transition-track');
        miniTrack.append(makeElement('span','','workflow-transition-fill'));transition.append(miniTrack);
      }
      row.append(content,transition);
    }else row.append(content);
    root.append(row);
  });
  root.parentElement.scrollTop=workflowScrollTop;
  const position=$('#agent-workflow-position');
  position.textContent=searching?(failureStage===4?'分析计划生成失败':failureStage===3?'预处理失败':planning?'正在生成分析计划':preparing?'正在准备分析':downloading?'正在下载数据':discoveryBusy?'正在处理':result?.status==='interrupted'?'等待确认候选':result?.status==='confirmed'?'候选已确认':result?.status==='downloaded'?'数据已归档':result?.status==='download_partial'?'部分数据已归档':'等待检索需求')
    :(stage===null?'未选择项目任务':stage>=6?'工作流已完成':`第 ${stage+1} 步 / ${workflowSteps.length}`);
  $('#agent-context').textContent=!item?'请先新建或选择一个属性或栅格交叉验证任务。'
    :failureStage!==undefined?'两份或更多已归档的数据可以用于重试。'
    :searching?'候选确认后开始获取数据。分析计划生成后，需确认才会运行算法。'
    :item.kind==='attribute'?'可描述名义 GDP 检索需求，或先在任务中选择已有数据和字段。':'描述已导入栅格的分析需求，或发送新的公开数据检索需求。';
  const workflow=$('.agent-workflow'),agentContent=$('#agent-content'),workflowToggle=$('#agent-workflow-toggle');
  workflow.classList.toggle('collapsed',state.agentWorkflowHidden);
  agentContent.classList.toggle('workflow-collapsed',state.agentWorkflowHidden);
  workflowToggle.setAttribute('aria-expanded',String(!state.agentWorkflowHidden));
  workflowToggle.setAttribute('aria-label',state.agentWorkflowHidden?'展开工作流':'收起工作流');
  workflowToggle.title=state.agentWorkflowHidden?'展开工作流':'收起工作流';
  agentContent.classList.toggle('conversation-collapsed',state.agentConversationHidden);
  const conversationToggle=$('#agent-conversation-toggle');
  conversationToggle.setAttribute('aria-expanded',String(!state.agentConversationHidden));
  conversationToggle.setAttribute('aria-label',state.agentConversationHidden?'展开需求对话':'收起需求对话');
  conversationToggle.title=state.agentConversationHidden?'展开需求对话':'收起需求对话';
  if(!state.agentWorkflowHidden)agentContent.style.setProperty('--agent-workflow-share',agentWorkflowShare+'%');
  const remoteOperationActive=Boolean(discovery?.remoteOperationActive);
  const cancelOperation=$('#agent-cancel-operation');
  const recoverableDownload=result?.status==='download_partial';
  cancelOperation.hidden=!(agentBusy||taskRunning||recoverableDownload||remoteOperationActive);
  cancelOperation.disabled=discoveryCancelRequested||agentCancelRequested||discoveryCleanupBusy||!(agentBusy||taskRunning||recoverableDownload||remoteOperationActive);
  cancelOperation.textContent=discoveryCleanupBusy?'正在清理失败记录…':discoveryCancelRequested||agentCancelRequested
    ?recoverableDownload&&!discoveryBusy?'正在检查任务…':'正在取消…'
    :agentBusy||taskRunning||remoteOperationActive?'取消当前操作':'清理失败任务';
  const messages=$('#agent-messages'),followTail=messages.scrollHeight-messages.scrollTop-messages.clientHeight<48;
  messages.replaceChildren();
  const transcript=item?.chat||[];
  const lastDiscoveryIndex=transcript.findLastIndex(entry=>entry?.[2]?.type==='discovery');
  if(transcript.length){
    for(let index=0;index<transcript.length;index++){
      const [role,messageText,meta]=transcript[index];
      if(role==='user'){
        const message=makeElement('div','','message user');message.append(makeElement('p',messageText));messages.append(message);continue;
      }
      const message=makeElement('article','','message assistant');
      message.append(makeElement('span','S','assistant-avatar'),makeElement('strong','智能体'));
      if(messageText)message.append(makeElement('p',messageText,'assistant-content'));
      if(meta?.type==='discovery')message.append(renderDiscoveryCard({
        result:meta.result,
        isCurrent:index===lastDiscoveryIndex&&meta.result?.threadId===result?.threadId&&meta.result?.analysis_status===result?.analysis_status,
        selectedIds:meta.result?.threadId===discovery?.result?.threadId
          ?discovery.selectedIds
          :meta.selectedIds||[],
      }));
      else if(searching&&lastDiscoveryIndex<0&&index===transcript.length-1&&result)
        message.append(renderDiscoveryCard({...discovery,isCurrent:true}));
      if(meta?.type==='plan')message.append(renderAgentPlanCard(item,meta.plan,meta.planId));
      if(meta?.type==='events')message.append(renderAgentEvents(meta.events));
      if(meta?.type==='result')message.append(renderAgentResult(meta.run));
      const layerData=meta?.type==='layer'?getData(meta.dataId):null;
      if(layerData){
        const layer=makeElement('button','','agent-layer-button');
        const name=makeLiteral('span',layerData.name,'agent-layer-name');
        name.title=layerData.name;
        layer.type='button';layer.dataset.layerOpen=layerData.id;
        layer.append(name,makeElement('span','打开图层','agent-layer-action'));
        message.append(layer);
      }
      messages.append(message);
    }
  }else messages.append(makeElement('div',!item?'请先创建或选择项目任务，再开始智能体工作流。':item.kind==='attribute'?'例如：找德国、法国、意大利和西班牙 2023 年的名义 GDP，比较整体差异并生成报告。':'描述你希望比较的数据和分析目标。','agent-empty'));
  if(searching&&discoveryBusy)messages.append(makeElement('p',preparing?'正在校验数据并准备分析…':discovery.phase==='download'?'正在获取并归档数据…':discovery.phase==='retry'?'正在重试失败的数据下载…':discovery.phase==='search'?'正在解析需求并查询公开数据门户…':discovery.phase==='analysis'?'正在继续分析准备…':'正在取消检索…','parameter-tip'));
  if(followTail||forceAgentScroll){messages.scrollTop=messages.scrollHeight;forceAgentScroll=false;}
}
function renderDiscoveryCard(discovery){
  const {result,selectedIds=[]}=discovery;
  const card=makeElement('section','','agent-plan-card');
  const awaiting=result.status==='interrupted'&&discovery.isCurrent!==false;
  const titles={interrupted:'待确认的数据候选',confirmed:'已确认的数据候选',downloaded:'数据已下载并归档',download_partial:'部分数据已归档',cancelled:'已取消的检索',needs_input:'需要补充检索条件',no_results:'未找到可确认的候选',search_failed:'检索失败'};
  card.append(makeElement('h3',titles[result.status]));
  const query=result.query||{};
  if(query.country_names?.length)card.append(makeLiteral('p',query.country_names.join('、')+' · '+query.year+' 年 · 当年价格，'+(query.unit||'欧元'),'parameter-tip'));
  if(query.resolved_units?.length)card.append(makeLiteral('p',`来源共同覆盖核验后，本次拟比较 ${query.resolved_units.length} 个空间单元：${query.resolved_units.join('、')}`,'parameter-tip'));
  if(query.bbox){
    const range=query.bbox.map(value=>Number(value.toFixed(6))).join('，');
    const qualifier=query.extent_kind==='approximate'?'模型估计范围，请核对':'WGS84 范围';
    card.append(makeLiteral('p',`${query.area?`${query.area} · `:''}${qualifier}（西、南、东、北）${range}`,'parameter-tip'));
  }
  const notices=[...(result.notices||[])];
  if(result.kind==='attribute'&&result.status==='downloaded'&&result.query?.catalog==='china_provincial_gdp'&&!notices.some(value=>value.includes('视觉模型转录')))notices.push('JPG 表格经过视觉转录与复核；请抽查原表，再确认分析计划。');
  for(const notice of notices)card.append(makeLiteral('p',notice,'parameter-tip'));
  for(const record of result.downloads||[]){
    const row=makeElement('div','','agent-event');
    if(record.status==='success'){
      row.append(makeElement('span','✓','agent-event-icon'),makeElement('strong',record.title+' · 已归档'),makeElement('small',`${record.portal} · ${record.data.path} · ${record.bytes.toLocaleString()} 字节 · SHA-256 ${record.sha256}`));
    }else{
      row.append(makeElement('span','!','agent-event-icon'),makeElement('strong',record.title+' · 下载失败'),makeElement('small',record.message||'下载失败'));
    }
    card.append(row);
  }
  if(result.status==='cancelled'||!result.candidates?.length)return card;
  const list=makeElement('div','','agent-candidates');
  for(const candidate of result.candidates){
    const checked=selectedIds.includes(candidate.id);
    if(!awaiting&&!checked)continue;
    const row=makeElement('label','','agent-candidate');
    const input=document.createElement('input');input.type='checkbox';input.value=candidate.id;
    input.checked=checked;input.disabled=agentBusy||!awaiting;input.dataset.agentCandidate='';
    const sourceDetails=[
      candidate.portal, candidate.description, `${candidate.resolution} · ${candidate.format}`,
      `时间信息 ${candidate.period}`, candidate.product_id,
    ];
    if(candidate.url)sourceDetails.push(candidate.url);
    if(candidate.bbox?.length===4)sourceDetails.push(`${candidate.id.startsWith('usgs:')?'请求范围':'瓦片覆盖'} ${candidate.bbox.map(value=>Number(value.toFixed(6))).join('，')}`);
    row.append(input,makeLiteral('strong',candidate.title),makeLiteral('small',sourceDetails.join('\n')));
    list.append(row);
  }
  card.append(list);
  if(awaiting){
    const actions=makeElement('div','','agent-plan-actions');
    const confirm=makeElement('button','确认所选候选','primary-button');
    confirm.type='button';confirm.dataset.agentAction='confirm-candidates';confirm.disabled=agentBusy||selectedIds.length<(result.kind==='attribute'?2:1);
    const cancel=makeElement('button','取消检索','secondary-button');
    cancel.type='button';cancel.dataset.agentAction='cancel-candidates';cancel.disabled=agentBusy;
    actions.append(confirm,cancel);card.append(actions);
    card.append(makeElement('p','也可以补充地区或年份，重新检索。','parameter-tip'));
  }
  if(discovery.isCurrent!==false&&result.status==='download_partial'&&(result.downloads||[]).some(record=>record.status==='error')){
    const retry=makeElement('button','重试失败的数据下载','secondary-button');
    retry.type='button';retry.dataset.agentAction='retry-download';retry.disabled=agentBusy||discovery.remoteOperationActive;
    const actions=makeElement('div','','agent-plan-actions');actions.append(retry);card.append(actions);
  }
  if(result.status==='downloaded'){
    const message=result.analysis_status==='interrupted'
      ?'已完成下载、元数据归档和数据校验，请确认分析计划。'
      :result.analysis_status==='completed'
        ?'下载、预处理、分析和报告均已完成，可在“结果与报告”中查看。'
        :'已完成下载和文件校验，数据已登记到左侧项目数据。';
    card.append(makeElement('p',message,'parameter-tip'));
  }
  if(['preprocess_failed','needs_more_data','plan_failed'].includes(result.analysis_status)){
    card.append(makeElement('p',result.analysis_message||'下载后未能进入分析阶段。','parameter-tip'));
    if(discovery.isCurrent&&['preprocess_failed','plan_failed'].includes(result.analysis_status)){
      const retry=makeElement('button',result.analysis_status==='plan_failed'?'重试生成分析计划':'重试预处理','secondary-button');
      retry.type='button';retry.dataset.agentAction='retry-analysis';
      retry.disabled=agentBusy||taskRunning||state.agentDiscovery.remoteOperationActive;
      const actions=makeElement('div','','agent-plan-actions');actions.append(retry);card.append(actions);
    }
  }
  return card;
}
function activateDownloadedAnalysis(result){
  if(result?.analysis_status!=='interrupted'||!result.analysis_task)return;
  const existingTask=state.tasks.find(item=>item.id===result.analysis_task.id);
  const task=normalizeTask({
    ...existingTask,
    ...result.analysis_task,
    stage:4, chat:existingTask?.chat||[],
    folder:result.analysis_task.folder||activeTask()?.folder||'',
    agentDiscovery:state.agentDiscovery,
    agentThreadId:result.analysis_thread_id||'',
    agentAwaitingConfirmation:result.analysis_status==='interrupted',
    agentPlan:result.analysis_plan||null,agentSpatialOverride:null,
    agentPlanId:result.analysis_plan?crypto.randomUUID():'',
  });
  if(task.kind==='raster')task.chat.push(['assistant','数据已下载并完成栅格对齐。',{type:'events',events:[
    {title:'下载与元数据归档',detail:'数据已登记到项目/data/rasters',status:'complete'},
    {title:'栅格对齐与校验',detail:'已生成对齐后的项目数据',status:'complete'},
  ]}]);
  if(result.analysis_status==='interrupted'){
    task.chat.push(['assistant',result.analysis_plan?.summary||'已生成分析计划，请确认后运行。',{
      type:'plan',plan:result.analysis_plan,planId:task.agentPlanId,
    }]);
  }else if(result.analysis_message){
    task.chat.push(['assistant',result.analysis_message]);
  }
  const existing=state.tasks.findIndex(item=>item.id===task.id);
  if(existing>=0)state.tasks[existing]=task;else state.tasks.push(task);
  for(const item of result.preprocess?.data||[]){
    const index=state.data.findIndex(source=>source.id===item.id);
    if(index>=0)state.data[index]=item;else state.data.push(item);
  }
  if(result.preprocess&&!state.preprocessHistory.some(record=>record.outputs?.[0]?.id===result.preprocess.data?.[0]?.id)){
    state.preprocessHistory.unshift({
      id:'agent-preprocess-'+Date.now(),tool:'栅格对齐',
      inputNames:(result.data||[]).map(item=>item.name),
      outputNames:(result.preprocess.data||[]).map(item=>item.name),
      outputs:(result.preprocess.data||[]).map(({id,name,path,format})=>({id,name,path,format})),
      createdAt:new Date().toISOString(),status:'complete',
      message:result.preprocess.message||'栅格预处理完成。',message_en:result.preprocess.message_en||'',
      details:result.preprocess.details||{},
    });
  }
  state.activeTaskId=task.id;
  renderAll();
}
async function submitDiscovery(action,request=''){
  const discovery=state.agentDiscovery;
  const task=activeTask();
  const previous=discovery.result;
  const canConfirm=action==='confirm_candidates'&&previous?.status==='interrupted';
  const canCancel=action==='cancel_candidates'&&previous?.status==='interrupted';
  const canRetry=action==='retry_download'&&previous?.status==='download_partial';
  const canRetryCandidates=action==='retry_candidates'&&previous?.status==='download_partial';
  const retryAnalysis=action==='retry_analysis'&&previous?.status==='downloaded'&&['plan_failed','preprocess_failed'].includes(previous.analysis_status);
  if(!task){setStatus('请先新建或选择一个项目任务，再开始智能体工作流。');return;}
  if(!['attribute','raster'].includes(task.kind)){setStatus('请选择属性或栅格交叉验证任务。');return;}
  if(discovery.remoteOperationActive){setStatus('上一次下载仍在后台结束，请先点击“取消当前操作”并等待确认。');return;}
  if(agentBusy||taskRunning||(action!=='discover'&&!canConfirm&&!canCancel&&!canRetry&&!canRetryCandidates&&!retryAnalysis))return;
  discovery.chat=task.chat;
  agentBusy=true;discoveryBusy=true;
  discoveryCancelRequested=false;
  discovery.phase=retryAnalysis?'analysis':action==='discover'?'search':canRetry||canRetryCandidates?'retry':canCancel?'cancel':'download';
  const downloading=canConfirm||canRetry||canRetryCandidates;
  const progressId=downloading?crypto.randomUUID():'';
  if(downloading){
    discovery.progressId=progressId;
    const selected=previous?.candidates?.filter(candidate=>discovery.selectedIds.includes(candidate.id))||[];
    discovery.progress={progressId,status:'starting',items:selected.map(candidate=>({
      candidateId:candidate.id,title:candidate.title,portal:candidate.portal,status:'queued',
      transferredBytes:0,totalBytes:0,percent:null,message:'等待下载',
    }))};
  }else if(action==='discover'){
    discovery.progressId='';discovery.progress=null;
  }
  if(request){
    task.chat.push(['user',request]);
    $('#agent-input').value='';
  }
  const send=$('#agent-compose button[type="submit"]');
  send.disabled=true;updateAgent();
  if(downloading&&task.kind==='raster')startDownloadProgressPolling(progressId);
  try{
    await saveProjectState();
    if(discoveryCancelRequested)return;
    const threadId=action==='discover'&&['cancelled','confirmed','downloaded','download_partial'].includes(previous?.status)?'':previous?.threadId;
    const rpcAction=canRetryCandidates?'retry_download':action;
    discovery.remoteOperationActive=true;
    updateAgent();
    const projectTask=task.kind==='attribute'?serializeAttributeAgentInputs(task)
      :{id:task.id,name:task.name,kind:task.kind,folder:task.folder,selected:[...task.selected],outputs:[...task.outputs],bandwidth:task.bandwidth};
    const result=await desktopRequest('agent',{action:rpcAction,kind:task.kind,request,threadId,selectedIds:discovery.selectedIds,analysisRequest:request,progressId,projectTask,
      ...(retryAnalysis?{downloadResult:previous}:{})},900000);
    discovery.remoteOperationActive=false;
    discovery.result=result;
    if(downloading){
      const liveItems=discovery.progress?.items||[];
      discovery.progress={
        progressId,status:result.status==='downloaded'?'complete':'partial',
        items:(result.downloads||[]).map((record,index)=>({
          candidateId:record.candidate_id,title:record.title,portal:record.portal,
          status:record.status==='success'?'complete':'error',
          transferredBytes:liveItems[index]?.transferredBytes||record.transferred_bytes||record.bytes||0,
          totalBytes:liveItems[index]?.totalBytes||record.file_metadata?.raw_asset_bytes||record.transferred_bytes||record.bytes||0,
          percent:record.status==='success'?100:null,
          message:record.status==='success'?(task.kind==='attribute'?'CSV 已校验并归档':'下载并通过 GeoTIFF 校验'):record.message||'下载失败',
        })),
      };
    }
    discovery.selectedIds=result.status==='interrupted'
      ? result.candidates.filter(candidate=>result.candidates.filter(other=>other.portal===candidate.portal).length===1).map(candidate=>candidate.id)
      : result.selectedIds||discovery.selectedIds;
    const feedback={
      interrupted:`找到 ${result.candidates.length} 个候选。请选择需要的候选并确认。`,
      needs_input:result.query.question,
      no_results:'未找到完成比较所需的候选。可根据下面的提示重新检索。',
      downloaded:`已下载并归档 ${(result.downloads||[]).length} 个数据集。项目左侧数据目录已刷新，尚未运行分析算法。`,
      download_partial:`已归档 ${(result.downloads||[]).filter(item=>item.status==='success').length} 个数据集；部分下载失败，可重试失败项。详情见下方卡片。`,
      cancelled:'已取消本次检索。可以发送新的检索需求。',
    };
    const message=result.analysis_status==='plan_failed'?'数据已归档，分析计划生成失败。'
      :retryAnalysis&&result.analysis_status==='interrupted'?'分析计划已生成，请确认后运行。':feedback[result.status];
    task.chat.push(['assistant',message,{type:'discovery',result,selectedIds:result.selectedIds||[]}]);
    if(result.analysis_status==='plan_failed')setStatus('分析计划生成失败，可在对话中重试。');
    if(result.analysis_status==='preprocess_failed')setStatus('预处理失败，可在对话中重试。');
    for(const item of [...(result.data||[]),...(result.preprocess?.data||[])]){
      const existing=state.data.findIndex(source=>source.id===item.id);
      if(existing>=0)state.data[existing]=item;else state.data.push(item);
    }
    renderExplorer();renderVisualSources();renderHistory();renderOutputs();
    if(result.analysis_task)activateDownloadedAnalysis(result);
    forceAgentScroll=true;
    await saveProjectState();
  }catch(error){
    if(retryAnalysis){
      discovery.remoteOperationActive=false;
      task.chat.push(['assistant',discoveryCancelRequested?'已取消本次重试，已归档的数据可继续使用。':'重试未完成。'+error.message]);
      forceAgentScroll=true;
      scheduleSave();
      return;
    }
    if(downloading&&/操作超时|timed out/i.test(error.message||'')){
      try{
        const cancellation=await desktopRequest('cancel',{},15000);
        discovery.remoteOperationActive=!cancellation?.cancelled;
      }catch{discovery.remoteOperationActive=true;}
    }else discovery.remoteOperationActive=downloading&&/已有任务正在运行|仍有任务/.test(error.message||'');
    if(discoveryCancelRequested){
      try{
        const loaded=await desktopRequest('init',{},15000);
        if(loaded.project?.data){
          state.data.splice(0,state.data.length,...loaded.project.data);



        }
      }catch{}
      if(previous){
        const cleared=previous.status==='download_partial'&&!discoveryBusy;
        discovery.result={...previous,status:cleared?'cancelled':'download_partial'};
        if(discovery.progress){
          discovery.progress={...discovery.progress,status:'cancelled',items:discovery.progress.items.map(item=>
            ['downloading','queued'].includes(item.status)?{...item,status:'cancelled',message:'下载已取消'}:item
          )};
        }
        task.chat.push(['assistant',cleared
          ?'失败下载状态已清理。现在可以重新发起检索、重试下载或新建任务。'
          :'下载操作已取消。已完成并归档的文件会保留，未完成文件会清理。']);
      }
      forceAgentScroll=true;
    }else{
      const base=discovery.result||previous||{};
      const progressRecords=(discovery.progress?.items||[]).map(progress=>({
        candidate_id:progress.candidateId,title:progress.title,portal:progress.portal,
        status:'error',message:progress.message,
        bytes:progress.transferredBytes||0,transferred_bytes:progress.transferredBytes||0,
      }));
      const failed={...base,kind:task.kind,status:downloading?'download_partial':'search_failed',selectedIds:discovery.selectedIds,
        downloads:base.downloads?.length?base.downloads:progressRecords};
      discovery.result=failed;
      if(discovery.progress)discovery.progress={...discovery.progress,status:'partial'};
      const message=discovery.remoteOperationActive
        ?'下载请求超时，后台任务仍未确认退出。请点击“取消当前操作”，确认停止后再重试。'
         :`${downloading?'下载没有完成。':'检索没有完成。'}${error.message||''}`;
      task.chat.push(['assistant',message,{type:'discovery',result:failed,selectedIds:discovery.selectedIds}]);
      setStatus(error.message);
      scheduleSave();
    }
    forceAgentScroll=true;
  }finally{
    clearTimeout(downloadProgressTimer);
    discoveryBusy=false;agentBusy=false;discoveryCancelRequested=false;send.disabled=false;updateAgent();
  }
}
async function cancelDiscoveryOperation(){
  const discovery=state.agentDiscovery;
  const recoverableDownload=discovery.result?.status==='download_partial'||Boolean(discovery.remoteOperationActive);
  if((!agentBusy&&!taskRunning&&!recoverableDownload&&!discovery.remoteOperationActive)||discoveryCancelRequested||agentCancelRequested||discoveryCleanupBusy)return;
  const cancellingDiscovery=discoveryBusy||(!agentBusy&&!taskRunning);
  const cleanupOnly=recoverableDownload&&!discoveryBusy&&!taskRunning;
  const operationAlreadyFinished=!discoveryBusy&&!taskRunning;
  if(cleanupOnly)discoveryCleanupBusy=true;
  if(cancellingDiscovery)discoveryCancelRequested=true;
  else agentCancelRequested=true;
  updateAgent();
  if(cleanupOnly&&!discovery.remoteOperationActive){
    discovery.result={...discovery.result,status:'cancelled'};
    if(discovery.progress)discovery.progress={...discovery.progress,status:'cancelled'};
    activeTask()?.chat.push(['assistant','失败下载记录已清理。已完成并归档的数据会保留。']);
    forceAgentScroll=true;
    try{await saveProjectState();}
    catch(error){setStatus(error.message);}
    finally{discoveryCleanupBusy=false;discoveryCancelRequested=false;updateAgent();}
    return;
  }
  try{
    const response=await desktopRequest('cancel',{},15000);
    if(!response?.cancelled)throw new Error(`后台仍有 ${response?.remaining||'未确认数量'} 个操作运行中，请稍后再次取消。`);
    if(cancellingDiscovery)discovery.remoteOperationActive=false;
    if(cleanupOnly){
      const loaded=await desktopRequest('init',{},15000);
      if(loaded.project?.data){
        state.data.splice(0,state.data.length,...loaded.project.data);



      }
      discovery.result={...state.agentDiscovery.result,status:'cancelled'};
      activeTask()?.chat.push(['assistant','失败下载任务已清理，工作区可以继续使用。可以重新检索或新建任务。']);
      forceAgentScroll=true;
      await saveProjectState();
      discoveryCancelRequested=false;
      updateAgent();
    }
  }catch(error){
    if(operationAlreadyFinished||cancellingDiscovery)discoveryCancelRequested=false;
    if(!cancellingDiscovery)agentCancelRequested=false;
    if(cancellingDiscovery)activeTask()?.chat.push(['assistant','未能确认下载任务已取消，请稍后重试。已完成并归档的数据会保留。']);
    else if(agentBusy)activeTask()?.chat.push(['assistant','未能确认算法进程已取消，请稍后重试。']);
    setStatus(error.message);
    forceAgentScroll=true;
    updateAgent();
  }finally{
    if(cleanupOnly){discoveryCleanupBusy=false;discoveryCancelRequested=false;updateAgent();}
  }
}
function attributeLocalIntent(item,text,recent,discoveryStatus){
  if(item.kind!=='attribute')return {local:false,followupMap:false};
  const names=taskDataSources('attribute').map(source=>source.name.toLowerCase());
  const named=value=>names.some(name=>value.toLowerCase().includes(name));
  const map=value=>/地图|可视化|map\s+layer|on\s+the\s+map/i.test(value);
  const localReference=/已导入|本地|(?:当前)?项目(?:里|内|中|任务)|当前任务|现有(?:数据|文件)|这两(?:份|张|个)/;
  const explicitSearch=/检索|搜索|搜集|查找|寻找|找.*(?:表|数据)|获取|下载|\bsearch\b|\bdownload\b/i.test(text);
  const boundary=/边界|行政区划/.test(text)&&!/公开.*(?:表|数据)/.test(text);
  if(explicitSearch&&!boundary&&!named(text))return {local:localReference.test(text),followupMap:false};
  const previous=recent.at(-1)||'', before=recent.at(-2)||'';
  const activeLocalMap=Boolean(item.agentPlan?.map_only||item.agentMapFollowup||
    ((map(previous)||map(before))&&(named(previous)||named(before)||localReference.test(previous)||localReference.test(before))));
  const selected=item.dataIds.length===2&&item.dataIds.every(id=>Boolean(getData(id)));
  const continuing=activeLocalMap&&(map(text)||named(text)||/^(?:就|用|按|选|是|对|这两|把)/.test(text));
  const mapLocal=map(text)&&(selected||named(text)||localReference.test(text)||
    !['interrupted','needs_input'].includes(discoveryStatus));
  return {local:named(text)||localReference.test(text)||mapLocal||continuing||(boundary&&(selected||activeLocalMap)),
    followupMap:!map(text)&&continuing};
}
function renderAgentPlanCard(item,plan,planId){
  const card=makeElement('section','','agent-plan-card');
  card.append(makeElement('h3',plan.map_only?'待确认的地图计划':'待确认的分析计划'));
  const dataNames=(plan.data_ids||[]).map(id=>getData(id)?.name||id).join('、')||'未选择';
  const metrics=(plan.selected_metrics||[]).map(key=>metricLabel(item.kind,key)).join('、')||'无';
  const outputs=(plan.outputs||[]).map(key=>key==='scatter'?'散点图':key==='difference'?'差值 GeoTIFF':key).join('、')||'无';
  const pairs=(plan.comparison_pairs||[]).map(pair=>pair.names.join(' ↔ ')).join('；');
  const rows=item.kind==='attribute'?[['参考与比较数据',dataNames],['数值字段',(plan.fields||[]).join('、')],['配对键',(plan.join_keys||[]).join('、')||'同表记录'],['配对概况',`${plan.matched} 条匹配 · ${plan.valid} 条有效`],['指标',metrics],['输出',outputs]]:[['数据',dataNames],['两两比较',pairs||'由算法按所选数据自动生成'],['指标',metrics],['输出',outputs],['局部窗口',`${plan.window_size||5} × ${plan.window_size||5} 像元`],['沿用参数',`${item.fields.join('、')||'波段 1'} · ${item.bandwidth.resampling||'bilinear'} 重采样 · ${item.bandwidth.backend||'Python / NumPy'}`]];
  if(plan.map_only)rows.splice(0,rows.length,['源数据',dataNames],['输出','每份数据各自的项目地图图层']);
  if(plan.spatial?.layers){
    rows.push(['地图图层',`分别准备 ${plan.spatial.layers.length} 个项目图层`]);
    plan.spatial.layers.forEach((layer,index)=>rows.push(['图层 '+(index+1),layer.name+' · '+layer.description]));
  }else if(plan.spatial)rows.push(['地图边界来源',plan.spatial.description]);
  if(plan.gwr_note)rows.push(['GWR',plan.gwr_note]);
  if(plan.uses_gwr){
    rows.push(['GWR','计算所选地理加权回归指标']);
    const bw=plan.bandwidth||{}, strategy=bw.strategy||'自动选择', neighborhood=bw.neighborhood||'自适应邻居数';
    const detail=strategy==='指定单值'?' · '+bw.single:strategy==='搜索区间'?' · '+bw.min+'–'+bw.max+'，步长 '+bw.step:'';
    rows.push(['回归方向',plan.fields[0]+'（Y） ~ '+plan.fields[1]+'（X）'],
      ['GWR 带宽',neighborhood+' · '+strategy+detail],['GWR 投影',bw.crs||'按有效样本范围自动选择']);
  }
  const details=document.createElement('dl');
  for(const [label,value] of rows){details.append(makeElement('dt',label),makeElement('dd',value));}
  if(plan.note)card.append(makeElement('p',plan.note,'parameter-tip'));
  card.append(details,makeElement('p',plan.map_only?'确认后把图层加入左侧项目数据。':
    '确认后调用 SAME 分析算法；AI 解读将基于真实计算结果生成，并在报告中标注仅供参考。可直接在下方补充或修改要求，智能体会重新规划。','parameter-tip'));
  const isCurrentPlan=planId?planId===item.agentPlanId:item.chat.at(-1)?.[2]?.plan===plan;
  if(item.agentAwaitingConfirmation&&isCurrentPlan){
    for(const layer of plan.spatial?.layers||[]){
      if(layer.table_fields)card.append(renderAgentBoundaryOptions(item,layer));
    }
    const actions=makeElement('div','','agent-plan-actions');
    const confirm=makeElement('button',agentBusy?'正在运行…':plan.map_only?'确认并生成图层':'确认并运行','primary-button');confirm.type='button';confirm.dataset.agentAction='confirm';confirm.disabled=agentBusy;
    const cancel=makeElement('button','取消计划','secondary-button');cancel.type='button';cancel.dataset.agentAction='cancel';cancel.disabled=agentBusy;
    actions.append(confirm,cancel);card.append(actions);
  }
  return card;
}
function renderAgentBoundaryOptions(item,spatial){
  const options=makeElement('details','','agent-boundary-options');
  options.open=spatial.mode==='manual';
  options.append(makeLiteral('summary','边界设置 · '+spatial.name));
  const saved=item.agentSpatialOverride?.[spatial.source_id]||spatial;
  const suffix='-'+spatial.source_id;
  const mode=processSelect(options,'边界来源','agent-boundary-mode'+suffix,
    [['请选择来源','manual'],['项目边界','project'],['DataV 行政区划边界','datav']],saved.mode);
  const table=processSelect(options,'属性连接字段','agent-boundary-table'+suffix,
    [['请选择字段',''],...spatial.table_fields.map(field=>[field,field])],saved.table_key);
  const projectOptions=makeElement('div');options.append(projectOptions);
  const boundary=processSelect(projectOptions,'项目边界','agent-boundary-source'+suffix,
    [['请选择图层',''],...spatial.boundaries.map(layer=>[layer.name,layer.id])],saved.boundary_id);
  const key=processSelect(projectOptions,'边界连接字段','agent-boundary-key'+suffix,[],'');
  function fillFields(value){
    const selected=spatial.boundaries.find(layer=>layer.id===boundary.value);
    key.replaceChildren(new Option('请选择字段',''),...(selected?.fields||[]).map(field=>new Option(field,field)));
    key.value=value||'';
  }
  function update(){
    projectOptions.hidden=mode.value!=='project';
    item.agentSpatialOverride??={};
    item.agentSpatialOverride[spatial.source_id]={mode:mode.value,table_key:table.value,boundary_id:boundary.value,boundary_key:key.value};
  }
  fillFields(saved.boundary_key);
  projectOptions.hidden=mode.value!=='project';
  boundary.onchange=()=>{fillFields('');update();};
  mode.onchange=table.onchange=key.onchange=update;
  return options;
}
function renderAgentEvents(events){
  const list=makeElement('div','','agent-event-list');
  for(const event of events||[]){
    const icon=event.status==='running'?'…':event.status==='error'?'!':event.status==='warning'?'·':'✓';
    const row=makeElement('div','','agent-event');row.append(makeElement('span',icon,'agent-event-icon'),makeElement('strong',event.title),makeElement('small',event.detail));list.append(row);
  }
  return list;
}
function renderAgentResult(run){
  const card=makeElement('div','','agent-result-card');
  card.append(makeElement('strong','交叉验证已完成 · 结果已归档'));
  card.append(makeElement('small',`${run.taskName||'当前任务'} · ${run.id}`));
  const button=makeElement('button','打开本次结果与报告');button.type='button';button.dataset.agentRunId=run.id;card.append(button);
  return card;
}
async function confirmAgentPlan(){
  const item=activeTask();if(!item||agentBusy||!item.agentAwaitingConfirmation)return;
  agentBusy=true;taskRunning=true;
  const algorithm=item.kind==='attribute'?'SAME 属性算法':'SAME 栅格算法';
  const mapOnly=Boolean(item.agentPlan?.map_only);
  const showMap=Boolean(item.agentPlan?.map_requested);
  const preparesMap=Boolean(item.agentPlan?.spatial);
  const progressMessage=['assistant',preparesMap?'已收到确认，正在准备地图图层。':`已收到确认，正在调用 ${algorithm}。`,
    {type:'events',events:[{title:preparesMap?'准备空间图层':'调用 '+algorithm,detail:preparesMap?'校验并连接空间单元':'正在计算并归档结果',status:'running'}]}];
  item.chat.push(progressMessage);
  updateAgent();updateTaskValidation();
  try{
    const response=await desktopRequest('agent',{action:'confirm',kind:item.kind,threadId:item.agentThreadId,spatialOverride:item.agentSpatialOverride},7200000);
    item.agentAwaitingConfirmation=false;
    const spatial=response.spatial;
    const layerIds=(spatial?.layer_ids||(spatial?.layer_id?[spatial.layer_id]:[]));
    if(spatial?.data?.length){
      for(const layer of spatial.data){
        const index=state.data.findIndex(source=>source.id===layer.id);
        if(index<0)state.data.push(layer);else state.data[index]=layer;
      }
      renderExplorer();renderVisualSources();
    }
    if(response.run){
      if(spatial?.error)item.chat.push(['assistant','部分或全部图层未能生成，分析已完成。'+spatial.error]);
      if(state.agentDiscovery?.result?.analysis_task){
        state.agentDiscovery.result.analysis_status='completed';
        state.agentDiscovery.result.analysis_run=response.run;
      }
      item.agentPlan=null;item.agentPlanId='';if(!state.runs.some(run=>run.id===response.run.id))state.runs.push(response.run);item.lastRun=response.run.id;item.stage=6;state.activeReportId=response.run.id;
      progressMessage[2].events=[
        ...(preparesMap?[{title:'准备空间图层',detail:spatial?.error||'空间图层已归档',status:spatial?.error?'warning':'complete'}]:[]),
        {title:'调用 '+algorithm,detail:'计算完成，结果已归档',status:'complete'},
        {title:'生成 AI 结果解读',detail:response.run.result?.ai_interpretation?.status==='success'?'已基于真实指标生成':'未生成 AI 解读，基础报告仍可用',status:response.run.result?.ai_interpretation?.status==='success'?'complete':'warning'}
      ];
      for(const id of layerIds)item.chat.push(['assistant','地图图层已在项目数据中就绪。',{type:'layer',dataId:id}]);
      item.chat.push(['assistant','分析与报告已完成。',{type:'result',run:{id:response.run.id,taskName:response.run.taskName}}]);
      await saveProjectState();renderExplorer();renderHistory();renderOutputs();
      openDocument('run',response.run.id,{runId:response.run.id});
      if(showMap&&getData(layerIds[0]))openAgentLayer(layerIds[0],layerIds);
    }else if(mapOnly&&response.status==='completed'&&layerIds.length){
      item.agentPlan=null;item.agentPlanId='';item.agentSpatialOverride=null;item.agentThreadId='';item.agentMapFollowup=false;
      if(state.agentDiscovery?.result?.analysis_task?.id===item.id)state.agentDiscovery.result.analysis_status='completed';
      progressMessage[2].events=layerIds.map(id=>({title:'地图图层已就绪',detail:getData(id)?.name||id,status:'complete'}));
      for(const id of layerIds)item.chat.push(['assistant','可以单独打开该图层。',{type:'layer',dataId:id}]);
      openAgentLayer(layerIds[0],layerIds);
      await saveProjectState();
    }else if(response.status==='cancelled'){
      item.agentAwaitingConfirmation=false;item.agentPlan=null;item.agentPlanId='';item.agentThreadId='';
      item.chat.push(['assistant',response.message||'分析计划已取消，算法未运行。']);
    }else{
      item.agentAwaitingConfirmation=true;
      progressMessage[2].events=[{title:spatial?.blocked?'空间输入待补充':'分析未完成',
        detail:spatial?.error||response.error||'分析计划已保留',status:'warning'}];
      item.chat.push(['assistant',response.error||'算法没有返回运行结果，分析计划已保留。可以重试，或取消后重新开始。']);
    }
    updateAgent();scheduleSave();
  }catch(error){
    if(agentCancelRequested){
      if(progressMessage?.[2]?.type==='events')progressMessage[2].events=[{title:'本次算法运行已取消',detail:'确认计划仍保留，可以重新运行或创建新任务。',status:'warning'}];
      item.agentAwaitingConfirmation=true;
      item.chat.push(['assistant','本次算法运行已取消。分析计划已保留，可以重新确认运行。']);
    }else{
      if(progressMessage?.[2]?.type==='events')progressMessage[2].events=[{title:'分析算法执行失败',detail:error.message,status:'error'}];
      item.agentAwaitingConfirmation=true;
      item.chat.push(['assistant','执行失败：'+error.message]);
      setStatus(error.message);
    }
    forceAgentScroll=true;updateAgent();
  }finally{
    taskRunning=false;agentBusy=false;agentCancelRequested=false;updateTaskValidation();updateAgent();
  }
}
async function cancelAgentPlan(){
  const item=activeTask();if(!item||agentBusy||!item.agentAwaitingConfirmation)return;
  agentBusy=true;updateAgent();
  try{
    await desktopRequest('agent',{action:'cancel',kind:item.kind,threadId:item.agentThreadId});
    item.agentMapFollowup=false;
    if(state.agentDiscovery?.result?.analysis_thread_id===item.agentThreadId)state.agentDiscovery.result.analysis_status='cancelled';
    item.agentAwaitingConfirmation=false;item.agentPlan=null;item.agentPlanId='';item.agentThreadId='';
    item.chat.push(['assistant','已取消本次计划，尚未运行分析算法。',{type:'events',events:[{title:'计划已取消',detail:'未启动算法',status:'complete'}]}]);
    await saveProjectState();updateAgent();
  }catch(error){item.chat.push(['assistant','取消计划失败：'+error.message]);updateAgent();setStatus(error.message);}
  finally{agentBusy=false;updateAgent();}
}
function renderSettings(){
  $$('[data-theme-choice]').forEach(button=>button.classList.toggle('selected',button.dataset.themeChoice===state.theme));
  const summary=$('#settings-project-summary');
  if(state.projectLocation)summary.replaceChildren(makeElement('span',state.language==='en'?'Project: ':'项目：'),makeLiteral('span',state.project+' · '+state.projectLocation));
  else summary.textContent='请先新建或打开项目。';
}
function renderAll(){renderExplorer();renderTask();renderProcess();renderVisualSources();renderBandwidthGifs();renderHistory();renderOutputs();renderReport();renderSettings();renderManual();updateAgent();renderTabs();resizeSides();}
function openProjectDialog(){if(taskRunning||agentBusy){setStatus('任务运行时不能切换项目');return;}$('#project-input').value='';const current=state.projectLocation;$('#project-location').value=current?current.replace(/[\\/][^\\/]+[\\/]?$/,''):'';$('#project-dialog').showModal();}
async function browseProjectLocation(){
  const button=$('#browse-project-location');button.disabled=true;
  try{const result=await desktopRequest('selectProjectLocation',{location:$('#project-location').value.trim()});if(result?.path){$('#project-location').value=result.path;$('#project-location').dispatchEvent(new Event('input',{bubbles:true}));}}
  catch(error){setStatus(error.message);}
  finally{button.disabled=false;}
}
async function createProject(name,location){
  try{const parent=location.trim();if(!parent){setStatus('请先选择项目保存位置。');$('#project-location').focus();return;}await saveProjectState();const project=await desktopRequest('createProject',{name,location:parent});if(!project)return;loadProjectState(project);$('#project-dialog').close();setStatus('项目已创建并保存');}catch(error){setStatus(error.message);}
}
async function openProject(){
  if(taskRunning||agentBusy){setStatus('任务运行时不能切换项目');return;}
  try{await saveProjectState();const project=await desktopRequest('openProject');if(project){loadProjectState(project);await ensureProjectTaskFolders();}}catch(error){setStatus(error.message);}
}
function loadProjectState(project){
  state.map={visibleIds:new Set(),scale:1,offsetX:0,offsetY:0,dragStart:null,request:(state.map.request||0)+1,styles:new Map(),openTables:new Set(),previewKey:'',preview:null,error:''};
  state.visual={kind:'raster',a:'',b:'',position:50,tab:'swipe',bandwidthId:'',request:(state.visual.request||0)+1,ready:false};
  state.project=project.project;state.projectLocation=project.projectLocation;state.data.splice(0,state.data.length,...project.data);
  state.tasks=(project.tasks||[]).map(normalizeTask);state.runs=project.runs||[];state.bandwidthGifs=Array.isArray(project.bandwidthGifs)?project.bandwidthGifs:[];
  state.preprocessHistory=Array.isArray(project.preprocessHistory)?project.preprocessHistory:[];
  state.activeTaskId=project.activeTaskId||state.tasks[0]?.id||'';
  const current=state.tasks.find(task=>task.id===state.activeTaskId);
  const savedDiscovery=current?.agentDiscovery||project.agentDiscovery||{};
  state.agentDiscovery={...emptyAgentDiscovery(),...savedDiscovery};
  if(current){
    const legacyChat=Array.isArray(savedDiscovery.chat)?savedDiscovery.chat:[];
    current.chat=mergeChatHistories(legacyChat,current.chat);
    current.agentDiscovery=state.agentDiscovery;
    state.agentDiscovery.chat=current.chat;
  }
  state.currentDataId=project.currentDataId||'';state.activeReportId=project.activeReportId||'';
  documents=[definitions.overview];activeDocument=definitions.overview;state.activeDoc='overview';activateDocument(activeDocument);renderAll();setStatus('项目已加载');
}
async function ensureProjectTaskFolders(){
  let changed=false;
  for(const task of state.tasks){
    if(task.folder)continue;
    const created=await desktopRequest('createTaskFolder',{id:task.id,name:task.name,kind:task.kind});
    task.folder=created.folder;changed=true;
  }
  if(changed)await saveProjectState();
}
function serializeTask(item){
  const agentDiscovery=item.agentDiscovery?{...item.agentDiscovery}:null;
  if(agentDiscovery)delete agentDiscovery.chat;
  return {...item,agentDiscovery,selected:[...item.selected],outputs:[...item.outputs]};
}
function serializeAttributeAgentInputs({id,name,kind,folder,dataIds,fields,joinKeys,coordinates}){
  return {id,name,kind,folder,dataIds,fields,joinKeys,coordinates};
}
let saveTimer=0;
let saveQueue=Promise.resolve();
function saveProjectState(){
  clearTimeout(saveTimer);if(!state.projectLocation)return Promise.resolve();
  const current=activeTask();if(current)current.agentDiscovery=state.agentDiscovery;
  const payload={tasks:state.tasks.map(serializeTask),runs:state.runs,bandwidthGifs:state.bandwidthGifs,preprocessHistory:state.preprocessHistory,activeTaskId:state.activeTaskId,currentDataId:state.currentDataId,activeReportId:state.activeReportId};
  saveQueue=saveQueue.catch(()=>{}).then(()=>desktopRequest('save',payload));return saveQueue;
}
function scheduleSave(){clearTimeout(saveTimer);if(state.projectLocation&&!taskRunning&&!agentBusy)saveTimer=setTimeout(()=>saveProjectState().catch(error=>setStatus(error.message)),400);}
function openTaskDialog(){if(agentBusy||taskRunning){setStatus('请先取消或等待当前操作结束，再新建任务。');return;}if(!state.projectLocation){setStatus('请先新建或打开项目。');return;}if(!$('#task-dialog').open)$('#task-dialog').showModal();}
async function handleImport(){
  if(!state.projectLocation){setStatus('请先新建或打开项目。');return;}
  try{
    const response=await desktopRequest('import');if(!response)return;
    for(const item of response.data){const existing=state.data.findIndex(source=>source.id===item.id);if(existing>=0)state.data[existing]=item;else state.data.push(item);}
    renderAll();await saveProjectState();
    if(response.data.length)openData(response.data[0].id);
    setStatus(response.errors.length?('已导入 '+response.data.length+' 项；部分文件失败：'+response.errors.join(' · ')):'数据已导入并按类型归档');
    return response;
  }catch(error){setStatus(error.message);}
}
function switchPanelTab(name){
  state.pane=name;$('#manual-content').hidden=name!=='manual';$('#agent-content').hidden=name!=='agent';
  $$('[data-panel-tab]').forEach(button=>button.classList.toggle('selected',button.dataset.panelTab===name));if(name==='manual')renderManual();
}
function makeMapPolygons(){$$('.map-polygons').forEach(root=>{root.replaceChildren();for(let i=0;i<20;i++)root.append(makeElement('span'));});}
function beginAgentWorkflowResize(event){
  if(state.agentWorkflowHidden)return;
  event.preventDefault();
  const content=$('#agent-content'),workflow=$('.agent-workflow');
  const startY=event.clientY,startHeight=workflow.getBoundingClientRect().height;
  const pointerId=event.pointerId;
  document.body.classList.add('body-row-resizing');
  $('#agent-workflow-resize').setPointerCapture(pointerId);
  const move=moveEvent=>{
    if(moveEvent.pointerId!==pointerId)return;
    const available=Math.max(1,content.clientHeight);
    agentWorkflowShare=Math.max(20,Math.min(70,(startHeight+moveEvent.clientY-startY)/available*100));
    content.style.setProperty('--agent-workflow-share',agentWorkflowShare+'%');
  };
  const end=endEvent=>{
    if(endEvent.pointerId!==pointerId)return;
    window.removeEventListener('pointermove',move);
    window.removeEventListener('pointerup',end);
    window.removeEventListener('pointercancel',end);
    document.body.classList.remove('body-row-resizing');
    localStorage.setItem('same-agent-workflow-share',String(agentWorkflowShare));
  };
  window.addEventListener('pointermove',move);
  window.addEventListener('pointerup',end);
  window.addEventListener('pointercancel',end);
}
function bindEvents(){
  $('#caption-new-project').addEventListener('click',openProjectDialog);
  $('#caption-open-project').addEventListener('click',openProject);
  $('#project-selector').addEventListener('click',showProjectInfo);
  $('#overview-new-task').addEventListener('click',openTaskDialog);$('#overview-add-task').addEventListener('click',openTaskDialog);$('#empty-create-task').addEventListener('click',openTaskDialog);$('#new-task').addEventListener('click',openTaskDialog);$('#settings-new-project').addEventListener('click',openProjectDialog);
  $('#task-form').addEventListener('submit',async event=>{event.preventDefault();const name=$('#task-name-input').value.trim();if(name&&await createTask($('#task-kind-select').value,name))$('#task-dialog').close();});
  $('#project-form').addEventListener('submit',async event=>{event.preventDefault();const name=$('#project-input').value.trim();if(name)await createProject(name,$('#project-location').value.trim());});
  $('#browse-project-location').addEventListener('click',browseProjectLocation);
  $$('[data-close-dialog]').forEach(button=>button.addEventListener('click',()=>button.closest('dialog').close()));
  for(const selector of ['#import-files','#overview-import'])$(selector).addEventListener('click',event=>{event.preventDefault();handleImport();});
  $$('.activity-button').forEach(button=>button.addEventListener('click',()=>activateSection(button.dataset.section)));
  $('#explorer-close').addEventListener('click',()=>showExplorer(false));
  $('#panel-toggle').addEventListener('click',()=>setPanelVisible($('#right-panel').classList.contains('closed')));
  $('#panel-close').addEventListener('click',()=>setPanelVisible(false));
  $$('[data-panel-tab]').forEach(button=>button.addEventListener('click',()=>switchPanelTab(button.dataset.panelTab)));
  $('#explorer-resize').addEventListener('pointerdown',event=>beginResize(event,'explorer'));$('#panel-resize').addEventListener('pointerdown',event=>beginResize(event,'panel'));
  window.addEventListener('pointermove',moveResize);window.addEventListener('pointerup',endResize);window.addEventListener('pointercancel',endResize);
  $('#agent-workflow-resize').addEventListener('pointerdown',beginAgentWorkflowResize);
  $('#agent-workflow-resize').addEventListener('keydown',event=>{
    if(!['ArrowUp','ArrowDown'].includes(event.key)||state.agentWorkflowHidden)return;
    event.preventDefault();
    agentWorkflowShare=Math.max(20,Math.min(70,agentWorkflowShare+(event.key==='ArrowDown'?5:-5)));
    $('#agent-content').style.setProperty('--agent-workflow-share',agentWorkflowShare+'%');
    localStorage.setItem('same-agent-workflow-share',String(agentWorkflowShare));
  });
  $('#agent-workflow-toggle').addEventListener('click',()=>{
    state.agentWorkflowHidden=!state.agentWorkflowHidden;
    localStorage.setItem('same-agent-workflow-hidden',String(state.agentWorkflowHidden));
    updateAgent();
  });
  $('#agent-conversation-toggle').addEventListener('click',()=>{
    state.agentConversationHidden=!state.agentConversationHidden;
    localStorage.setItem('same-agent-conversation-hidden',String(state.agentConversationHidden));
    updateAgent();
  });
  $('#document-tabs').addEventListener('click',event=>{const button=event.target.closest('.document-tab');if(!button)return;const doc=documents[Number(button.dataset.docIndex)];if(!doc)return;if(event.target.closest('.tab-close')){closeDocument(doc);return;}activateDocument(doc);});
  $('#data-tree').addEventListener('contextmenu',event=>{const row=event.target.closest('.tree-row[data-data-id]');if(row)showDataContextMenu(event,row.dataset.dataId);});
  $('#data-context-menu').addEventListener('click',event=>{
    const action=event.target.closest('[data-data-action]');if(!action)return;
    const id=$('#data-context-menu').dataset.dataId;hideDataContextMenu();
    if(action.dataset.dataAction==='preprocess')preprocessProjectData(id);
    if(action.dataset.dataAction==='delete')deleteProjectData(id);
    if(action.dataset.dataAction==='table')openAttributeTable(id);
  });
  $('#data-table-close').addEventListener('click',()=>{
    state.map.openTables.delete(state.currentDataId);dataPreviewState.request++;renderData();
    $('.document-tab.active')?.focus({preventScroll:true});
  });
  bindAttributeDockResize();
  $('#layer-style-form').addEventListener('submit',event=>{event.preventDefault();applyLayerStyle();});
  $('#layer-style-reset').addEventListener('click',()=>applyLayerStyle(true));
  $('#layer-style-cancel').addEventListener('click',()=>$('#layer-style-dialog').close());
  $('#map-layer-list').addEventListener('click',event=>{
    const button=event.target.closest('[data-layer-style]');if(button)openLayerStyle(button.dataset.layerStyle);
  });
  $('#map-layer-list').addEventListener('contextmenu',event=>{
    const entry=event.target.closest('[data-layer-id]');if(entry)showDataContextMenu(event,entry.dataset.layerId);
  });
  document.addEventListener('click',event=>{if(!event.target.closest('#data-context-menu'))hideDataContextMenu();});
  window.addEventListener('blur',hideDataContextMenu);
  document.addEventListener('click',event=>{
    const pageButton=event.target.closest('[data-data-page]');if(pageButton){const item=getData(state.currentDataId);if(item){const offset=Math.max(0,dataPreviewState.offset+(pageButton.dataset.dataPage==='next'?dataPreviewState.pageSize:-dataPreviewState.pageSize));loadDataPreviewPage(item,offset);}return;}
    const layerButton=event.target.closest('[data-layer-open]');
    if(layerButton){
      const ids=[...$('#agent-messages').querySelectorAll('[data-layer-open]')].map(button=>button.dataset.layerOpen);
      openAgentLayer(layerButton.dataset.layerOpen,ids);return;
    }
    const dataButton=event.target.closest('[data-data-id]');if(dataButton){openData(dataButton.dataset.dataId);return;}
    const taskButton=event.target.closest('[data-task-id]');if(taskButton){openTask(taskButton.dataset.taskId);return;}
    const runButton=event.target.closest('[data-run-id]');if(runButton){state.activeReportId=runButton.dataset.runId;renderReport();openDocument('run',runButton.dataset.runId,{runId:runButton.dataset.runId});return;}
    const docButton=event.target.closest('[data-open-doc]');if(docButton){if(docButton.dataset.processTool){selectProcessTool(docButton.dataset.processTool,docButton.dataset.processCategory);renderProcess();}openDocument(docButton.dataset.openDoc,docButton.textContent.trim(),{tab:docButton.dataset.settingsTab});}
  });
  $('#visual-kind').addEventListener('change',renderVisualSources);
  $$('[data-visual-tab]').forEach(button=>button.addEventListener('click',()=>setVisualTab(button.dataset.visualTab)));
  $('#visual-import').addEventListener('click',importSwipeData);
  $('#swipe-retry').addEventListener('click',()=>{state.visual.previewKey='';drawSwipe();});
  $('#swipe-position').addEventListener('input',event=>{state.visual.position=Number(event.target.value);drawSwipe();});
  $('#swipe-reset').addEventListener('click',()=>{state.visual.position=50;$('#swipe-position').value=50;drawSwipe();});
  $('#swipe-extent').addEventListener('click',()=>{state.visual.position=50;state.visual.previewKey='';drawSwipe();});
  $('#map-layer-list').addEventListener('change',event=>{
    const checkbox=event.target.closest('[data-map-layer]');if(!checkbox)return;
    if(checkbox.checked)state.map.visibleIds.add(checkbox.dataset.mapLayer);else state.map.visibleIds.delete(checkbox.dataset.mapLayer);
    const item=getData(state.currentDataId);if(item)renderMapWorkspace(item);
  });
  const mapRetry=makeElement('button','刷新','map-tool');mapRetry.id='map-retry';mapRetry.type='button';$('#map-layer-toggle').after(mapRetry);
  mapRetry.addEventListener('click',()=>{state.map.previewKey='';const item=getData(state.currentDataId);if(item)renderMapWorkspace(item);});
  document.querySelectorAll('[data-map-zoom]').forEach(button=>button.addEventListener('click',()=>zoomMap(button.dataset.mapZoom==='in'?1.25:.8)));
  document.querySelectorAll('[data-map-fit]').forEach(button=>button.addEventListener('click',fitMap));
  $('#map-layer-toggle').addEventListener('click',()=>{
    const panel=$('#map-layer-panel');panel.hidden=!panel.hidden;
    $('#map-layer-toggle').textContent=panel.hidden?'显示图层':'隐藏图层';
  });
  for(const button of [$('#map-add-layer'),$('#map-add-first-layer')])button.addEventListener('click',()=>{
    const panel=$('#map-layer-panel');panel.hidden=false;panel.scrollIntoView({block:'nearest'});$('#map-layer-toggle').textContent='隐藏图层';
    $('#map-status').textContent='勾选项目图层即可添加到当前地图。';
  });
  const mapViewport=$('#map-viewport');
  mapViewport.addEventListener('pointerdown',event=>{
    if(event.target.closest('button'))return;
    state.map.dragStart={x:event.clientX-state.map.offsetX,y:event.clientY-state.map.offsetY};mapViewport.setPointerCapture(event.pointerId);$('#map-scene').classList.add('dragging');
  });
  mapViewport.addEventListener('pointermove',event=>{
    if(!state.map.dragStart)return;state.map.offsetX=event.clientX-state.map.dragStart.x;state.map.offsetY=event.clientY-state.map.dragStart.y;renderMapTransform();
  });
  const stopMapDrag=()=>{state.map.dragStart=null;$('#map-scene').classList.remove('dragging');};
  mapViewport.addEventListener('pointerup',stopMapDrag);mapViewport.addEventListener('pointercancel',stopMapDrag);
  mapViewport.addEventListener('wheel',event=>{event.preventDefault();zoomMap(event.deltaY<0?1.12:.89);},{passive:false});
  $('#use-data').addEventListener('click',()=>{const item=getData(state.currentDataId);if(item){$('#task-kind-select').value=item.kind;openTaskDialog();}});
  $('#run-task').addEventListener('click',runConfiguration);$('#manual-run').addEventListener('click',runConfiguration);$('#run-process').addEventListener('click',previewProcess);
  $('#export-report').addEventListener('click',()=>{const run=state.runs.find(item=>item.id===state.activeReportId);const report=run?.result?.artifacts?.report;if(report)desktopRequest('exportReport',{path:report}).catch(error=>setStatus(error.message));});
  $$('.report-tab').forEach(button=>button.addEventListener('click',()=>{$$('.report-tab').forEach(tab=>tab.classList.toggle('active',tab===button));$('#report-summary').hidden=button.dataset.reportTab!=='summary';$('#report-baseline').hidden=button.dataset.reportTab!=='baseline';$('#report-ai').hidden=button.dataset.reportTab!=='ai';}));
  $$('[data-theme-choice]').forEach(button=>button.addEventListener('click',()=>applyTheme(button.dataset.themeChoice)));
  $('#agent-cancel-operation').addEventListener('click',cancelDiscoveryOperation);
  $('#agent-messages').addEventListener('change',event=>{
    if(!event.target.matches('[data-agent-candidate]'))return;
    const card=event.target.closest('.agent-plan-card');
    state.agentDiscovery.selectedIds=[...card.querySelectorAll('[data-agent-candidate]:checked:not(:disabled)')].map(input=>input.value);
    const confirm=card.querySelector('[data-agent-action="confirm-candidates"]');
    if(confirm)confirm.disabled=state.agentDiscovery.selectedIds.length<(activeTask()?.kind==='attribute'?2:1);
  });
  $('#agent-messages').addEventListener('click',event=>{
    const button=event.target.closest('[data-agent-action]');
    if(button?.dataset.agentAction==='confirm-candidates'){submitDiscovery('confirm_candidates');return;}
    if(button?.dataset.agentAction==='cancel-candidates'){submitDiscovery('cancel_candidates');return;}
    if(button?.dataset.agentAction==='retry-download'){submitDiscovery('retry_download');return;}
    if(button?.dataset.agentAction==='retry-analysis'){submitDiscovery('retry_analysis');return;}
    if(button?.dataset.agentAction==='confirm'){confirmAgentPlan();return;}
    if(button?.dataset.agentAction==='cancel'){cancelAgentPlan();return;}
    const runButton=event.target.closest('[data-agent-run-id]');
    if(runButton){const runId=runButton.dataset.agentRunId;state.activeReportId=runId;renderReport();openDocument('run',runId,{runId});}
  });
  $('#agent-compose').addEventListener('submit',async event=>{
    event.preventDefault();
    const text=$('#agent-input').value.trim();if(!text||agentBusy)return;
    if(!state.projectLocation){setStatus('请先新建或打开项目。');return;}
    if(!activeTask()){setStatus('请先新建或选择一个项目任务，再开始智能体工作流。');return;}
    const current=activeTask();
    if(!['attribute','raster'].includes(current.kind)){setStatus('当前智能体支持属性和栅格交叉验证任务。');return;}
    if(taskRunning){setStatus('请先等待当前算法运行结束。');return;}
    const status=state.agentDiscovery?.result?.status;
    const boundaryOnly=/边界|行政区划|地图图层/.test(text)&&!/公开.*(?:表|数据)/i.test(text);
    const spatialRequest=current.kind==='attribute'&&boundaryOnly
      && ((current.dataIds.length===2&&current.dataIds.every(Boolean))||Boolean(current.agentPlan?.spatial));
    const recent=current.chat.filter(entry=>entry[0]==='user').slice(-8).map(entry=>entry[1]);
    const intent=attributeLocalIntent(current,text,recent,status);
    const explicitlySearch=!spatialRequest&&/检索|搜索|搜集|查找|找.*(?:高程|公开|栅格|数据)|获取|下载|search|download/i.test(text);
    const local=/已导入|本地|项目[里内中]/.test(text);
    const needsDiscoveryClarification=['interrupted','needs_input'].includes(status);
    if(!intent.local&&((!local&&explicitlySearch)||(!local&&needsDiscoveryClarification&&!current.agentAwaitingConfirmation)||(current.kind==='attribute'&&!current.agentAwaitingConfirmation&&!local&&!current.dataIds.every(Boolean)))){
      if(current.agentAwaitingConfirmation){setStatus('请先确认或取消当前分析计划。');return;}
      await submitDiscovery('discover',text);return;
    }
    const item=current.kind==='attribute'?current:ensureAgentRasterTask();
    if(!item)return;
    item.chat.push(['user',text]);$('#agent-input').value='';agentBusy=true;
    forceAgentScroll=true;
    const revisePlan=item.agentAwaitingConfirmation;
    if(revisePlan)item.agentAwaitingConfirmation=false;
    const send=$('#agent-compose button[type="submit"]');send.disabled=true;updateAgent();
    try{
      await saveProjectState();
      if(intent.local&&item.kind==='attribute'){
        item.agentMapFollowup=intent.followupMap||/地图|可视化/.test(text);
        if(['interrupted','needs_input'].includes(state.agentDiscovery?.result?.status))state.agentDiscovery.result=null;
      }
      const requestContext=item.kind==='attribute'?{localRequests:recent,followupMap:intent.followupMap}:{};
      const agentTask=item.kind==='attribute'?serializeAttributeAgentInputs(item):serializeTask(item);
      const response=await desktopRequest('agent',revisePlan
        ?{action:'revise',kind:item.kind,request:text,threadId:item.agentThreadId,task:agentTask,...requestContext}
        :{action:'plan',kind:item.kind,request:text,task:agentTask,...requestContext});
      item.agentThreadId=response.threadId;
      if(response.status==='interrupted'&&response.plan){
        item.agentAwaitingConfirmation=true;item.stage=4;
        item.agentPlan=response.plan;item.agentPlanId=crypto.randomUUID();item.agentSpatialOverride=null;
        item.chat.push(['assistant',response.plan.summary||'已根据当前项目数据生成分析方案，请检查后确认。',{type:'plan',plan:response.plan,planId:item.agentPlanId}]);
      }else if(response.status==='cancelled'){
        item.agentAwaitingConfirmation=false;item.agentPlan=null;item.agentPlanId='';item.agentThreadId='';
        item.chat.push(['assistant','计划已取消，尚未运行算法。你可以继续补充需求或重新描述分析目标。']);
      }else {
        item.agentPlan=null;item.agentPlanId='';
        item.chat.push(['assistant',response.error||'未生成待确认的分析方案。']);
      }
      updateAgent();await saveProjectState();
    }catch(error){
      if(revisePlan)item.agentAwaitingConfirmation=true;
      if(agentCancelRequested)item.chat.push(['assistant','当前智能体请求已取消。已有任务和数据均保留。']);
      else{item.chat.push(['assistant',error.message]);setStatus(error.message);}
      forceAgentScroll=true;updateAgent();
    }
    finally{agentBusy=false;agentCancelRequested=false;send.disabled=false;updateAgent();}
  });
  $$('.window-control').forEach(button=>button.addEventListener('click',()=>{const nativeAction={Minimize:'最小化',Maximize:'最大化',Restore:'最大化',Close:'关闭'}[button.getAttribute('aria-label')];postToDesktop({type:'window',action:button.dataset.windowAction||nativeAction||button.getAttribute('aria-label')});}));
  const breakpoint=window.matchMedia('(max-width:820px)');
  breakpoint.addEventListener('change',event=>{showExplorer(!event.matches);setPanelVisible(!event.matches);});
  for(const side of ['explorer','panel'])$('#'+side+'-resize').addEventListener('keydown',event=>{
    if(!['ArrowLeft','ArrowRight'].includes(event.key))return;
    event.preventDefault();setSideWidth(side,state.widths[side]+(event.key==='ArrowLeft'?-12:12)*(side==='panel'?-1:1));
  });
  window.addEventListener('resize',resizeSides);
  document.addEventListener('input',scheduleSave);document.addEventListener('change',scheduleSave);document.addEventListener('click',()=>setTimeout(scheduleSave,0));
  window.addEventListener('keydown',event=>{if(event.key==='Escape'){if($('#project-dialog').open)$('#project-dialog').close();if($('#task-dialog').open)$('#task-dialog').close();}});
}
window.sameDesktop={
  toggleRightPanel:()=>setPanelVisible($('#right-panel').classList.contains('closed')),
  setRightPanelVisible:setPanelVisible,
  newProject:openProjectDialog,
  setTheme:applyTheme,
  openSection:activateSection
};
async function initializeDesktop(){
  $('#settings-language .muted-note').textContent='切换语言立即生效，并自动保留到下次启动。';
  $('#settings-language .card-heading p').textContent='选择工作台的显示语言；数据字段与算法参数值保持不变。';
  $('#project-dialog .dialog-note').textContent='创建时选择父文件夹；数据、任务和结果将保存在项目内。';
  const footer=$('.status-bar>span:last-child');footer.textContent='SAME · 本地算法工作台';
  const settings=$('#page-settings');
  const runtimeCard=makeElement('div','','surface-card');runtimeCard.append(makeElement('h2','算法运行环境'));
  const rscriptButton=makeElement('button','配置 Rscript.exe','secondary-button');rscriptButton.addEventListener('click',async()=>{try{const result=await desktopRequest('selectRscript');if(result)setStatus(result.path);}catch(error){setStatus(error.message);}});runtimeCard.append(rscriptButton);settings.append(runtimeCard);
  const cancel=makeElement('button','取消当前计算','secondary-button');cancel.type='button';cancel.addEventListener('click',()=>desktopRequest('cancel').catch(error=>setStatus(error.message)));$('#manual-content .panel-footer').append(cancel);
  try{
    const host=await desktopRequest('init',{},10000);if(host.version!==3)throw new Error('当前客户端宿主版本过旧，请关闭程序并启动重新构建的 SAME.Client.exe。');if(host.project){loadProjectState(host.project);await ensureProjectTaskFolders();}
    if(!host.python)setStatus('请先运行 setup_client.bat 安装算法环境');
  }catch(error){setStatus(error.message);}
}
function initialize(){
  if(window.chrome?.webview){
    document.body.classList.add('native-window');
    const maxButton=$('.window-control[aria-label=最大化]');maxButton.dataset.windowAction='最大化';
    window.chrome.webview.addEventListener('message',({data})=>{
      if(data.type==='rpcResult'){
        const request=pendingDesktopRequests.get(data.id);if(!request)return;clearTimeout(request.timer);pendingDesktopRequests.delete(data.id);
        if(data.ok)request.resolve(data.result);else request.reject(new Error(data.error));return;
      }
      if(data.type==='progress'){if(!(agentBusy&&activeTask()?.kind==='attribute'))setStatus(data.message);return;}
      if(data.type!=='windowState')return;
      const restore=data.maximized||data.fullScreen;
      const title=restore?'还原':'最大化';maxButton.title=state.language==='en'?translateValue(title):title;maxButton.setAttribute('aria-label',maxButton.title);maxButton.textContent=restore?'❐':'□';
    });
    window.addEventListener('keydown',event=>{
      if(event.key==='F11'||(event.key==='Escape'&&!document.querySelector('dialog[open]'))){
        event.preventDefault();postToDesktop({type:'window',action:event.key==='F11'?'全屏':'退出全屏'});
      }
    });
  }
  applyTheme(state.theme,false);makeMapPolygons();bindEvents();renderAll();setPanelVisible(true);switchPanelTab('agent');initializeLanguage();initializeDesktop();
  if(window.innerWidth<=820){showExplorer(false);setPanelVisible(false);}
  setStatus('就绪');
  window.addEventListener('message',event=>{const message=event.data;if(message?.type==='same-host'&&message.action==='toggle-panel')window.sameDesktop.toggleRightPanel();});
}
initialize();
