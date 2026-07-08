#!/usr/bin/env python3
"""Generate static HTML reading reports from xuan-pin research markdown."""

from __future__ import annotations

import argparse
import datetime as dt
import html
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable


PRIORITY_ORDER = {
    "A 必搜": 0,
    "A- 可搜": 1,
    "B+ 可搜": 2,
    "B 可搜": 3,
    "C 暂缓": 4,
}


@dataclass
class Table:
    section: str
    headers: list[str]
    rows: list[dict[str, str]]


@dataclass
class Product:
    name: str
    priority: str = "B 可搜"
    sector: str = "综合资料"
    audience: str = ""
    time_window: str = ""
    keywords: list[str] = field(default_factory=list)
    longtail_keywords: list[str] = field(default_factory=list)
    channels: str = ""
    risk: str = ""
    note: str = ""
    source_report: str = ""


@dataclass
class Report:
    path: Path
    title: str
    meta: dict[str, str]
    tables: list[Table]
    keyword_groups: dict[str, list[str]]
    products: list[Product]
    source_rows: list[dict[str, str]]


def esc(value: object) -> str:
    return html.escape(str(value or ""), quote=True)


def slugify(value: str) -> str:
    value = re.sub(r"[\\/:*?\"<>|]+", "_", value)
    value = re.sub(r"\s+", "_", value.strip())
    return value or "report"


def strip_md(value: str) -> str:
    value = value.replace("<br>", " ").replace("<br/>", " ")
    value = re.sub(r"`([^`]*)`", r"\1", value)
    value = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", value)
    value = re.sub(r"\*\*([^*]+)\*\*", r"\1", value)
    return re.sub(r"\s+", " ", value).strip()


