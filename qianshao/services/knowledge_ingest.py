"""把 PDF / HTML 资料切成可检索、可引用的段落，写入知识库。

两层结构：
- 文档层 `knowledge_documents`：一份原文一行，存哈希、来源、版本、页数，同一份文件重复导入会被跳过。
- 段落层 `knowledge_sections`：按章节和长度切开的片段，带页码和主题，回答时用它做引用。

切分不追求"读懂"，只保证：每段都能回溯到哪份文件、第几页；主题分类用关键词打分，宁可归到"法律"也不留空。
"""

import hashlib
import json
import re
from bisect import bisect_right
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import ROOT, get_settings
from ..models import KnowledgeClause, KnowledgeDocument, KnowledgeSection

DATA_DIR = ROOT / "data" / "knowledge"
MAX_SECTION = 1300  # 单段上限，太大不利于检索和引用
MIN_SECTION = 60

TOPIC_KEYWORDS = {
    "tax": {"增值税": 4, "所得税": 4, "预提": 4, "税率": 4, "纳税": 4, "征税": 3, "税务": 3, "发票": 3, "税": 1,
            "value added tax": 4, "income tax": 4, "withholding": 4, "taxable": 3, "corporate tax": 4,
            "impôt": 3, "imposto": 3},
    "labor": {"劳动": 3, "用工": 3, "雇员": 4, "员工": 3, "工资": 3, "薪酬": 3, "社保": 4, "社会保险": 4, "工会": 3,
              "解雇": 3, "年假": 3, "工作许可": 4, "签证": 2,
              "labour": 3, "labor": 3, "employment": 3, "employee": 3, "wage": 3, "salary": 3, "dismissal": 4,
              "trade union": 3, "annual leave": 4, "work permit": 4, "travail": 3, "salaire": 3, "licenciement": 4,
              "trabalho": 3, "salário": 3, "empregado": 3},
    "customs": {"海关": 4, "报关": 4, "清关": 4, "原产地": 4, "检验检疫": 4, "进出口": 3, "进口": 2, "出口": 2, "关税": 3,
                "customs": 4, "tariff": 4, "excise": 3, "clearance": 3, "rules of origin": 4, "importation": 2,
                "douane": 4, "alfandega": 4, "aduaneiro": 4},
    "law": {"公司法": 4, "注册": 3, "设立": 3, "投资": 2, "土地": 3, "合同": 2, "许可": 2, "环保": 3, "争议": 3,
            "仲裁": 3, "合规": 3, "股权": 3, "法律": 3, "法规": 3},
}
MIN_TOPIC_HITS = {"tax": 3, "labor": 2, "customs": 2, "law": 3}
# 国别指南前半本讲国情（历史、地理、人口、政治、经济），不是法规，单独归类，避免把"法律"格填满噪音
GENERAL_HEADINGS = ("发展简史", "自然环境", "自然资源", "气候", "人口", "行政区划", "政治环境", "社会文化",
                    "民俗", "节日", "教育", "医疗卫生", "基础设施", "经济发展", "经济概况", "金融环境", "证券市场",
                    "对外贸易", "双边经贸", "投资环境", "生活成本", "签证入境")
HEADING = re.compile(
    r"(?m)^(?:#{1,6}\s*)?("
    r"第[一二三四五六七八九十百零]+[章节]"
    r"|[一二三四五六七八九十]+、"
    r"|（[一二三四五六七八九十]+）"
    r"|\d{1,2}(?:\.\d{1,2}){1,3}[\s、.]"
    r"|附录[\s\S]{0,20}$"
    r"|附件[\s\S]{0,20}$"
    r"|Part\s+[IVX\d]+"
    r"|Chapter\s+\d+"
    r"|Section\s+\d+"
    r"|Article\s+\d+"
    r"|SCHEDULE\b"
    r")"
)
NOISE = re.compile(r"^(?:[-—–\s]*\d{1,4}[-—–\s]*|对外投资合作国别（地区）指南.*|中国居民赴.*投资税收指南.*)$")
SENTENCE = re.compile(r"(?<=[。！？；])")


def _norm(text: str) -> str:
    text = text.replace("\u3000", " ").replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


HEADING_TOPIC = {
    "labor": ("劳动", "用工", "就业", "社保", "工会", "人力资源", "labour", "labor", "employment"),
    "customs": ("海关", "进出口", "贸易管理", "关税", "检验检疫", "贸易法规", "customs", "tariff", "excise"),
}


