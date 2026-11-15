"""从 LawCodex 法规库取劳动法 / 海关法原文，按章入库。

LawCodex 的文件是带 YAML 头的 Markdown，正文是法条英文/法文/葡文原文，路径形如
`acts/2015/act-15-the-employment-amendment.md`。这里只取与主题相关的正文法案（优先非修订案），
按提交版本固定链接，避免内容漂移。
"""

import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import quote

import httpx
from sqlalchemy.orm import Session

from sqlalchemy import select

from . import knowledge_ingest
from ..models import KnowledgeDocument

CATALOG = Path(__file__).resolve().parents[1] / "data" / "legal_catalog.json"
# 只要主体法：机构法、税率表、修订案、税务激励这类噪音排除
NOISE = re.compile(r"amend|tariff|schedule|petroleum|laborator|accredit|chemistry|incentive|"
                   r"conformity|maritime|disabled|council-of-nigeria|court|rules", re.I)
PRINCIPAL = {
    "labor": re.compile(r"(labour|labor|employment)[-_ ]?(code|act)", re.I),
    "customs": re.compile(r"customs[-_ ](and[-_ ]excise[-_ ])?(act|management|code)", re.I),
}
PATTERNS = {
    "labor": re.compile(r"labour|labor|employment|travail|trabalho", re.I),
    "customs": re.compile(r"customs|douane|alfandega|aduaneiro|tariff|excise", re.I),
}
FRONT = re.compile(r"^---\n(.*?)\n---\n", re.S)
FIELD = re.compile(r'^(\w+):\s*"?([^"\n]*)"?\s*$', re.M)


def load(iso: str) -> dict:
    return json.loads(CATALOG.read_text(encoding="utf-8"))[iso]


def raw_url(entry: dict, path: str) -> str:
    owner, repo = entry["repository"].rstrip("/").split("/")[-2:]
    return f"https://raw.githubusercontent.com/{owner}/{repo}/{entry['revision']}/{quote(path)}"


def blob_url(entry: dict, path: str) -> str:
    return f"{entry['repository']}/blob/{entry['revision']}/{quote(path)}"


def parse_meta(text: str) -> tuple[dict, str]:
    match = FRONT.match(text)
    if not match:
        return {}, text
    meta = dict(FIELD.findall(match.group(1)))
    return meta, text[match.end():]


def pick(paths: list[str], topic: str, limit: int) -> list[str]:
    """先按主体法 + 去噪挑；挑不出来再放宽（有些国家的库只有修订案）。"""
    strict = [path for path in paths if PATTERNS[topic].search(path) and not NOISE.search(path)]
    pool = strict or [path for path in paths if PATTERNS[topic].search(path)]
    principal = [path for path in pool if PRINCIPAL[topic].search(Path(path).stem)]
    ordered = sorted(principal or pool, key=lambda path: -_year(path))
    return ordered[:limit]


def _year(path: str) -> int:
    for part in Path(path).parts:
        if part.isdigit() and len(part) == 4:
            return int(part)
    return 0


def fetch(url: str) -> str:
    with httpx.Client(timeout=40, follow_redirects=True, headers={"User-Agent": "GuardBot/0.1"}) as client:
        response = client.get(url)
        response.raise_for_status()
        return response.text


def import_country(session: Session, iso: str, *, topics=("labor", "customs"), limit: int = 3,
                   dry_run: bool = False) -> list[dict]:
    entry = load(iso)
    rows = []
    for topic in topics:
        for path in pick(entry["paths"], topic, limit):
            url = raw_url(entry, path)
            try:
                text = fetch(url)
            except httpx.HTTPError as exc:
                rows.append({"country": iso, "topic": topic, "path": path, "status": "failed", "reason": str(exc)[:120]})
                continue
            meta, body = parse_meta(text)
            if len(body.strip()) < knowledge_ingest.MIN_SECTION:
                rows.append({"country": iso, "topic": topic, "path": path, "status": "empty"})
                continue
            title = (meta.get("title") or Path(path).stem)[:200]
            identifier = meta.get("identifier", "")
            if session.scalar(select(KnowledgeDocument.id).where(
                    KnowledgeDocument.country == iso, KnowledgeDocument.title.like(f"{title[:60]}%"))):
                rows.append({"country": iso, "topic": topic, "path": path, "status": "skipped", "reason": "同标题已入库"})
                continue
            year = meta.get("year", "")
            temp = _write_temp(text)
            try:
                result = knowledge_ingest.ingest(
                    session, temp, country=iso, kind="statute",
                title=f"{title}（{identifier}）" if identifier else title,
                authority="LawCodex 法规库（原文出处见文件头 source）",
                url=blob_url(entry, path), version=f"{year} · {entry['revision'][:7]}",
                    language=meta.get("language", "en"), dry_run=dry_run,
                )
            finally:
                Path(temp).unlink(missing_ok=True)
            session.flush()
            _force_topic(session, result, topic)
            rows.append({"country": iso, "topic": topic, "path": path, **result})
    if not dry_run:
        session.commit()
    return rows


def _force_topic(session: Session, result: dict, topic: str) -> None:
    """法条整体按请求的主题归类，一条劳动法不会被拆成一半税务。"""
    document_id = result.get("document_id")
    if not document_id:
        return
    from ..models import KnowledgeSection
    from sqlalchemy import select

    for section in session.scalars(select(KnowledgeSection).where(KnowledgeSection.document_id == document_id)):
        section.topic = topic


def _write_temp(text: str) -> str:
    import tempfile

    handle = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8")
    handle.write(text)
    handle.close()
    return handle.name
