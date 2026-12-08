from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
new='''"""Explicit, read-only Excel table extraction shared by preview and analysis."""
from pathlib import Path
import re


def read_excel_frame(path, *, sheet=0, header_row=1, first_data_row=None, last_data_row=None, usecols=""):
    import pandas as pd

    def row_number(value, label):
        number = float(value)
        if not number.is_integer() or not 1 <= number <= 1048576:
            raise ValueError(f"{label}必须是有效的 Excel 行号 / Invalid Excel row number")
        return int(number)

    header_row = row_number(header_row, "表头行")
    first_data_row = row_number(first_data_row or header_row + 1, "数据起始行")
    last_data_row = row_number(last_data_row, "数据结束行") if last_data_row else None
    if first_data_row <= header_row or (last_data_row and last_data_row < first_data_row):
        raise ValueError("数据起始行必须在表头之后，结束行不得早于起始行 / Invalid table row range")
    usecols = str(usecols or "").strip().upper()
    if usecols and not re.fullmatch(r"[A-Z]+(?::[A-Z]+)?(?:,[A-Z]+(?::[A-Z]+)?)*", usecols):
        raise ValueError("列范围请使用 Excel 字母，例如 A:D 或 A,C:F / Invalid Excel column range")
    frame = pd.read_excel(Path(path), sheet_name=sheet, header=header_row - 1,
                          nrows=last_data_row - header_row if last_data_row else None,
                          usecols=usecols or None)
    frame = frame.iloc[first_data_row - header_row - 1:].copy()
    frame.columns = [str(name) for name in frame.columns]
    if frame.columns.duplicated().any():
        raise ValueError("表头转换为文本后存在重复字段，请调整列范围 / Duplicate text column names")
    return frame
'''
(ROOT/'core/io/excel.py').write_text(new,encoding='utf8')
p=ROOT/'client_bridge.py';s=p.read_text(encoding='utf8');s=s.replace('return pd.read_excel(source)','from core.io.excel import read_excel_frame\n            return read_excel_frame(source)')
marker='def preprocess_missing_values(store, source, task):'
func='''def preprocess_excel_table(store, source, task):
    from core.io.excel import read_excel_frame

    if Path(source.path).suffix.lower() not in {".xlsx", ".xls", ".xlsm"}:
        raise ValueError("表格结构整理需要 Excel 工作簿 / Select an Excel workbook")
    layout = task.get("tableLayout", {})
    sheet = str(layout.get("sheetName") or "").strip() or 0
    frame = read_excel_frame(source.path, sheet=sheet, header_row=layout.get("headerRow") or 1,
                             first_data_row=layout.get("firstDataRow") or None,
                             last_data_row=layout.get("lastDataRow") or None,
                             usecols=layout.get("usecols", ""))
    if frame.empty or not len(frame.columns):
        raise ValueError("所选工作表范围没有数据 / No data in selected worksheet range")
    target = preprocess_output_path(store, task.get("outputName") or "normalized_table", ".csv")
    frame.to_csv(target, index=False, encoding="utf-8-sig")
    imported = store.import_source(str(target))
    return {"message": f"表格结构整理完成：保留 {len(frame)} 条、{len(frame.columns)} 个字段；公式使用已缓存的值。",
            "message_en": f"Extracted {len(frame)} rows and {len(frame.columns)} fields using cached formula values.",
            "data": [source_payload(imported)],
            "details": {"source_path": source.path, "table_layout": layout, "retained_rows": len(frame),
                        "fields": frame.columns.tolist(), "macros_executed": False, "formulas_recalculated": False}}


'''
assert s.count(marker)==1;s=s.replace(marker,func+marker)
marker='        if tool == "缺失值筛选":'
insert='''        if tool == "表格结构整理":
            if len(sources) != 1:
                raise ValueError("请选择一份 Excel 工作簿 / Select one Excel workbook")
            return preprocess_excel_table(store, sources[0], task)
'''
assert s.count(marker)==1;s=s.replace(marker,insert+marker);p.write_text(s,encoding='utf8')
p=ROOT/'core/io/readers.py';s=p.read_text(encoding='utf8')
start=s.index('def _read_excel(path: Path)');end=s.index('\ndef _read_xlsx_zip',start)
s=s[:start]+'''def _read_excel(path: Path) -> dict[str, Any]:
    try:
        from .excel import read_excel_frame
        frame = read_excel_frame(path)
        fields = frame.columns.tolist()
        rows, missing, preview = _collect_rows(frame.itertuples(index=False, name=None), fields)
        warnings = _missing_warnings(missing, rows)
        warnings.append("默认读取第一工作表、首行表头；复杂工作簿请先使用「表格结构整理」。")
        return _base("表格数据", "属性数据无 CRS", f"{rows:,} 条", "excel",
                     fields=fields, row_count=rows, preview=preview, warnings=warnings)
    except ImportError:
        return _read_xlsx_zip(path)
    except Exception as exc:
        return _read_xlsx_zip(path, fallback_reason=str(exc))

''' + s[end:]
start=s.index('def _read_excel_attributes(');end=s.index('\ndef _read_shp_attributes',start)
s=s[:start]+'''def _read_excel_attributes(path: Path, limit: int) -> dict[str, Any]:
    from .excel import read_excel_frame
    frame = read_excel_frame(path)
    take = len(frame) if limit == 0 else min(len(frame), limit)
    selected = frame.iloc[:take].astype(object).where(frame.iloc[:take].notna(), None)
    rows = selected.values.tolist()
    return {"fields": frame.columns.tolist(), "rows": rows,
            "row_count": len(rows), "truncated": limit > 0 and len(frame) > take}

''' + s[end:];p.write_text(s,encoding='utf8')
p=ROOT/'wwwroot/preview.js';s=p.read_text(encoding='utf8')
marker="  {category:'attribute',name:'缺失值筛选'"
insert="  {category:'attribute',name:'表格结构整理',description:'从 Excel 指定工作表、表头和行列范围提取属性表；公式使用已缓存值。',accepts:['attribute']},\n"
assert s.count(marker)==1;s=s.replace(marker,insert+marker)
marker="  if(state.processTool==='缺失值筛选'&&item){"
insert="""  if(state.processTool==='表格结构整理'&&item){
    for(const [title,key,fallback] of [['工作表名称（留空为第一张）','sheetName',''],['表头行号（从 1 开始）','headerRow','1'],['数据起始行（留空为表头下一行）','firstDataRow',''],['数据结束行（可选）','lastDataRow',''],['Excel 列范围（如 A,C:F；留空为全部）','usecols','']]){
      options[key]??=fallback;const label=makeElement('label',title,'field-label'),input=document.createElement('input');input.type='text';input.value=options[key];
      input.addEventListener('input',()=>{options[key]=input.value;});label.append(input);root.append(label);
    }
    root.append(makeElement('p','保留原文件，输出 CSV 后可继续缺失值筛选、字段匹配及交叉验证。不会执行宏或重新计算公式。','parameter-tip'));
  }
"""
assert s.count(marker)==1;s=s.replace(marker,insert+marker)
marker="  if(state.processTool==='缺失值筛选'&&!state.processOptions.fields.length)"
insert="  if(state.processTool==='表格结构整理'&&!/\\.(xlsx|xls|xlsm)$/i.test(getData(ids[0])?.path||getData(ids[0])?.name||''))return '请选择 Excel 工作簿';\n"
assert s.count(marker)==1;s=s.replace(marker,insert+marker)
marker="  if(state.processTool==='缺失值筛选')task.fields=[...state.processOptions.fields];"
insert="  if(state.processTool==='表格结构整理')task.tableLayout=Object.fromEntries(['sheetName','headerRow','firstDataRow','lastDataRow','usecols'].map(key=>[key,state.processOptions[key]||'']));\n"
assert s.count(marker)==1;s=s.replace(marker,insert+marker);p.write_text(s,encoding='utf8')
print('Updated Excel extraction, consistent Excel reads and preprocessing UI.')