def classify(text: str, heading: str = "") -> str:
    """按关键词加权重算密度定主题；命中不够就归 general（不是法律内容，不进覆盖率统计）。

    章节标题的指向性比正文密度更可靠：标题写"劳动就业法规"的段落即使满篇"投资""公司"，也算用工。
    """
    if heading:
        if any(hint in heading for hint in GENERAL_HEADINGS):
            return "general"
        for topic, hints in HEADING_TOPIC.items():
            if any(hint.lower() in heading.lower() for hint in hints):
                return topic
    size = max(len(text), 1)
    best, best_score = "general", 0.0
    for topic, words in TOPIC_KEYWORDS.items():
        hits = sum(text.count(word) for word in words)
        if hits < MIN_TOPIC_HITS[topic]:
            continue
        score = sum(text.count(word) * weight for word, weight in words.items()) * 100 / size
        if score > best_score:
            best, best_score = topic, score
    return best


def _looks_like_toc(block: str) -> bool:
    """目录页：大量点线引导符，或大半行以页码结尾。"""
    lines = [line for line in block.split("\n") if line.strip()]
    if not lines:
        return False
    dotted = sum(1 for line in lines if line.count(".") >= 3 or "…" in line)
    paged = sum(1 for line in lines if re.search(r"\s\d{1,3}$", line))
    leaders = len(re.findall(r"\.{4,}|…{2,}", block))
    return leaders >= 3 or (len(lines) >= 4 and (dotted / len(lines) > 0.5 or paged / len(lines) > 0.6))


def _heading_of(block: str) -> str:
    """只有短、无句末标点、像标题的首行才当标题，避免把正文第一句当章节名。"""
    first = block.split("\n", 1)[0].lstrip("#").strip()
    if not (3 <= len(first) <= 46):
        return ""
    if re.search(r"[。！？；]$", first) or first.count("，") >= 2:
        return ""
    if HEADING.match(first):
        return first
    if re.fullmatch(r"[\u4e00-\u9fffA-Za-z（）() 、·\-0-9]{3,46}", first) and not re.search(r"[，。；：]", first):
        return first
    return ""


def page_texts(data: bytes, suffix: str) -> tuple[list[str], int]:
    """返回每页正文和页数。PDF 按页抽；HTML 先抽正文当作一页。"""
    if suffix == ".pdf":
        import io

        try:
            from pypdf import PdfReader
        except ImportError as exc:  # 纯 Python 依赖，装一次即可
            raise SystemExit("缺少 pypdf，请先安装：uv pip install --python ../.venv/bin/python pypdf") from exc

        reader = PdfReader(io.BytesIO(data))
        return [_norm(page.extract_text() or "") for page in reader.pages], len(reader.pages)
    if suffix in (".md", ".txt"):
        text = data.decode("utf-8", "ignore")
        text = re.sub(r"^---\n.*?\n---\n", "", text, flags=re.S)  # 去掉 YAML 头
        return [_norm(text)], 1
    html = data.decode("utf-8", "ignore")
    from lxml import html as lxml_html

    tree = lxml_html.fromstring(html)
    blocks = tree.xpath("//h1|//h2|//h3|//h4|//h5|//h6|//p|//li|//td|//div[not(.//*)]")
    lines, previous = [], None
    for element in blocks:
        line = " ".join("".join(element.itertext()).split())
        if line and line != previous:
            lines.append(line)
            previous = line
    extracted = "\n".join(lines)
    if len(lines) < 3:  # 列表式页面没有明显的段落结构，交给正文抽取
        try:
            import trafilatura

            extracted = trafilatura.extract(html, include_comments=False, include_tables=True) or extracted
        except Exception:
            pass
    return [_norm(extracted)], 1


