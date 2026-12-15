"""访客资讯：仅显式公开的信源，逐字段投影，不复用带项目或研判信息的内部接口。"""

from datetime import date, timedelta, timezone
from ipaddress import ip_address
import re
from hashlib import sha256
from typing import Literal
from urllib.parse import parse_qsl, urlsplit, urlunsplit

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_session, utcnow
from ..models import Article, Source
from ..taxonomy import COUNTRY_ZH

router = APIRouter(prefix="/api/public", tags=["公开资讯"])


def public_link(value: str) -> str | None:
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").lower()
        if (parsed.scheme not in ("http", "https") or parsed.username or parsed.password
                or not host or "." not in host or parsed.port not in (None, 80, 443)
                or host.endswith((".local", ".internal", ".localhost"))):
            return None
        try:
            if not ip_address(host).is_global:
                return None
        except ValueError:
            # 浏览器会把 127.1、0x7f.0.0.1 等简写地址解析为本机 IP。
            suffix = host.rsplit(".", 1)[-1]
            if not suffix.isalpha() and not suffix.startswith("xn--"):
                return None
        if any(any(secret in key.lower() for secret in ("token", "key", "password", "signature", "secret", "credential"))
               for key, _ in parse_qsl(parsed.query)):
            return None
        return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, parsed.query, ""))
    except (TypeError, ValueError):
        return None


@router.get("/news")
def public_news(response: Response, limit: int = Query(48, ge=1, le=60), session: Session = Depends(get_session)):
    sources = session.scalars(select(Source).where(Source.enabled.is_(True), Source.public_listing.is_(True),
                                                   Source.kind.in_(("rss", "worldbank")))).all()
    visible = {source.id: source for source in sources if public_link(source.url)}
    since = utcnow() - timedelta(days=30)
    items = []
    if visible:
        news_sources = [key for key, source in visible.items() if source.kind == "rss"]
        rows = session.scalars(select(Article).where(Article.source_id.in_(news_sources), Article.relevant.is_(True),
                                                    func.coalesce(Article.published_at, Article.fetched_at) >= since)
                               .order_by(func.coalesce(Article.published_at, Article.fetched_at).desc(), Article.id.desc())
                               .limit(240)).all()
        for article in rows:
            url = public_link(article.url)
            if not url or not article.title.strip():
                continue
            source = visible[article.source_id]
            labels = article.labels if isinstance(article.labels, dict) else {}
            country = labels.get("primary_country")
            country = country if isinstance(country, str) and country in COUNTRY_ZH else source.country_hint
            country = country if country in COUNTRY_ZH else ""
            translated = labels.get("title_zh") if article.labeler == "llm" else None
            title = translated if isinstance(translated, str) and translated.strip() else article.title
            items.append({"title": title[:300], "original_title": article.title[:500], "url": url,
                          "source": source.name, "country": country, "country_name": COUNTRY_ZH.get(country, "非洲动态"),
                          "published_at": article.published_at.isoformat() + "Z" if article.published_at else None,
                          "fetched_at": article.fetched_at.isoformat() + "Z"})
            if len(items) >= limit:
                break
    countries = sorted({item["country"] for item in items if item["country"]})
    latest = max((item["fetched_at"] for item in items), default=None)
    response.headers["Cache-Control"] = "public, max-age=60"
    return {"items": items, "source_count": len(visible), "updated_at": latest,
            "countries": [{"code": code, "name": COUNTRY_ZH[code]} for code in countries],
            "sources": [{"name": source.name} for source in visible.values()]}


_CATEGORIES = {"CW": "工程", "GO": "货物", "CS": "咨询服务", "NC": "非咨询服务", "other": "待分类"}
_STAGES = {"announced": "采购预告", "tendering": "招标中", "awarded": "已授标"}
_GROUP = re.compile(r"^Procurement: [^\n]*\((CW|GO|CS|NC)\)\s*$", re.MULTILINE)
_NOTICE = re.compile(r"^World Bank procurement notice: ([^\n]+)")
_PUBLIC_TODAY_TZ = timezone(timedelta(hours=8))


def procurement_today():
    return utcnow().replace(tzinfo=timezone.utc).astimezone(_PUBLIC_TODAY_TZ).date()


