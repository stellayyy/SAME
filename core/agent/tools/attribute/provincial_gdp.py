from __future__ import annotations

import base64
import io
import re
from decimal import Decimal
from html import unescape

import numpy as np
from PIL import Image


PROVINCES = dict(zip(
    "北京 天津 河北 山西 内蒙古 辽宁 吉林 黑龙江 上海 江苏 浙江 安徽 福建 江西 山东 河南 湖北 湖南 广东 广西 海南 重庆 四川 贵州 云南 西藏 陕西 甘肃 青海 宁夏 新疆".split(),
    (code + "0000" for code in "11 12 13 14 15 21 22 23 31 32 33 34 35 36 37 41 42 43 44 45 46 50 51 52 53 54 61 62 63 64 65".split()),
    strict=True,
))
PROVINCE_ALIASES = {
    "北京市": "北京", "天津市": "天津", "上海市": "上海", "重庆市": "重庆",
    "内蒙古自治区": "内蒙古", "广西壮族自治区": "广西", "西藏自治区": "西藏",
    "宁夏回族自治区": "宁夏", "新疆维吾尔自治区": "新疆",
}
UNIT = "亿元人民币"
FIELD = "gdp_100m_cny"
JOIN_KEY = "region_year"


def note_for_year(year: int, selected_regions=None) -> str:
    selected_count = len(selected_regions or PROVINCES)
    spatial_scope = ("中国大陆 31 个省级行政区" if selected_count == len(PROVINCES)
                     else f"中国大陆指定的 {selected_count} 个省级行政区")
    return (f"{year} 年{spatial_scope}现价地区生产总值，单位为亿元人民币。"
            "差值方向及来源初步核算或转载口径应结合来源元数据核对。")


def normalize_province_names(names):
    if not isinstance(names, list) or not names:
        raise ValueError("请明确指定至少两个省级行政区，或选择中国大陆全部省级行政区。")
    normalized = []
    for raw in names:
        if not isinstance(raw, str):
            raise ValueError("省级空间单元名称格式无效。")
        name = re.sub(r"\s+", "", raw)
        name = PROVINCE_ALIASES.get(name, name)
        if name not in PROVINCES:
            suffixes = ("特别行政区", "自治区", "自治州", "省", "市")
            for suffix in suffixes:
                if name.endswith(suffix) and name[:-len(suffix)] in PROVINCES:
                    name = name[:-len(suffix)]
                    break
        if name not in PROVINCES:
            raise ValueError(f"暂不支持省级空间单元：{raw}")
        if name in normalized:
            raise ValueError(f"省级空间单元重复：{raw}")
        normalized.append(name)
    if len(normalized) < 2:
        raise ValueError("至少需要指定两个省级行政区进行交叉验证。")
    return normalized


def validate_provincial_values(rows, expected_regions=None):
    expected_regions = list(expected_regions or PROVINCES)
    values = {}
    for name, raw in rows:
        if not isinstance(name, str) or name not in PROVINCES:
            raise ValueError("存在未知省级行政区名称。")
        if not isinstance(raw, (str, int, float, Decimal)) or isinstance(raw, bool):
            raise ValueError(f"{name} 的 GDP 数值缺失或格式无效。")
        normalized = str(raw).replace(",", "").strip()
        if not re.fullmatch(r"\d+(?:\.\d{1,4})?", normalized):
            raise ValueError(f"{name} 的 GDP 数值缺失或格式无效。")
        value = Decimal(normalized)
        if not value.is_finite() or value <= 0:
            raise ValueError(f"{name} 的 GDP 数值无效。")
        if name in values and values[name] != value:
            raise ValueError(f"{name} 存在多个不一致的 GDP 数值。")
        values[name] = value
    missing = sorted(set(expected_regions) - set(values))
    if missing:
        raise ValueError(f"预期 {len(expected_regions)} 个省级行政区，缺少：{'、'.join(missing)}。")
    return {name: values[name] for name in expected_regions}