def split_sections(text: str) -> list[tuple[int, str]]:
    """按章节标题切；单段过长再按句子切，保证每段可单独引用。返回 (起始偏移, 正文)。"""
    marks = [match.start() for match in HEADING.finditer(text)]
    starts = sorted({0, *marks})
    blocks: list[tuple[int, str]] = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(text)
        block = text[start:end].strip()
        if block:
            blocks.append((start, block))
    pieces: list[tuple[int, str]] = []
    for start, block in blocks:
        if len(block) <= MAX_SECTION:
            pieces.append((start, block))
            continue
        buffer, buffer_start, cursor = "", start, 0
        for sentence in [part for part in SENTENCE.split(block) if part.strip()]:
            if len(buffer) + len(sentence) > MAX_SECTION and len(buffer) >= MIN_SECTION:
                pieces.append((buffer_start, buffer.strip()))
                buffer_start = start + cursor
                buffer = ""
            buffer += sentence
            cursor += len(sentence)
        if buffer.strip():
            pieces.append((buffer_start, buffer.strip()))
    merged = _merge_small(pieces)
    hard: list[tuple[int, str]] = []
    for start, block in merged:
        if len(block) <= MAX_SECTION * 1.6:
            hard.append((start, block))
            continue
        for offset in range(0, len(block), MAX_SECTION):
            piece = block[offset:offset + MAX_SECTION]
            if len(piece) >= MIN_SECTION or not hard:
                hard.append((start + offset, piece))
    return hard


