"""正文抽取与文本清洗。"""

import hashlib
import json
import re
from datetime import date, datetime

import lxml.html
import trafilatura

_WS = re.compile(r"\s+")


def clean_text(text: str) -> str:
    return _WS.sub(" ", text or "").strip()


def strip_html(text: str) -> str:
    if not text:
        return ""
    if "<" not in text:
        return clean_text(text)
    try:
        return clean_text(lxml.html.fromstring(text).text_content())
    except (lxml.etree.ParserError, ValueError):
        return clean_text(re.sub(r"<[^>]+>", " ", text))


def content_hash(text: str) -> str:
    """用于识别转载：取正文前 2000 字归一后的哈希。"""
    return hashlib.sha1(clean_text(text).lower()[:2000].encode()).hexdigest() if text else ""


def extract_html(html: str, url: str) -> dict | None:
    raw = trafilatura.extract(html, url=url, output_format="json", with_metadata=True,
                              include_comments=False, favor_precision=True)
    if not raw:
        return None
    data = json.loads(raw)
    published = None
    if data.get("date"):
        try:
            published = datetime.fromisoformat(data["date"][:10])
        except ValueError:
            published = None
    return {
        "title": clean_text(data.get("title") or ""),
        "text": (data.get("text") or "").strip(),
        "published_at": published,
        "language": data.get("language") or "",
    }


# ---------------------------------------------------------------- 文中明确日期
_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
    "janvier": 1, "fevrier": 2, "février": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
    "aout": 8, "août": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12, "décembre": 12,
}
_M = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DATE_PATTERNS = [
    (re.compile(rf"\b(\d{{1,2}})(?:er)?\s+({_M})\s+(\d{{4}})\b", re.IGNORECASE), ("d", "m", "y")),
    (re.compile(rf"\b({_M})\s+(\d{{1,2}}),?\s+(\d{{4}})\b", re.IGNORECASE), ("m", "d", "y")),
    (re.compile(r"(\d{4})年(\d{1,2})月(\d{1,2})日"), ("y", "m", "d")),
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), ("y", "m", "d")),
]


def explicit_date(text: str, not_after: date | None = None) -> date | None:
    """导语里第一个完整日期。用于识别「旧闻新报」：报道今天发、事件发生在几年前。"""
    found: list[tuple[int, date]] = []
    for pattern, order in _DATE_PATTERNS:
        for m in pattern.finditer(text):
            parts = dict(zip(order, m.groups()))
            try:
                month = int(parts["m"]) if parts["m"].isdigit() else _MONTHS[parts["m"].lower()]
                d = date(int(parts["y"]), month, int(parts["d"]))
            except (KeyError, ValueError):
                continue
            if not_after and d > not_after:
                continue
            found.append((m.start(), d))
    return min(found)[1] if found else None