def _decode_html(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("gb18030", "replace")


def extract_statistics_html_rows(raw: bytes, observation_year: int, expected_regions=None):
    text = _decode_html(raw)
    text = re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1>|<!--.*?-->", " ", text)
    text = unescape(re.sub(r"<[^>]+>", " ", text))
    expected_regions = list(expected_regions or PROVINCES)
    names = "|".join(re.escape(name) for name in sorted(expected_regions, key=len, reverse=True))
    pattern = re.compile(
        rf"{observation_year}\s*年\s*({names})(?:地区生产总值)?\s*(?:GDP|国内生产总值|地区生产总值)\s*"
        rf"(?:约\s*)?(?:达|为|实现|达到)?\s*([\d,]+(?:\.\d+)?)\s*(万亿元|亿元)",
        re.IGNORECASE,
    )
    rows = []
    for region, raw_value, unit in pattern.findall(text):
        value = Decimal(raw_value.replace(",", ""))
        if unit == "万亿元":
            value *= Decimal(10_000)
        rows.append((region, format(value, "f")))
    return rows


def parse_statistics_html(raw: bytes, observation_year: int, expected_regions=None):
    expected_regions = list(expected_regions or PROVINCES)
    values = validate_provincial_values(extract_statistics_html_rows(raw, observation_year, expected_regions),
                                        expected_regions)
    return values, [{"method": "HTML text extraction", "records": len(values), "verification": "passed"}]


def parse_statistics_html_articles(articles, observation_year: int, expected_regions=None):
    expected_regions = list(expected_regions or PROVINCES)
    rows = []
    for article, raw in articles:
        article_rows = extract_statistics_html_rows(raw, observation_year, expected_regions)
        expected_region = article.get("region")
        if expected_region and not any(region == expected_region for region, _ in article_rows):
            raise ValueError(f"中国经济网页面与目录省份不一致：{expected_region}。")
        rows.extend(article_rows)
    values = validate_provincial_values(rows, expected_regions)
    return values, [{"method": "China Economic Net annual article extraction",
                     "records": len(values), "pages": len(articles), "verification": "passed"}]


def _data_url(crop):
    buffer = io.BytesIO()
    crop.resize((crop.width * 2, crop.height * 2)).save(buffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _table_bounds(image):
    pixels = np.asarray(image.convert("RGB"))
    red, green, blue = (pixels[:, :, index].astype(np.int16) for index in range(3))
    blue_header_rows = ((blue > 145) & (green > 120) & (blue > red * 1.15)).mean(axis=1) > 0.08
    blue_positions = np.flatnonzero(blue_header_rows)
    if not len(blue_positions):
        raise ValueError("未能识别年鉴表格表头区域。")
    header_bottom = int(blue_positions[-1])

    dark_rows = ((red < 100) & (green < 100) & (blue < 100)).mean(axis=1)
    bottom_candidates = np.flatnonzero((dark_rows > 0.55)
                                       & (np.arange(image.height) > header_bottom + image.height * 0.55)
                                       & (np.arange(image.height) < image.height * 0.99))
    if not len(bottom_candidates):
        raise ValueError("未能识别年鉴表格底边。")
    table_bottom = int(bottom_candidates[-1])
    body_start = header_bottom + max(3, round(image.height * 0.003))
    if table_bottom - body_start < image.height * 0.55:
        raise ValueError("年鉴表格有效数据区域过小，无法可靠裁切。")
    return header_bottom, body_start, table_bottom


def read_yearbook_jpg(raw: bytes, model, observation_year: int, publication_year: int,
                      expected_regions=None):
    expected_regions = list(expected_regions or PROVINCES)
    with Image.open(io.BytesIO(raw), formats=("JPEG",)) as image:
        header_bottom, body_start, table_bottom = _table_bounds(image)
        header = _data_url(image.crop((0, 0, round(image.width * 0.24), header_bottom + 1)))
        left_table_width = round(image.width * 0.09)
        body_height = table_bottom - body_start
        slice_count = 5
        overlap = max(8, round(body_height * 0.018))
        images = [header]
        for index in range(slice_count):
            top = body_start + round(body_height * index / slice_count)
            bottom = body_start + round(body_height * (index + 1) / slice_count)
            if index:
                top -= overlap
            if index < slice_count - 1:
                bottom += overlap
            crop = image.crop((0, max(body_start, top), left_table_width, min(table_bottom, bottom)))
            images.append(_data_url(crop))

        table_context = {
            "table_type": "provincial_gdp",
            "year": observation_year,
            "observation_year": observation_year,
            "publication_year": publication_year,
            "expected_unit": "亿元",
            "record_key": "region",
            "value_field": "value",
            "required_regions": expected_regions,
            "required_records": len(expected_regions),
            "fields_to_extract": ["region", "value"],
            "image_layout": "首张为表题、年份、单位和左侧表头，后续为按纵向分段的省名与首个数值列。",
        }
        result = model.read_table_image(images, table_context)
        if result.get("year") != observation_year or "亿元" not in str(result.get("unit", "")):
            raise ValueError("年鉴图片所示的数据年份或单位与检索条件不一致。")
        if not isinstance(result.get("rows"), list):
            raise ValueError("年鉴图片识别没有返回记录列表。")
        values = validate_provincial_values(
            [(row["region"], row["value"]) for row in result["rows"]], expected_regions)
        audit = model.verify_table_image(images, result["rows"], table_context)
    if audit.get("mismatches") or audit.get("verified_count") != len(expected_regions):
        mismatches = audit.get("mismatches") or [f"未核验全部 {len(expected_regions)} 个记录"]
        raise ValueError("视觉复核未通过，需人工核对：" + "、".join(map(str, mismatches[:10])))
    return values, [
        {"method": "DeepSeek Vision transcription", "records": len(values), "verification": "passed"},
        {"method": "second-pass visual audit", "records": audit["verified_count"],
         "mismatches": 0, "verification": "passed"},
    ]