def split_table_row(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [strip_md(cell.strip()) for cell in line.split("|")]


def is_delimiter(line: str) -> bool:
    cells = split_table_row(line)
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", c.strip()) for c in cells)


def parse_tables(lines: list[str]) -> list[Table]:
    tables: list[Table] = []
    section = ""
    i = 0
    while i < len(lines):
        heading = re.match(r"^##+\s+(.+)$", lines[i])
        if heading:
            section = strip_md(heading.group(1))
            i += 1
            continue
        if (
            lines[i].lstrip().startswith("|")
            and i + 1 < len(lines)
            and lines[i + 1].lstrip().startswith("|")
            and is_delimiter(lines[i + 1])
        ):
            headers = split_table_row(lines[i])
            i += 2
            raw_rows: list[list[str]] = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                row = split_table_row(lines[i])
                if len(row) < len(headers):
                    row += [""] * (len(headers) - len(row))
                raw_rows.append(row[: len(headers)])
                i += 1
            rows = [dict(zip(headers, row)) for row in raw_rows]
            tables.append(Table(section=section, headers=headers, rows=rows))
            continue
        i += 1
    return tables


def parse_meta(lines: list[str]) -> dict[str, str]:
    meta: dict[str, str] = {}
    for line in lines[:30]:
        m = re.match(r"^-\s*([^:：]+)[:：]\s*(.+)$", line.strip())
        if m:
            meta[strip_md(m.group(1))] = strip_md(m.group(2))
    return meta


def parse_keyword_groups(lines: list[str]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    current = ""
    in_search_section = False
    for line in lines:
        h2 = re.match(r"^##\s+(.+)$", line)
        if h2:
            title = strip_md(h2.group(1))
            in_search_section = "搜索清单" in title or "搜索关键词" in title
            current = ""
            continue
        if not in_search_section:
            continue
        h3 = re.match(r"^###\s+(.+)$", line)
        if h3:
            current = strip_md(h3.group(1))
            groups.setdefault(current, [])
            continue
        bullet = re.match(r"^-\s+(.+)$", line.strip())
        if bullet and current:
            keyword = strip_md(bullet.group(1))
            if keyword and keyword not in groups[current]:
                groups[current].append(keyword)
    return groups


def split_keywords(value: str) -> list[str]:
    cleaned = strip_md(value)
    cleaned = cleaned.replace("；", "、").replace(";", "、")
    cleaned = cleaned.replace("，", "、").replace(",", "、")
    cleaned = cleaned.replace(" / ", "、").replace("/", "、")
    parts = [p.strip(" -·。") for p in re.split(r"、|\n", cleaned)]
    seen: set[str] = set()
    result: list[str] = []
    for part in parts:
        if not part or len(part) > 48:
            continue
        if part in seen:
            continue
        seen.add(part)
        result.append(part)
    return result


def pick(row: dict[str, str], names: Iterable[str]) -> str:
    for name in names:
        for key, value in row.items():
            if name in key:
                return value
    return ""


def infer_priority(row: dict[str, str], rank: str = "") -> str:
    text = " ".join(row.values())
    for priority in PRIORITY_ORDER:
        if priority in text:
            return priority
    if re.search(r"A[-－]\s*可搜", text, re.I):
        return "A- 可搜"
    if re.search(r"A\s*必搜", text, re.I):
        return "A 必搜"
    if re.search(r"C\s*暂缓", text, re.I):
        return "C 暂缓"
    if re.search(r"B\+?\s*可搜", text, re.I):
        return "B+ 可搜" if "B+" in text else "B 可搜"
    if rank.isdigit() and int(rank) <= 4:
        return "A 必搜"
    return "B 可搜"


def infer_sector(name: str, report_title: str) -> str:
    text = name + " " + report_title
    if re.search(r"秋招|校招|网申|央国企|产品经理|运营|财会|简历|面试|求职", text):
        return "求职招聘资料"
    if re.search(r"三下乡|返家乡|社会实践|迎新|军训|社团|大学", text):
        return "大学生资料"
    if re.search(r"暑假|小升初|初升高|幼小|预习|错题|家长陪学|K12", text):
        return "K12 学习资料"
    if re.search(r"教师|班主任|开学|家长会|收心|安全教育|教师节|幼儿园", text):
        return "教师开学资料"
    if re.search(r"医师节|肝炎|母乳|爱牙|宣教|义诊|慢病|高血压|糖尿病", text):
        return "医疗宣教活动"
    if re.search(r"护士|护理|护考|护师|品管圈|QCC|PDCA|查房|交班|院感|三基三严|核心制度", text):
        return "护理与科室资料"
    if re.search(r"医师资格|执业医师|住培|规培|医学考研|医生|病历", text):
        return "医生与医学生资料"
    if re.search(r"检验|影像|康复|药学|医技|病案|DRG|DIP|质控|公卫|社区卫生", text):
        return "医技公卫与质控资料"
    if re.search(r"中秋|国庆|八一|建军|工会|防暑|防汛|安全", text):
        return "活动与培训资料"
    return "综合虚拟资料"


def normalize_name(name: str) -> str:
    return re.sub(r"\s+", "", strip_md(name)).lower()


def canonical_product_key(name: str) -> str:
    value = normalize_name(name)
    value = re.sub(r"[／/+\-—_：:、，,（）()【】\[\]\s]+", "", value)
    value = re.sub(r"(一站式|全套|完整|通用|提前批|正式批)", "", value)
    value = re.sub(r"(资料包|资料|套装|包)$", "", value)
    return value


PRODUCT_SIGNATURES = [
    ("k12-prep", r"K12|小升初|初升高|幼小|暑假衔接|新学期预习"),
    ("social-practice", r"三下乡|返家乡|社会实践"),
    ("autumn-recruit", r"秋招|校招|央国企|求职"),
    ("teacher-day", r"教师节"),
    ("teacher-opening", r"教师开学|开学季|班主任|开学第一课|家长会|收心"),
    ("doctor-day", r"医师节"),
    ("dental-day", r"爱牙|口腔"),
    ("breastfeeding", r"母乳喂养"),
    ("flood-heat", r"防汛|防台|防暑"),
    ("army-day", r"八一|建军"),
    ("fitness-day", r"全民健身"),
    ("mid-autumn-national", r"中秋国庆|中秋"),
    ("national-day", r"国庆"),
]


def product_signature(name: str) -> str:
    text = strip_md(name)
    for signature, pattern in PRODUCT_SIGNATURES:
        if re.search(pattern, text, re.I):
            return signature
    return ""


def keyword_overlap(a: Product, b: Product) -> int:
    return len(set(a.keywords) & set(b.keywords))


def find_similar_product(products: dict[str, Product], product: Product) -> str | None:
    key = canonical_product_key(product.name)
    signature = product_signature(product.name)
    if key in products:
        return key
    for existing_key, existing in products.items():
        if existing.sector != product.sector:
            continue
        if signature and signature == product_signature(existing.name):
            return existing_key
        existing_canonical = canonical_product_key(existing.name)
        if key and existing_canonical and (key in existing_canonical or existing_canonical in key):
            ratio = min(len(key), len(existing_canonical)) / max(len(key), len(existing_canonical))
            if min(len(key), len(existing_canonical)) >= 10 and ratio >= 0.72:
                return existing_key
    return None


def merge_keywords(base: list[str], extra: Iterable[str]) -> list[str]:
    seen = set(base)
    for keyword in extra:
        if keyword and keyword not in seen:
            base.append(keyword)
            seen.add(keyword)
    return base


def compact_text(value: str, max_chars: int = 86) -> str:
    value = strip_md(value)
    if len(value) <= max_chars:
        return value
    return value[: max_chars - 3].rstrip("，,；;、 ") + "..."


def compact_channels(value: str, max_parts: int = 3) -> str:
    value = strip_md(value)
    if not value:
        return ""
    parts = [p.strip() for p in re.split(r"、|，|,|/|；|;", value) if p.strip()]
    if not parts:
        return compact_text(value, 44)
    return " / ".join(parts[:max_parts])


def split_product_names(value: str) -> list[str]:
    value = strip_md(value)
    names = [part.strip(" -·。") for part in re.split(r"、|，|；|;", value) if part.strip()]
    return [name for name in names if 2 <= len(name) <= 42]


def product_from_row(row: dict[str, str], section: str, title: str) -> Product | None:
    name = pick(row, ["赛道/品", "候选品", "品名", "产品"])
    if not name:
        return None
    rank = pick(row, ["排名"])
    priority = pick(row, ["优先级"]) or infer_priority(row, rank)
    keywords = split_keywords(pick(row, ["搜索关键词包", "核心关键词", "关键词"]))
    product = Product(
        name=strip_md(name),
        priority=priority,
        sector=infer_sector(name, title),
        audience=pick(row, ["目标人群", "关联人群"]),
        time_window=pick(row, ["需求节点", "需求起点/峰值/过期", "时间窗口", "窗口判断"]),
        keywords=keywords[:8],
        longtail_keywords=keywords[8:],
        channels=pick(row, ["推荐验证渠道", "验证渠道", "验证信号"]),
        risk=pick(row, ["风险", "风险提醒"]),
        note=pick(row, ["为什么值得落地", "下一步", "当前动作", "说明"]),
        source_report=title,
    )
    if not product.keywords:
        product.keywords = split_keywords(product.name)
    return product


def products_from_timeline_row(row: dict[str, str], title: str) -> list[Product]:
    names = split_product_names(pick(row, ["对应赛道/品"]))
    if not names:
        return []
    time_text = " ".join(filter(None, [pick(row, ["时间"]), pick(row, ["节点"]), pick(row, ["窗口判断"])]))
    demand = pick(row, ["触发需求"])
    audience = pick(row, ["关联人群"])
    window = pick(row, ["窗口判断"])
    priority = "B 可搜"
    if re.search(r"立刻|最佳|峰值|布局期", window):
        priority = "A- 可搜"
    if re.search(r"暂缓|B/C|需求分散", window + demand):
        priority = "C 暂缓"
    products = []
    for name in names:
        keywords = split_keywords("、".join([name, demand, pick(row, ["节点"])]))
        products.append(
            Product(
                name=name,
                priority=priority,
                sector=infer_sector(name, title),
                audience=audience,
                time_window=time_text,
                keywords=keywords[:6],
                longtail_keywords=keywords[6:],
                channels="时间节点地图",
                note=demand,
                source_report=title,
            )
        )
    return products


def products_from_conversion_row(row: dict[str, str], title: str) -> list[Product]:
    value = pick(row, ["可转化方向"])
    if not value or "不是" in value:
        return []
    names = split_product_names(value)
    if not names:
        return []
    sector_label = pick(row, ["领域"])
    search_terms = pick(row, ["站内搜索词"])
    channels = compact_channels(pick(row, ["参考站点"]), 3) or "专业资料站"
    risk = pick(row, ["风险"])
    products = []
    for name in names:
        keywords = split_keywords("、".join([name, search_terms]))
        products.append(
            Product(
                name=name,
                priority="B+ 可搜",
                sector=infer_sector(name + sector_label, title),
                audience=sector_label,
                time_window="专业资料站调研补充",
                keywords=keywords[:6],
                longtail_keywords=keywords[6:],
                channels=channels,
                risk=risk,
                note="专业资料站已出现相关资料形态，可作为补充选品线索。",
                source_report=title,
            )
        )
    return products


def upsert_product(products: dict[str, Product], product: Product) -> None:
    key = find_similar_product(products, product) or canonical_product_key(product.name) or normalize_name(product.name)
    if key in products:
        existing = products[key]
        if PRIORITY_ORDER.get(product.priority, 9) < PRIORITY_ORDER.get(existing.priority, 9):
            existing.priority = product.priority
        merge_keywords(existing.keywords, product.keywords)
        merge_keywords(existing.longtail_keywords, product.longtail_keywords)
        existing.channels = existing.channels or product.channels
        existing.risk = existing.risk or product.risk
        existing.note = existing.note or product.note
        existing.audience = existing.audience or product.audience
        existing.time_window = existing.time_window or product.time_window
    else:
        products[key] = product


def extract_products(tables: list[Table], title: str) -> list[Product]:
    products: dict[str, Product] = {}
    for table in tables:
        is_product_table = any("赛道/品" in h or "候选品" in h or "品名" in h for h in table.headers)
        is_core_section = "值得落地" in table.section or "候选机会池" in table.section or "总货架" in table.section
        is_timeline_table = any("对应赛道/品" in h for h in table.headers)
        is_conversion_table = any("可转化方向" in h for h in table.headers)
        if is_product_table and is_core_section:
            for row in table.rows:
                product = product_from_row(row, table.section, title)
                if product:
                    upsert_product(products, product)
        if is_timeline_table:
            for row in table.rows:
                for product in products_from_timeline_row(row, title):
                    upsert_product(products, product)
        if is_conversion_table:
            for row in table.rows:
                for product in products_from_conversion_row(row, title):
                    upsert_product(products, product)
    return sorted(
        products.values(),
        key=lambda p: (PRIORITY_ORDER.get(p.priority, 9), p.sector, p.name),
    )


def extract_source_rows(tables: list[Table]) -> list[dict[str, str]]:
    source_rows: list[dict[str, str]] = []
    for table in tables:
        if "来源" in table.section or "风险" in table.section or "资料站" in table.section:
            source_rows.extend(table.rows)
    return source_rows


def parse_report(path: Path) -> Report:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    title = path.stem
    for line in lines:
        if line.startswith("# "):
            title = strip_md(line[2:])
            break
    tables = parse_tables(lines)
    keyword_groups = parse_keyword_groups(lines)
    products = extract_products(tables, title)
    if not keyword_groups:
        keyword_groups = group_keywords_by_sector(products)
    return Report(
        path=path,
        title=title,
        meta=parse_meta(lines),
        tables=tables,
        keyword_groups=keyword_groups,
        products=products,
        source_rows=extract_source_rows(tables),
    )


def group_keywords_by_sector(products: list[Product]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for product in products:
        group = groups.setdefault(product.sector, [])
        merge_keywords(group, product.keywords)
    return groups


def aggregate_products(reports: list[Report]) -> list[Product]:
    products: dict[str, Product] = {}
    for report in reports:
        for product in report.products:
            key = find_similar_product(products, product) or canonical_product_key(product.name) or normalize_name(product.name)
            if key in products:
                existing = products[key]
                if PRIORITY_ORDER.get(product.priority, 9) < PRIORITY_ORDER.get(existing.priority, 9):
                    existing.priority = product.priority
                merge_keywords(existing.keywords, product.keywords)
                merge_keywords(existing.longtail_keywords, product.longtail_keywords)
                existing.channels = existing.channels or product.channels
                existing.risk = existing.risk or product.risk
                existing.note = existing.note or product.note
            else:
                products[key] = product
    return sorted(
        products.values(),
        key=lambda p: (PRIORITY_ORDER.get(p.priority, 9), p.sector, p.name),
    )


def stat_counts(products: list[Product], keyword_groups: dict[str, list[str]]) -> dict[str, int]:
    keyword_set = {kw for group in keyword_groups.values() for kw in group}
    for product in products:
        keyword_set.update(product.keywords)
    return {
        "products": len(products),
        "priority_a": sum(1 for p in products if p.priority in {"A 必搜", "A- 可搜"}),
        "keywords": len(keyword_set),
        "sectors": len({p.sector for p in products}),
        "audiences": len({p.audience for p in products if p.audience}),
    }


def render_stat_strip(stats: dict[str, int]) -> str:
    items = [
        ("候选品", stats["products"]),
        ("A/A- 重点品", stats["priority_a"]),
        ("搜索关键词", stats["keywords"]),
        ("覆盖赛道", stats["sectors"]),
        ("覆盖人群", stats["audiences"]),
    ]
    return '<section class="stat-strip">' + "".join(
        f'<div class="stat stat-{index}"><strong>{value}</strong><span>{esc(label)}</span></div>'
        for index, (label, value) in enumerate(items)
    ) + "</section>"


def top_product_names(products: list[Product], limit: int = 4) -> list[str]:
    priority_products = [p for p in products if p.priority in {"A 必搜", "A- 可搜"}]
    candidates = priority_products or products
    return [p.name for p in candidates[:limit]]


def product_names_text(products: list[Product], limit: int = 4) -> str:
    names = top_product_names(products, limit)
    return "、".join(names)


def sector_names_text(products: list[Product], limit: int = 4) -> str:
    sectors = sorted({p.sector for p in products if p.sector})
    if not sectors:
        return "多个资料方向"
    text = "、".join(sectors[:limit])
    if len(sectors) > limit:
        text += "等"
    return text


def report_subtitle(products: list[Product], meta: dict[str, str], reports_count: int = 1) -> str:
    time_range = meta.get("时间范围") or "当前窗口"
    names = product_names_text(products)
    sectors = sector_names_text(products)
    prefix = f"{time_range}重点品"
    if reports_count > 1:
        prefix = f"{reports_count}份资料合并后的重点品"
    if not names:
        return f"{prefix}覆盖{sectors}，核心看人群、需求节点、关键词和风险边界。"
    return f"{prefix}：{names}。扩展方向覆盖{sectors}，核心看人群、需求节点、关键词和风险边界。"


def display_meta_items(meta: dict[str, str], products: list[Product], reports_count: int) -> dict[str, str]:
    if reports_count > 1:
        return {
            "资料份数": str(reports_count),
            "候选品": str(len(products)),
            "重点品": str(sum(1 for p in products if p.priority in {"A 必搜", "A- 可搜"})),
            "目标平台": "小红书为主",
        }
    label_map = {
        "研究方向": "选品范围",
        "产品形态": "资料形态",
    }
    allowed = ["生成日期", "研究方向", "目标平台", "产品形态", "时间范围"]
    return {label_map.get(key, key): meta[key] for key in allowed if meta.get(key)}


def chip(label: str, class_name: str = "") -> str:
    return f'<button class="chip {class_name}" data-copy="{esc(label)}" type="button">{esc(label)}</button>'


def render_product_card(product: Product) -> str:
    keywords = "".join(chip(keyword, "keyword") for keyword in product.keywords[:6])
    longtail = "".join(chip(keyword, "muted") for keyword in product.longtail_keywords[:3])
    longtail_block = f'<div class="keyword-row secondary">{longtail}</div>' if longtail else ""
    note = f'<p class="product-note"><span>选品信号</span>{esc(compact_text(product.note, 76))}</p>' if product.note else ""
    risk = f'<p class="risk-line"><span>风险</span>{esc(compact_text(product.risk, 62))}</p>' if product.risk else ""
    channels = compact_channels(product.channels) or "小红书 / 专业站 / 模板站"
    return f"""
    <article class="product-card priority-card-{priority_class(product.priority)}" data-priority="{esc(product.priority)}" data-sector="{esc(product.sector)}">
      <div class="card-topline">
        <span class="priority priority-{priority_class(product.priority)}">{esc(product.priority)}</span>
        <span class="sector-pill">{esc(product.sector)}</span>
      </div>
      <h3>{esc(product.name)}</h3>
      <div class="meta-grid">
        <p><span>人群</span>{esc(product.audience or "待验证")}</p>
        <p><span>时间</span>{esc(product.time_window or "待验证")}</p>
      </div>
      <div class="keyword-label">核心关键词</div>
      <div class="keyword-row">{keywords}</div>
      {longtail_block}
      {note}
      <p class="channel-line"><span>验证</span>{esc(channels)}</p>
      {risk}
    </article>
    """


def priority_class(priority: str) -> str:
    if priority == "A 必搜":
        return "a"
    if priority == "A- 可搜":
        return "a-minus"
    if priority.startswith("B+"):
        return "b-plus"
    if priority.startswith("C"):
        return "c"
    return "b"


def render_product_shelf(products: list[Product]) -> str:
    priorities = ["全部", "A 必搜", "A- 可搜", "B+ 可搜", "B 可搜", "C 暂缓"]
    sectors = ["全部"] + sorted({p.sector for p in products})
    filter_buttons = "".join(
        f'<button type="button" class="filter-button{" active" if item == "全部" else ""}" data-filter-type="priority" data-filter-value="{esc(item)}">{esc(item)}</button>'
        for item in priorities
    )
    sector_buttons = "".join(
        f'<button type="button" class="filter-button{" active" if item == "全部" else ""}" data-filter-type="sector" data-filter-value="{esc(item)}">{esc(item)}</button>'
        for item in sectors
    )
    cards = "".join(render_product_card(product) for product in products)
    return f"""
    <section id="products" class="section-block">
      <div class="section-heading">
        <p class="eyebrow">重点货架</p>
        <h2>品与关键词总货架</h2>
        <p>{esc(f"{len(products)}个候选品按优先级展开，重点先看{product_names_text(products) or 'A 级方向'}。")}</p>
      </div>
      <div class="filters" aria-label="优先级筛选">{filter_buttons}</div>
      <div class="filters compact" aria-label="赛道筛选">{sector_buttons}</div>
      <div class="product-grid">{cards}</div>
    </section>
    """


def render_keyword_library(keyword_groups: dict[str, list[str]]) -> str:
    blocks = []
    for group, keywords in keyword_groups.items():
        if not keywords:
            continue
        chips = "".join(chip(keyword, "keyword") for keyword in keywords[:32])
        blocks.append(f"""
        <article class="keyword-group">
          <h3>{esc(group)}</h3>
          <div class="keyword-row">{chips}</div>
        </article>
        """)
    return f"""
    <section id="keywords" class="section-block">
      <div class="section-heading">
        <p class="eyebrow">搜索词包</p>
        <h2>关键词库</h2>
        <p>高频搜索词按赛道归组，覆盖小红书搜索、模板站、专业站、淘宝闲鱼和招聘平台验证词。</p>
      </div>
      <div class="keyword-library">{''.join(blocks)}</div>
    </section>
    """


def render_sector_browser(products: list[Product]) -> str:
    rows = []
    for sector in sorted({p.sector for p in products}):
        sector_products = [p for p in products if p.sector == sector]
        names = "、".join(p.name for p in sector_products[:8])
        keywords: list[str] = []
        for product in sector_products:
            merge_keywords(keywords, product.keywords)
        rows.append(
            f"<tr><th>{esc(sector)}</th><td>{len(sector_products)}</td><td>{esc(names)}</td><td>{''.join(chip(k, 'keyword') for k in keywords[:10])}</td></tr>"
        )
    return table_section(
        "sectors",
        "赛道分布",
        "按赛道浏览",
        "看每个赛道的品数、代表品和对应关键词。",
        "<table><thead><tr><th>赛道</th><th>品数</th><th>代表品</th><th>代表关键词</th></tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table>",
    )


def render_audience_browser(products: list[Product]) -> str:
    audience_map: dict[str, list[Product]] = {}
    for product in products:
        audience = product.audience or "待验证人群"
        primary = re.split(r"[、，,；;]", audience)[0].strip() or audience
        audience_map.setdefault(primary, []).append(product)
    rows = []
    for audience, audience_products in sorted(audience_map.items(), key=lambda item: len(item[1]), reverse=True):
        keywords: list[str] = []
        for product in audience_products:
            merge_keywords(keywords, product.keywords)
        rows.append(
            f"<tr><th>{esc(audience)}</th><td>{esc('、'.join(p.name for p in audience_products[:6]))}</td><td>{''.join(chip(k, 'keyword') for k in keywords[:8])}</td></tr>"
        )
    return table_section(
        "audiences",
        "人群需求",
        "按人群浏览",
        "按买家身份归组，快速看到家长、学生、教师、医院、社区和企业对应的品。",
        "<table><thead><tr><th>人群</th><th>对应品</th><th>关键词</th></tr></thead><tbody>"
        + "".join(rows[:24])
        + "</tbody></table>",
    )


def timeline_bucket(text: str) -> str:
    if re.search(r"7\s*月|7-", text):
        return "7月：立刻验证"
    if re.search(r"8\s*月|8-", text):
        return "8月：爆发与铺量"
    if re.search(r"9\s*月|9-", text):
        return "9月：开学、秋招与节点"
    if re.search(r"10\s*月|11\s*月|12\s*月|年终|Q3|Q4|次年|2027", text):
        return "10-12月：提前布局"
    if re.search(r"全年|滚动|季度|月度", text):
        return "全年滚动"
    return "待验证窗口"


def render_timeline(products: list[Product]) -> str:
    order = ["7月：立刻验证", "8月：爆发与铺量", "9月：开学、秋招与节点", "10-12月：提前布局", "全年滚动", "待验证窗口"]
    buckets: dict[str, list[Product]] = {key: [] for key in order}
    for product in products:
        buckets.setdefault(timeline_bucket(product.time_window + product.note), []).append(product)
    items = []
    for bucket in order:
        bucket_products = buckets.get(bucket, [])
        if not bucket_products:
            continue
        cards = "".join(
            f'<div class="timeline-product"><strong>{esc(p.name)}</strong><span>{esc(" / ".join(p.keywords[:3]))}</span></div>'
            for p in bucket_products[:12]
        )
        items.append(f'<article class="timeline-block"><h3>{esc(bucket)}</h3>{cards}</article>')
    return f"""
    <section id="timeline" class="section-block">
      <div class="section-heading">
        <p class="eyebrow">节点节奏</p>
        <h2>按时间线浏览</h2>
        <p>7月看暑假衔接、社会实践和秋招，8月铺开学与节日活动，9月看教师节、爱牙日、国庆和秋招延续。</p>
      </div>
      <div class="timeline-grid">{''.join(items)}</div>
    </section>
    """


def render_opportunity_tiers(products: list[Product]) -> str:
    tiers = []
    for priority in ["A 必搜", "A- 可搜", "B+ 可搜", "B 可搜", "C 暂缓"]:
        tier_products = [p for p in products if p.priority == priority]
        if not tier_products:
            continue
        items = "".join(f"<li>{esc(p.name)}<span>{esc('、'.join(p.keywords[:3]))}</span></li>" for p in tier_products)
        tiers.append(f'<article class="tier-card priority-{priority_class(priority)}"><h3>{esc(priority)}</h3><ul>{items}</ul></article>')
    return f"""
    <section id="tiers" class="section-block">
      <div class="section-heading">
        <p class="eyebrow">优先级</p>
        <h2>候选机会分层</h2>
        <p>A 必搜是首轮重点，B+/B 是补充货架，C 暂缓只保留节点线索。</p>
      </div>
      <div class="tier-grid">{''.join(tiers)}</div>
    </section>
    """


def table_section(anchor: str, eyebrow: str, title: str, desc: str, table_html: str) -> str:
    return f"""
    <section id="{esc(anchor)}" class="section-block">
      <div class="section-heading">
        <p class="eyebrow">{esc(eyebrow)}</p>
        <h2>{esc(title)}</h2>
        <p>{esc(desc)}</p>
      </div>
      <div class="table-wrap">{table_html}</div>
    </section>
    """


def render_sources(reports: list[Report]) -> str:
    rows: list[str] = []
    for report in reports:
        for row in report.source_rows[:24]:
            keys = list(row.keys())
            if len(keys) < 3:
                continue
            cells = [compact_text(row.get(key, ""), 120) for key in keys[:4]]
            rows.append("<tr>" + "".join(f"<td>{esc(cell)}</td>" for cell in cells) + "</tr>")
    if not rows:
        return ""
    return table_section(
        "sources",
        "依据与边界",
        "来源与风险",
        "官方节点、专业资料站、平台线索与版权/专业风险边界。",
        "<table><tbody>" + "".join(rows) + "</tbody></table>",
    )


def render_nav() -> str:
    links = [
        ("overview", "总览"),
        ("products", "品与关键词"),
        ("keywords", "关键词库"),
        ("sectors", "赛道"),
        ("audiences", "人群"),
        ("timeline", "时间线"),
        ("tiers", "机会分层"),
        ("sources", "来源风险"),
    ]
    return '<aside class="report-nav"><strong>选品图鉴</strong><span>产品与关键词优先</span>' + "".join(
        f'<a href="#{anchor}">{label}</a>' for anchor, label in links
    ) + "</aside>"


def display_report_title(title: str) -> str:
    base = strip_md(title).replace("选品研究报告：", "").strip()
    if "合集" in base:
        return "选品研究报告合集"
    if "选品机会图鉴" not in base:
        base = f"{base}选品机会图鉴"
    return base


def hero_title_html(title: str) -> str:
    if title.endswith("选品机会图鉴"):
        prefix = title[: -len("选品机会图鉴")]
        return f"{esc(prefix)}<span class=\"title-accent\">选品机会图鉴</span>"
    if "合集" in title:
        return f"{esc(title)}<span class=\"title-mark\">品 · 词 · 人群</span>"
    return esc(title)


def render_header(title: str, subtitle: str, meta: dict[str, str], report_links: str = "") -> str:
    meta_items = "".join(f"<span>{esc(k)}：{esc(v)}</span>" for k, v in meta.items())
    return f"""
    <header id="overview" class="report-hero">
      <p class="eyebrow">品 · 关键词 · 时间节点</p>
      <h1>{hero_title_html(title)}</h1>
      <p class="hero-copy">{esc(subtitle)}</p>
      <div class="hero-focus">
        <strong>重点品优先</strong>
        <span>关键词包清晰</span>
        <span>赛道 / 人群 / 时间窗口</span>
      </div>
      <div class="meta-line">{meta_items}</div>
      {report_links}
    </header>
    """


def render_page(title: str, subtitle: str, reports: list[Report], products: list[Product], keyword_groups: dict[str, list[str]], out_name: str) -> str:
    stats = stat_counts(products, keyword_groups)
    raw_meta = reports[0].meta if len(reports) == 1 else {
        "生成日期": dt.date.today().isoformat(),
        "目标平台": "小红书为主",
    }
    meta = display_meta_items(raw_meta, products, len(reports))
    report_links = ""
    if len(reports) > 1:
        report_links = '<div class="report-links">' + "".join(
            f'<a href="{esc(slugify(report.path.stem))}.html">{esc(report.title)}</a>' for report in reports
        ) + "</div>"
    body = "\n".join(
        [
            render_header(title, subtitle, meta, report_links),
            render_stat_strip(stats),
            render_product_shelf(products),
            render_keyword_library(keyword_groups),
            render_sector_browser(products),
            render_audience_browser(products),
            render_timeline(products),
            render_opportunity_tiers(products),
            render_sources(reports),
        ]
    )
    return HTML_TEMPLATE.replace("__TITLE__", esc(title)).replace("__BODY__", body).replace("__OUT_NAME__", esc(out_name))


def combined_keyword_groups(reports: list[Report]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for report in reports:
        for group, keywords in report.keyword_groups.items():
            merge_keywords(groups.setdefault(group, []), keywords)
    return groups


HTML_TEMPLATE = r"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <link rel="icon" href="data:,">
  <title>__TITLE__</title>
  <style>
    :root {
      --bg: #f4f3ef;
      --surface: #fffdf8;
      --surface-plain: #ffffff;
      --surface-soft: #eef4ef;
      --text: #171a17;
      --muted: #5f6963;
      --border: #d9ddd5;
      --accent: #0f6b5b;
      --accent-soft: #dceee8;
      --red: #b42318;
      --red-soft: #fde7e3;
      --amber: #9a5c12;
      --amber-soft: #f7ead2;
      --blue: #245b8f;
      --blue-soft: #dfebf7;
      --violet: #5d4a7a;
      --violet-soft: #ece7f3;
      --shadow: 0 18px 42px rgba(26, 34, 30, 0.08);
    }
    * { box-sizing: border-box; }
    html { scroll-behavior: smooth; }
    body {
      margin: 0;
      color: var(--text);
      background:
        linear-gradient(180deg, #f8f7f2 0%, #eef3ef 52%, #f6f3eb 100%);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
      line-height: 1.6;
      text-rendering: optimizeLegibility;
    }
    ::selection {
      color: #fff;
      background: var(--red);
    }
    button, a { -webkit-tap-highlight-color: transparent; }
    button:focus-visible,
    a:focus-visible {
      outline: 3px solid rgba(180, 35, 24, 0.28);
      outline-offset: 3px;
    }
    .page-shell {
      display: grid;
      grid-template-columns: 248px minmax(0, 1fr);
      gap: 34px;
      width: min(1480px, calc(100vw - 48px));
      margin: 0 auto;
      padding: 32px 0 64px;
    }
    .report-nav {
      position: sticky;
      top: 24px;
      height: calc(100vh - 48px);
      padding: 18px;
      border: 1px solid var(--border);
      border-left: 5px solid var(--accent);
      background: rgba(255, 253, 248, 0.9);
      border-radius: 8px;
      box-shadow: var(--shadow);
    }
    .report-nav strong {
      display: block;
      margin-bottom: 4px;
      font-size: 16px;
      line-height: 1.2;
    }
    .report-nav > span {
      display: block;
      margin-bottom: 18px;
      color: var(--red);
      font-size: 12px;
      font-weight: 800;
    }
    .report-nav a {
      display: block;
      padding: 9px 10px;
      margin: 3px 0;
      border-radius: 6px;
      color: var(--muted);
      text-decoration: none;
      font-size: 14px;
    }
    .report-nav a:hover { color: var(--accent); background: var(--accent-soft); }
    .report-main { min-width: 0; }
    .report-hero {
      padding: 52px 54px 42px;
      border: 1px solid var(--border);
      border-top: 7px solid var(--red);
      background: linear-gradient(180deg, #fffdfa 0%, #f8fbf8 100%);
      border-radius: 8px;
      box-shadow: var(--shadow);
    }
    .eyebrow {
      margin: 0 0 10px;
      color: var(--accent);
      font-size: 12px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0;
    }
    h1, h2, h3 { letter-spacing: 0; }
    h1 {
      margin: 0;
      max-width: 980px;
      font-size: 48px;
      line-height: 1.08;
      font-weight: 900;
      text-wrap: balance;
    }
    .title-accent {
      display: inline-block;
      margin-left: 10px;
      color: var(--red);
    }
    .title-mark {
      display: inline-flex;
      margin-left: 12px;
      padding: 5px 10px;
      transform: translateY(-4px);
      border-radius: 999px;
      color: var(--red);
      background: var(--red-soft);
      font-size: 16px;
      font-weight: 900;
      vertical-align: middle;
    }
    h2 {
      margin: 0;
      font-size: 28px;
      line-height: 1.25;
      text-wrap: balance;
    }
    h3 {
      margin: 0;
      font-size: 18px;
      line-height: 1.35;
    }
    .hero-copy {
      max-width: 820px;
      margin: 18px 0 0;
      color: var(--muted);
      font-size: 18px;
      line-height: 1.72;
    }
    .hero-focus {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      margin-top: 22px;
    }
    .hero-focus strong,
    .hero-focus span {
      display: inline-flex;
      align-items: center;
      min-height: 34px;
      padding: 7px 12px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: #fff;
      font-size: 14px;
      font-weight: 800;
    }
    .hero-focus strong {
      color: #fff;
      border-color: var(--red);
      background: var(--red);
    }
    .hero-focus span:nth-child(2) {
      color: var(--accent);
      border-color: #b7d9d1;
      background: var(--accent-soft);
    }
    .hero-focus span:nth-child(3) {
      color: var(--blue);
      border-color: #c7d7e6;
      background: var(--blue-soft);
    }
    .meta-line, .report-links {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: 24px;
    }
    .meta-line span, .report-links a {
      padding: 8px 11px;
      border: 1px solid var(--border);
      border-radius: 999px;
      color: var(--muted);
      background: rgba(255, 255, 255, 0.82);
      font-size: 13px;
      text-decoration: none;
    }
    .stat-strip {
      display: grid;
      grid-template-columns: repeat(5, minmax(0, 1fr));
      gap: 14px;
      margin: 20px 0 12px;
    }
    .stat {
      min-height: 112px;
      padding: 19px 18px;
      border: 1px solid var(--border);
      border-top: 4px solid var(--accent);
      border-radius: 8px;
      background: var(--surface-plain);
      box-shadow: 0 10px 24px rgba(26, 34, 30, 0.05);
    }
    .stat-0 { border-top-color: var(--red); }
    .stat-1 { border-top-color: var(--amber); }
    .stat-2 { border-top-color: var(--accent); }
    .stat-3 { border-top-color: var(--blue); }
    .stat-4 { border-top-color: var(--violet); }
    .stat strong {
      display: block;
      color: var(--red);
      font-size: 34px;
      line-height: 1;
      font-variant-numeric: tabular-nums;
    }
    .stat-1 strong { color: var(--amber); }
    .stat-2 strong { color: var(--accent); }
    .stat-3 strong { color: var(--blue); }
    .stat-4 strong { color: var(--violet); }
    .stat span {
      display: block;
      margin-top: 8px;
      color: var(--muted);
      font-size: 13px;
    }
    .section-block {
      margin-top: 34px;
      padding: 8px 0 0;
      border-top: 1px solid var(--border);
    }
    .section-heading {
      display: grid;
      gap: 9px;
      margin-bottom: 22px;
    }
    .section-heading p:last-child {
      margin: 0;
      max-width: 820px;
      color: var(--muted);
      font-size: 15px;
    }
    .filters {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 10px;
    }
    .filters.compact { margin-bottom: 20px; }
    .filter-button {
      border: 1px solid var(--border);
      background: rgba(255, 255, 255, 0.88);
      color: var(--muted);
      border-radius: 999px;
      padding: 8px 13px;
      cursor: pointer;
      font-size: 13px;
      font-weight: 700;
    }
    .filter-button.active, .filter-button:hover {
      border-color: var(--accent);
      color: var(--accent);
      background: var(--accent-soft);
    }
    .filter-button[data-filter-value="A 必搜"].active,
    .filter-button[data-filter-value="A 必搜"]:hover {
      border-color: var(--red);
      color: var(--red);
      background: var(--red-soft);
    }
    .product-grid {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 16px;
    }
    .product-card {
      display: flex;
      min-height: 306px;
      flex-direction: column;
      gap: 13px;
      padding: 20px;
      border: 1px solid var(--border);
      border-top: 5px solid var(--accent);
      border-radius: 8px;
      background: var(--surface-plain);
      box-shadow: 0 12px 28px rgba(26, 34, 30, 0.06);
    }
    .priority-card-a {
      border-top-color: var(--red);
      background: linear-gradient(180deg, #fffefe 0%, #fff7f5 100%);
    }
    .priority-card-a-minus {
      border-top-color: var(--amber);
      background: linear-gradient(180deg, #ffffff 0%, #fffaf0 100%);
    }
    .priority-card-b-plus, .priority-card-b { border-top-color: var(--accent); }
    .priority-card-c { border-top-color: #9c7b6f; }
    .product-card[hidden] { display: none; }
    .card-topline {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
    }
    .priority, .sector-pill {
      display: inline-flex;
      align-items: center;
      min-height: 27px;
      padding: 4px 9px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 700;
    }
    .sector-pill { color: var(--muted); background: var(--surface-soft); }
    .priority-a { color: #fff; background: var(--red); }
    .priority-a-minus { color: #6d3900; background: var(--amber-soft); }
    .priority-b-plus, .priority-b { color: #0f5b4c; background: var(--accent-soft); }
    .priority-c { color: #7d2b20; background: #f3ddd9; }
    .product-card h3 {
      color: var(--text);
      font-size: 20px;
      line-height: 1.34;
      font-weight: 850;
      text-wrap: balance;
    }
    .meta-grid {
      display: grid;
      gap: 7px;
    }
    .meta-grid p, .channel-line, .risk-line, .product-note {
      margin: 0;
      color: var(--muted);
      font-size: 13.5px;
      line-height: 1.58;
    }
    .meta-grid span,
    .channel-line span,
    .risk-line span,
    .product-note span {
      display: inline-block;
      min-width: 44px;
      margin-right: 4px;
      color: var(--text);
      font-weight: 700;
    }
    .product-note {
      padding-top: 2px;
      color: #4e5a54;
    }
    .product-note span { color: var(--accent); }
    .risk-line { color: var(--red); }
    .risk-line span { color: var(--red); }
    .keyword-label {
      margin: 2px 0 -5px;
      color: var(--red);
      font-size: 12px;
      font-weight: 900;
    }
    .keyword-row {
      display: flex;
      flex-wrap: wrap;
      gap: 7px 8px;
    }
    .keyword-row.secondary { min-height: 0; }
    .chip {
      border: 1px solid #bed9d2;
      border-radius: 999px;
      padding: 6px 9px;
      background: #f4fbf8;
      color: #0d5c4d;
      font-size: 12.5px;
      line-height: 1.35;
      cursor: pointer;
      font-weight: 700;
    }
    .chip.muted {
      border-color: var(--border);
      color: var(--muted);
      background: #fff;
    }
    .chip.copied {
      color: #fff;
      background: var(--accent);
      border-color: var(--accent);
    }
    .keyword-library, .timeline-grid, .tier-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 16px;
    }
    .keyword-group, .timeline-block, .tier-card {
      padding: 20px;
      border: 1px solid var(--border);
      border-top: 4px solid var(--accent);
      border-radius: 8px;
      background: var(--surface-plain);
      box-shadow: 0 10px 24px rgba(26, 34, 30, 0.05);
    }
    .keyword-group h3, .timeline-block h3, .tier-card h3 { margin-bottom: 12px; }
    .tier-card.priority-a {
      color: var(--text);
      border-top-color: var(--red);
      background: linear-gradient(180deg, #fffefe 0%, #fff8f6 100%);
    }
    .tier-card.priority-a-minus {
      color: var(--text);
      border-top-color: var(--amber);
      background: linear-gradient(180deg, #ffffff 0%, #fffaf0 100%);
    }
    .tier-card.priority-b-plus,
    .tier-card.priority-b {
      color: var(--text);
      border-top-color: var(--accent);
      background: var(--surface-plain);
    }
    .tier-card.priority-c {
      color: var(--text);
      border-top-color: #9c7b6f;
      background: #fffafa;
    }
    .tier-card.priority-a h3 { color: var(--red); }
    .tier-card.priority-a-minus h3 { color: var(--amber); }
    .timeline-product {
      display: grid;
      gap: 3px;
      padding: 10px 0;
      border-top: 1px solid var(--border);
    }
    .timeline-product:first-of-type { border-top: 0; }
    .timeline-product span, .tier-card li span {
      color: var(--muted);
      font-size: 12px;
    }
    .tier-card ul {
      margin: 0;
      padding: 0;
      list-style: none;
    }
    .tier-card li {
      display: grid;
      gap: 2px;
      padding: 9px 0;
      border-top: 1px solid var(--border);
    }
    .tier-card li:first-child { border-top: 0; }
    .table-wrap {
      overflow-x: auto;
      border: 1px solid var(--border);
      border-radius: 8px;
      background: var(--surface-plain);
      box-shadow: 0 10px 24px rgba(26, 34, 30, 0.05);
    }
    table {
      width: 100%;
      min-width: 920px;
      border-collapse: separate;
      border-spacing: 0;
      background: var(--surface-plain);
    }
    th, td {
      vertical-align: top;
      border-bottom: 1px solid var(--border);
      padding: 15px 18px;
      text-align: left;
      font-size: 14px;
      line-height: 1.65;
    }
    th {
      color: var(--text);
      font-weight: 850;
      background: #f5f7f3;
    }
    thead th {
      border-bottom: 2px solid #c9d1cb;
      color: #28322d;
      background: #eef4ef;
    }
    tbody tr:nth-child(even) td,
    tbody tr:nth-child(even) th {
      background: #fbfcfa;
    }
    tbody tr:last-child td,
    tbody tr:last-child th {
      border-bottom: 0;
    }
    th:first-child,
    td:first-child {
      width: 20%;
      min-width: 170px;
    }
    td .chip { margin: 3px; }
    .toast {
      position: fixed;
      left: 50%;
      bottom: 24px;
      transform: translateX(-50%);
      padding: 10px 14px;
      border-radius: 999px;
      color: #fff;
      background: var(--accent);
      opacity: 0;
      pointer-events: none;
      transition: opacity .16s ease;
    }
    .toast.show { opacity: 1; }
    @media print {
      body { background: #fff; }
      .page-shell {
        display: block;
        width: 100%;
        padding: 0;
      }
      .report-nav,
      .filters,
      .toast {
        display: none;
      }
      .report-hero,
      .product-card,
      .keyword-group,
      .timeline-block,
      .tier-card,
      .table-wrap {
        box-shadow: none;
      }
      .product-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
    @media (max-width: 1180px) {
      .page-shell { grid-template-columns: 1fr; }
      .report-nav { position: static; height: auto; }
      .product-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
    @media (max-width: 760px) {
      .page-shell { width: min(100% - 24px, 720px); padding-top: 12px; }
      .report-hero { padding: 30px 24px; }
      .section-block { padding-top: 22px; }
      h1 { font-size: 34px; }
      .title-accent { margin-left: 0; }
      .stat-strip, .product-grid, .keyword-library, .timeline-grid, .tier-grid {
        grid-template-columns: 1fr;
      }
    }
  </style>
</head>
<body>
  <div class="page-shell">
    __NAV__
    <main class="report-main">__BODY__</main>
  </div>
  <div class="toast" role="status" aria-live="polite">已复制关键词</div>
  <script>
    const state = { priority: '全部', sector: '全部' };
    const toast = document.querySelector('.toast');
    async function copyText(value) {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(value);
        return;
      }
      const textarea = document.createElement('textarea');
      textarea.value = value;
      textarea.setAttribute('readonly', '');
      textarea.style.position = 'fixed';
      textarea.style.opacity = '0';
      document.body.appendChild(textarea);
      textarea.select();
      document.execCommand('copy');
      textarea.remove();
    }
    document.querySelectorAll('.chip').forEach((chip) => {
      chip.addEventListener('click', async () => {
        const value = chip.dataset.copy || chip.textContent.trim();
        try {
          await copyText(value);
          chip.classList.add('copied');
          toast.classList.add('show');
          setTimeout(() => chip.classList.remove('copied'), 700);
          setTimeout(() => toast.classList.remove('show'), 900);
        } catch (err) {
          console.warn('copy failed', err);
        }
      });
    });
    function applyFilters() {
      document.querySelectorAll('.product-card').forEach((card) => {
        const priorityOk = state.priority === '全部' || card.dataset.priority === state.priority;
        const sectorOk = state.sector === '全部' || card.dataset.sector === state.sector;
        card.hidden = !(priorityOk && sectorOk);
      });
    }
    document.querySelectorAll('.filter-button').forEach((button) => {
      button.addEventListener('click', () => {
        const type = button.dataset.filterType;
        const value = button.dataset.filterValue;
        state[type] = value;
        document.querySelectorAll(`.filter-button[data-filter-type="${type}"]`).forEach((item) => {
          item.classList.toggle('active', item === button);
        });
        applyFilters();
      });
    });
  </script>
</body>
</html>
"""


def render_html_document(content: str) -> str:
    return content.replace("__NAV__", render_nav())


def write_report(report: Report, out_dir: Path) -> Path:
    title = display_report_title(report.title)
    page = render_page(
        title,
        report_subtitle(report.products, report.meta),
        [report],
        report.products,
        report.keyword_groups,
        slugify(report.path.stem),
    )
    html_path = out_dir / f"{slugify(report.path.stem)}.html"
    html_path.write_text(render_html_document(page), encoding="utf-8")
    return html_path


def write_index(reports: list[Report], out_dir: Path) -> Path:
    products = aggregate_products(reports)
    keyword_groups = combined_keyword_groups(reports)
    if len(reports) == 1:
        title = display_report_title(reports[0].title)
        subtitle = report_subtitle(products, reports[0].meta)
    else:
        title = "选品研究报告合集"
        subtitle = report_subtitle(products, {"时间范围": "合集"}, len(reports))
    page = render_page(
        title,
        subtitle,
        reports,
        products,
        keyword_groups,
        "index",
    )
    html_path = out_dir / "index.html"
    html_path.write_text(render_html_document(page), encoding="utf-8")
    return html_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate static HTML from xuan-pin research markdown.")
    parser.add_argument("reports", nargs="+", type=Path, help="Markdown report path(s)")
    parser.add_argument("--out", type=Path, required=True, help="Output directory")
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    reports = [parse_report(path) for path in args.reports]
    for report in reports:
        path = write_report(report, args.out)
        print(path)
    index = write_index(reports, args.out)
    print(index)


if __name__ == "__main__":
    main()