def _merge_small(pieces: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """太短的段落并到下一段（没有下一段就并到上一段），避免把一句话的条款丢掉。"""
    merged: list[tuple[int, str]] = []
    carry: tuple[int, str] | None = None
    for start, block in pieces:
        if carry is not None:
            start, block = carry[0], carry[1] + "\n" + block
            carry = None
        if len(block) < MIN_SECTION:
            carry = (start, block)
        else:
            merged.append((start, block))
    if carry is not None:
        if merged:
            merged[-1] = (merged[-1][0], merged[-1][1] + "\n" + carry[1])
        else:
            merged.append(carry)
    return merged


def _page_of(offset: int, offsets: list[int]) -> int:
    return bisect_right(offsets, offset)


def extract_sections(pages: list[str]) -> list[dict]:
    """每页拼成全文，记录页起点，再按章节切分并回填页码。"""
    offsets, cursor, text = [0], 0, ""
    for index, page in enumerate(pages):
        offsets.append(cursor + len(page) + 1)
        text += page + ("\n" if index < len(pages) - 1 else "")
        cursor = len(text)
    rows = []
    for position, block in split_sections(text):
        if _looks_like_toc(block):
            continue
        page_from = _page_of(position, offsets)
        page_to = _page_of(position + len(block), offsets)
        heading = _heading_of(block)
        rows.append({
            "heading": heading,
            "body": block,
            "chars": len(block),
            "page_from": max(1, page_from),
            "page_to": max(1, page_to),
            "topic": classify(block, heading),
        })
    return rows


def _suffix(source: str) -> str:
    path = urlsplit(source).path if source.startswith(("http://", "https://")) else source
    return Path(path).suffix.lower() or ".bin"


def load_source(source: str) -> bytes:
    if source.startswith(("http://", "https://")):
        with httpx.Client(timeout=get_settings().request_timeout, follow_redirects=True,
                          headers={"User-Agent": get_settings().user_agent}) as client:
            response = client.get(source)
            response.raise_for_status()
            return response.content
    return Path(source).expanduser().read_bytes()


def ingest(session: Session, source: str, *, country: str, kind: str = "guide", title: str = "",
           authority: str = "", url: str = "", version: str = "", published_on: date | None = None,
           language: str = "zh", dry_run: bool = False) -> dict:
    """导入一份资料。同一份文件（按 sha256）只入一次；dry_run 只解析不落库。"""
    data = load_source(source)
    digest = hashlib.sha256(data).hexdigest()
    existing = session.scalar(select(KnowledgeDocument).where(KnowledgeDocument.sha256 == digest))
    if existing is not None:
        return {"status": "skipped", "reason": "已导入", "document_id": existing.id, "sections": existing.sections,
                "title": existing.title}
    pages, page_count = page_texts(data, _suffix(source))
    rows = extract_sections(pages)
    if dry_run:
        return {"status": "dry-run", "pages": page_count, "sections": len(rows),
                "topics": _count_topics(rows), "chars": sum(row["chars"] for row in rows)}
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    suffix = _suffix(source)
    path = DATA_DIR / f"{digest[:16]}{suffix if suffix in ('.pdf', '.html', '.htm', '.md', '.txt') else '.pdf'}"
    if not path.exists():
        path.write_bytes(data)
    try:
        stored = str(path.relative_to(ROOT))
    except ValueError:  # 测试里会把 DATA_DIR 指到临时目录
        stored = str(path)
    document = KnowledgeDocument(
        country=country, title=(title or Path(source).stem)[:240], authority=authority[:160], kind=kind,
        language=language, url=(url or (source if source.startswith("http") else ""))[:1200], version=version[:80],
        published_on=published_on, sha256=digest, local_path=stored, pages=page_count,
        sections=len(rows), status="parsed",
    )
    session.add(document)
    session.flush()
    session.add_all([KnowledgeSection(document_id=document.id, country=country, topic=row["topic"],
                                      heading=row["heading"], body=row["body"], chars=row["chars"],
                                      page_from=row["page_from"], page_to=row["page_to"]) for row in rows])
    return {"status": "parsed", "document_id": document.id, "pages": page_count, "sections": len(rows),
            "topics": _count_topics(rows), "chars": sum(row["chars"] for row in rows), "path": str(path)}


def _count_topics(rows: list[dict]) -> dict:
    counts: dict = {}
    for row in rows:
        counts[row["topic"]] = counts.get(row["topic"], 0) + 1
    return dict(sorted(counts.items(), key=lambda item: -item[1]))


def ingest_manifest(session: Session, manifest: Path, *, dry_run: bool = False) -> list[dict]:
    entries = json.loads(Path(manifest).read_text(encoding="utf-8"))
    results = []
    for entry in entries:
        published = entry.get("published_on")
        results.append(ingest(
            session, entry["source"], country=entry["country"], kind=entry.get("kind", "guide"),
            title=entry.get("title", ""), authority=entry.get("authority", ""), url=entry.get("url", ""),
            version=entry.get("version", ""), language=entry.get("language", "zh"),
            published_on=date.fromisoformat(published) if published else None, dry_run=dry_run,
        ) | {"source": entry["source"], "country": entry["country"]})
    if not dry_run:
        session.commit()
    return results


def reclassify(session: Session) -> dict:
    """按当前规则重算所有段落的主题（不重新下载、不改正文）。"""
    before: dict = {}
    after: dict = {}
    changed = 0
    for section in session.scalars(select(KnowledgeSection)).all():
        before[section.topic] = before.get(section.topic, 0) + 1
        topic = classify(section.body, section.heading or "")
        if topic != section.topic:
            section.topic = topic
            changed += 1
        after[topic] = after.get(topic, 0) + 1
    return {"changed": changed, "before": before, "after": after}


def coverage(session: Session, countries: list[tuple[str, str]], topics: tuple[str, ...] = ("law", "tax", "labor", "customs")) -> dict:
    """12 国 × 主题的覆盖矩阵：文档数、段落数、人工条目数。"""
    documents = dict(session.execute(
        select(KnowledgeDocument.country, func.count()).group_by(KnowledgeDocument.country)).all())
    sections = dict(session.execute(
        select(KnowledgeSection.country, func.count()).group_by(KnowledgeSection.country)).all())
    clauses = dict(session.execute(
        select(KnowledgeClause.country, func.count()).group_by(KnowledgeClause.country)).all())
    cells = {}
    for iso, zh in countries:
        row = {}
        for topic in topics:
            docs = session.scalar(select(func.count()).select_from(KnowledgeDocument).where(
                KnowledgeDocument.country == iso, KnowledgeDocument.kind.in_(_kinds_for(topic)))) or 0
            secs = session.scalar(select(func.count()).select_from(KnowledgeSection).where(
                KnowledgeSection.country == iso, KnowledgeSection.topic == topic)) or 0
            cards = session.scalar(select(func.count()).select_from(KnowledgeClause).where(
                KnowledgeClause.country == iso, KnowledgeClause.topic == topic)) or 0
            row[topic] = {"documents": docs, "sections": secs, "cards": cards}
        cells[iso] = {"country_zh": zh, "documents": documents.get(iso, 0), "sections": sections.get(iso, 0),
                      "cards": clauses.get(iso, 0), "cells": row}
    return {"countries": countries, "topics": topics, "cells": cells}


def _kinds_for(topic: str) -> tuple[str, ...]:
    return {"tax": ("tax_guide", "statute", "gazette"), "law": ("guide", "statute", "gazette"),
            "labor": ("guide", "statute", "gazette"), "customs": ("guide", "statute", "gazette")}.get(topic, ("guide",))
