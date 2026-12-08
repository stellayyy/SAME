"""Explicit, read-only Excel table extraction shared by preview and analysis."""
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