def _procurement_item(article, source, current_day):
    # 只投影结构化官方公告，不使用大模型推断的截止时间或内部事件/项目资料。
    url = public_link(article.url)
    if (not url or urlsplit(url).hostname != "projects.worldbank.org"
            or not urlsplit(url).path.startswith("/en/projects-operations/procurement-detail/")):
        return None
    labels = article.labels if isinstance(article.labels, dict) else {}
    preset = labels.get("preset") if isinstance(labels.get("preset"), dict) else {}
    country, stage = preset.get("primary_country"), preset.get("opp_stage")
    if (not isinstance(country, str) or country not in COUNTRY_ZH
            or not isinstance(stage, str) or stage not in _STAGES or not article.title.strip()):
        return None
    deadline = None
    try:
        raw = preset.get("opp_deadline")
        if isinstance(raw, str):
            deadline = date.fromisoformat(raw)
    except ValueError:
        pass
    days = (deadline - current_day).days if deadline else None
    status = "awarded" if stage == "awarded" else "closed" if days is not None and days < 0 else "active"
    # 兼容已采集记录：此行是 worldbank_item 生成的结构化头，不解析公告正文猜分类。
    header = (article.summary or "").split("\n\n", 1)[0]
    group = _GROUP.search(header)
    category = group.group(1) if group else "other"
    notice = _NOTICE.match(header)
    translated = labels.get("title_zh") if article.labeler == "llm" else None
    title = translated if isinstance(translated, str) and translated.strip() else article.title
    def field(key, size=300):
        value = preset.get(key)
        return value[:size] if isinstance(value, str) else ""
    return {"id": article.id, "title": title[:300], "original_title": article.title[:500], "url": url,
            "country": country, "country_name": COUNTRY_ZH[country], "source": source.name,
            "funder": "世界银行", "category": category, "category_name": _CATEGORIES[category],
            "stage": stage, "stage_name": _STAGES[stage], "status": status,
            "notice_type": notice.group(1)[:100] if notice else "",
            "issuer": field("opp_issuer"), "amount": field("opp_amount"),
            "reference": field("source_ref").removeprefix("wb:"),
            "deadline": deadline.isoformat() if deadline else None, "days_remaining": days,
            "deadline_precision": "date" if deadline else None,
            "published_at": article.published_at.isoformat() + "Z" if article.published_at else None,
            "fetched_at": article.fetched_at.isoformat() + "Z"}


def procurement_catalog(session, q="", country="", category="", status="active",
                        due_days=None, limit=20, offset=0, public_only=False, allowed_countries=None, allowed_categories=None):
    statement = select(Source).where(Source.enabled.is_(True), Source.kind == "worldbank")
    if public_only:
        statement = statement.where(Source.public_listing.is_(True))
    sources = session.scalars(statement).all()
    visible = {s.id: s for s in sources if public_link(s.url)
               and urlsplit(s.url).hostname == "search.worldbank.org"}
    current_day = procurement_today()
    indexed = {}
    if visible:
        rows = session.scalars(select(Article).where(Article.source_id.in_(visible), Article.relevant.is_(True))
                               .order_by(func.coalesce(Article.published_at, Article.fetched_at).desc(), Article.id.desc())
                               .limit(2000)).all()
        for article in rows:
            item = _procurement_item(article, visible[article.source_id], current_day)
            if item:
                # 同一国家、同一公告编号只显示最新公告，授标后不把旧招标继续列为机会。
                key = (item["country"], item["reference"] or item["url"])
                indexed.setdefault(key, item)
    all_items = [i for i in indexed.values() if (not allowed_countries or i["country"] in allowed_countries) and (not allowed_categories or i["category"] in allowed_categories)]
    term = q.strip().casefold()
    items = [item for item in all_items
             if (not country or item["country"] == country)
             and (not category or item["category"] == category)
             and (status == "all" or item["status"] == status)
             and (due_days is None or (item["status"] == "active" and item["days_remaining"] is not None
                                      and 0 <= item["days_remaining"] <= due_days))
             and (not term or term in " ".join(str(item[k]) for k in
                  ("title", "original_title", "country_name", "issuer", "reference", "category_name")).casefold())]
    if status == "active" or due_days is not None:
        items.sort(key=lambda item: (item["deadline"] or "9999-12-31", item["title"]))
    countries = sorted({item["country"] for item in all_items})
    from collections import Counter
    stats = {"all": len(all_items), "active": sum(i["status"] == "active" for i in all_items),
             "awarded": sum(i["status"] == "awarded" for i in all_items),
             "due_soon": sum(i["status"] == "active" and i["days_remaining"] is not None and 0 <= i["days_remaining"] <= 7 for i in all_items)}
    return {"stats": stats, "by_country": [{"name": COUNTRY_ZH[c], "count": n} for c,n in Counter(i["country"] for i in all_items).most_common(8)],
            "items": items[offset:offset+limit], "total": len(items), "offset": offset, "limit": limit,
            "indexed_count": len(all_items), "as_of_date": current_day.isoformat(),
            "updated_at": max((i["fetched_at"] for i in all_items), default=None),
            "countries": [{"code": c, "name": COUNTRY_ZH[c]} for c in countries],
            "categories": [{"code": c, "name": name} for c, name in _CATEGORIES.items()],
            "coverage": "世界银行公开采购信源；检索最近收录的最多 2000 条公告，其他资金方请使用官方入口。"}


def preview_key(item):
    # Stable across reordering. A key is only a locator, never a grant.
    return sha256(item["url"].encode()).hexdigest()[:32]


@router.get("/procurement")
def public_procurement(response: Response, session: Session = Depends(get_session)):
    # 固定三个预览，不接受关键词、国家、偏移或 limit。不能靠轮换参数遍历会员库。
    data = procurement_catalog(session, public_only=True, limit=3)
    fields = ("title", "country_name", "category_name", "deadline", "stage_name")
    response.headers["Cache-Control"] = "public, max-age=60"
    return {"items": [{key: item[key] for key in fields} for item in data["items"]],
            "preview_keys": [preview_key(item) for item in data["items"]],
            "indexed_count": data["indexed_count"], "active_count": data["total"],
            "preview_limit": 3, "membership_required": True, "as_of_date": data["as_of_date"]}
