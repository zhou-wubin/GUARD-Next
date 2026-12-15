"""信源适配器。每个适配器把一个信源变成一组 RawItem，不做任何判断。"""

import hashlib
import logging
import re
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import feedparser
import httpx
import lxml.html

from ..config import get_settings
from ..rules import today
from .extract import clean_text, strip_html

log = logging.getLogger(__name__)

GDELT_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
NEWSDATA_URL = "https://newsdata.io/api/1/latest"
_TRACKING = re.compile(r"^(utm_|fbclid$|gclid$|mc_cid$|mc_eid$|ref$|cmpid$)", re.IGNORECASE)
_GDELT_LANG = {"english": "en", "french": "fr", "chinese": "zh", "portuguese": "pt", "arabic": "ar", "swahili": "sw"}
_NEWSDATA_LANG = _GDELT_LANG | {
    "afrikaans": "af", "amharic": "am", "hausa": "ha", "indonesian": "id", "russian": "ru",
    "somali": "so", "spanish": "es", "turkish": "tr", "yoruba": "yo",
}


@dataclass
class RawItem:
    url: str
    title: str
    summary: str = ""
    published_at: datetime | None = None
    language: str = ""
    # 结构化信源（如世界银行采购公告）直接给出的标签字段，打标之后覆盖上去，见 labeler.apply_preset
    preset: dict | None = None


class PartialFetch(ValueError):
    def __init__(self, message: str, items: list[RawItem]):
        super().__init__(message)
        self.items = items


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _TRACKING.match(k)]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path or "/", urlencode(query), ""))


def url_hash(url: str) -> str:
    return hashlib.sha1(normalize_url(url).encode()).hexdigest()


def domain_of(url: str) -> str:
    return urlsplit(url).netloc.lower().removeprefix("www.")


class RobotsDisallowed(Exception):
    pass


class PoliteClient:
    """遵守 robots.txt、按域名限速的 HTTP 客户端。"""

    def __init__(
        self,
        user_agent: str | None = None,
        timeout: float | None = None,
        delay: float | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        respect_robots: bool = True,
    ):
        s = get_settings()
        self.user_agent = user_agent or s.user_agent
        self.delay = s.domain_delay_sec if delay is None else delay
        self.sleep = sleep
        self.respect_robots = respect_robots
        self.http = httpx.Client(
            headers={"User-Agent": self.user_agent, "Accept-Language": "en,fr;q=0.8,zh;q=0.6"},
            timeout=timeout or s.request_timeout,
            follow_redirects=True,
            transport=transport,
        )
        self._last: dict[str, float] = {}
        self._robots: dict[str, RobotFileParser] = {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.http.close()

    def _wait(self, host: str, delay: float) -> None:
        last = self._last.get(host)
        if last is not None:
            remaining = delay - (time.monotonic() - last)
            if remaining > 0:
                self.sleep(remaining)
        self._last[host] = time.monotonic()

    def allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        parts = urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        rp = self._robots.get(base)
        if rp is None:
            rp = RobotFileParser()
            try:
                resp = self.http.get(base + "/robots.txt")
                if resp.status_code == 200:
                    rp.parse(resp.text.splitlines())
                elif resp.status_code in (401, 403):
                    rp.disallow_all = True
                else:
                    rp.allow_all = True
            except httpx.HTTPError:
                rp.allow_all = True
            self._robots[base] = rp
        return rp.can_fetch(self.user_agent, url)

    def get(self, url: str, *, params: dict | None = None, delay: float | None = None,
            headers: dict | None = None, follow_redirects: bool = True) -> httpx.Response:
        if not self.allowed(url):
            raise RobotsDisallowed(f"robots.txt 不允许抓取：{url}")
        self._wait(urlsplit(url).netloc, self.delay if delay is None else delay)
        resp = self.http.get(url, params=params, headers=headers, follow_redirects=follow_redirects)
        resp.raise_for_status()
        return resp


def _struct_to_dt(value) -> datetime | None:
    return datetime(*value[:6]) if value else None


def fetch_rss(client: PoliteClient, source) -> list[RawItem]:
    resp = client.get(source.url)
    feed = feedparser.parse(resp.content)
    if feed.bozo and not feed.entries:
        raise ValueError(f"无法解析 RSS：{feed.get('bozo_exception')}")
    items = []
    for entry in feed.entries[: get_settings().max_items_per_source]:
        link = entry.get("link")
        if not link:
            continue
        items.append(RawItem(
            url=link,
            title=clean_text(entry.get("title", "")),
            summary=strip_html(entry.get("summary", "")),
            published_at=_struct_to_dt(entry.get("published_parsed") or entry.get("updated_parsed")),
            language=source.language,
        ))
    return items


def fetch_html(client: PoliteClient, source) -> list[RawItem]:
    resp = client.get(source.url)
    doc = lxml.html.fromstring(resp.text, base_url=str(resp.url))
    doc.make_links_absolute(str(resp.url))
    pattern = re.compile(source.link_pattern) if source.link_pattern else None
    seen, items = set(), []
    for node in doc.cssselect(source.list_selector or "a[href]"):
        anchor = node if node.tag == "a" else node.find(".//a")
        if anchor is None:
            continue
        href = anchor.get("href") or ""
        if not href.startswith("http") or href in seen or (pattern and not pattern.search(href)):
            continue
        title = clean_text(anchor.text_content() or node.text_content())
        if len(title) < 8:
            continue
        seen.add(href)
        items.append(RawItem(url=href, title=title, language=source.language))
        if len(items) >= get_settings().max_items_per_source:
            break
    return items


def fetch_gdelt(client: PoliteClient, source) -> list[RawItem]:
    params = {"query": source.query, "mode": "artlist", "format": "json", "maxrecords": "75",
              "timespan": "3d", "sort": "datedesc"}
    resp = client.get(source.url or GDELT_URL, params=params, delay=get_settings().gdelt_delay_sec)
    try:
        data = resp.json()
    except ValueError as exc:
        raise ValueError(f"GDELT 返回的不是 JSON：{resp.text[:200]}") from exc
    items = []
    for art in data.get("articles", []):
        seen = art.get("seendate") or ""
        try:
            published = datetime.strptime(seen, "%Y%m%dT%H%M%SZ")
        except ValueError:
            published = None
        items.append(RawItem(
            url=art["url"],
            title=clean_text(art.get("title", "")),
            published_at=published,
            language=_GDELT_LANG.get((art.get("language") or "").lower(), ""),
        ))
    return items


# ---------------------------------------------------------------- 世界银行采购公告
# 公开接口，search.worldbank.org 没有 robots.txt；详情页在 projects.worldbank.org，robots 允许
WORLDBANK_URL = "https://search.worldbank.org/api/v2/procnotices"
WORLDBANK_DETAIL = "https://projects.worldbank.org/en/projects-operations/procurement-detail/{id}"
_WB_FIELDS = ("id,notice_type,noticedate,submission_date,submission_deadline_date,submission_deadline_time,"
              "project_ctry_name,project_id,project_name,bid_reference_no,bid_description,procurement_group,"
              "procurement_method_code,procurement_method_name,contact_organization,contact_ctry_name,"
              "notice_lang_name,notice_text")
# 世界银行的国名写法（「Congo, Democratic Republic of」「Gambia, The」…）和词典不同，非洲 54 国逐个写明
_WB_COUNTRIES = {
    "algeria": "DZA", "angola": "AGO", "benin": "BEN", "botswana": "BWA", "burkina faso": "BFA", "burundi": "BDI",
    "cabo verde": "CPV", "cape verde": "CPV", "cameroon": "CMR", "central african republic": "CAF", "chad": "TCD",
    "comoros": "COM", "congo, democratic republic of": "COD", "congo, democratic republic of the": "COD",
    "congo, republic of": "COG", "cote d'ivoire": "CIV", "djibouti": "DJI", "egypt, arab republic of": "EGY",
    "egypt": "EGY", "equatorial guinea": "GNQ", "eritrea": "ERI", "eswatini": "SWZ", "swaziland": "SWZ",
    "ethiopia": "ETH", "gabon": "GAB", "gambia, the": "GMB", "gambia": "GMB", "ghana": "GHA", "guinea": "GIN",
    "guinea-bissau": "GNB", "kenya": "KEN", "lesotho": "LSO", "liberia": "LBR", "libya": "LBY",
    "madagascar": "MDG", "malawi": "MWI", "mali": "MLI", "mauritania": "MRT", "mauritius": "MUS",
    "morocco": "MAR", "mozambique": "MOZ", "namibia": "NAM", "niger": "NER", "nigeria": "NGA", "rwanda": "RWA",
    "sao tome and principe": "STP", "senegal": "SEN", "seychelles": "SYC", "sierra leone": "SLE",
    "somalia": "SOM", "somalia, federal republic of": "SOM", "south africa": "ZAF", "south sudan": "SSD",
    "sudan": "SDN", "tanzania": "TZA", "togo": "TGO", "tunisia": "TUN", "uganda": "UGA", "zambia": "ZMB",
    "zimbabwe": "ZWE",
}
# 公告类型 → 机会阶段。个人咨询顾问（INDV）对企业不是机会，不收
_WB_STAGE = {
    "Invitation for Bids": "tendering", "Request for Expression of Interest": "tendering",
    "Invitation for Prequalification": "tendering", "General Procurement Notice": "announced",
    "Contract Award": "awarded", "Goods and Works Award": "awarded", "Small Contracts Award": "awarded",
}
_WB_LANG = {"english": "en", "french": "fr", "portuguese": "pt", "spanish; castilian": "es", "spanish": "es",
            "arabic": "ar"}
_EMAIL = re.compile(r"[\w.+-]*@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?:tel|t[ée]l[ée]phone|phone|fax)\s*[:.]?\s*[+\d][\d\s/().-]{6,}\d", re.IGNORECASE)
_AWARDED = re.compile(r"Awarded (?:Bidder|Firm)\(s\)(.*?)(?:Evaluated Bidder|Rejected Bidder|Evaluated Firm|$)",
                      re.IGNORECASE | re.DOTALL)
_FIRM = re.compile(r"<b>([^<]+?)\s*\(\d+\)\s*</b>(.*?)Country:\s*([^<]+)", re.IGNORECASE | re.DOTALL)
_SIGNED = re.compile(r"Signed Contract price\s*(?:</b>)?\s*(?:<br\s*/?>)?\s*([A-Z]{3})\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)


def _plain(name: str) -> str:
    return unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().strip().lower()


def wb_country(name: str | None) -> str:
    """世界银行国名 → ISO3；非洲以外和「Eastern and Southern Africa」这类区域名返回空。"""
    return _WB_COUNTRIES.get(_plain(name or ""), "")


def wb_award(notice_html: str) -> dict:
    """从授标公告里取中标企业（名称、国家）和签约金额；评标、废标名单不算。"""
    section = _AWARDED.search(notice_html or "")
    if not section:
        return {"firms": [], "amount": ""}
    firms = [{"name": clean_text(m.group(1)), "country": clean_text(m.group(3))} for m in _FIRM.finditer(section.group(1))]
    prices = [f"{cur} {float(num.replace(',', '')):,.0f}" for cur, num in _SIGNED.findall(section.group(1))]
    return {"firms": firms, "amount": "；".join(dict.fromkeys(prices[:3]))}


def _wb_date(n: dict) -> datetime | None:
    try:
        return datetime.strptime(n.get("noticedate") or "", "%d-%b-%Y")
    except ValueError:
        raw = (n.get("submission_date") or "")[:10]
        return datetime.fromisoformat(raw) if raw else None


def worldbank_item(n: dict, *, include_closed: bool = False) -> RawItem | None:
    """一条采购公告 → RawItem；非洲以外、个人咨询顾问、未知公告类型、已过截止日期的招标返回 None。"""
    iso = wb_country(n.get("project_ctry_name")) or wb_country(n.get("contact_ctry_name"))
    stage = _WB_STAGE.get(n.get("notice_type") or "")
    if not iso or not stage or (n.get("procurement_method_code") or "").upper() == "INDV":
        return None
    project = clean_text(n.get("project_name") or "")
    award = wb_award(n.get("notice_text") or "") if stage == "awarded" else {"firms": [], "amount": ""}
    published = _wb_date(n)
    deadline = (n.get("submission_deadline_date") or "")[:10]
    if not include_closed and stage == "tendering" and deadline and deadline < today().isoformat():
        return None  # 抓到时已经截止，投不了了
    title = clean_text(n.get("bid_description") or "") or f"{n.get('notice_type')} – {project}"
    head = [f"World Bank procurement notice: {n.get('notice_type')}",
            f"Country: {n.get('project_ctry_name') or n.get('contact_ctry_name')}",
            f"Project: {project} ({n.get('project_id') or ''})",
            f"Procurement: {n.get('procurement_method_name') or ''} ({n.get('procurement_group') or ''})",
            f"Deadline: {deadline} {n.get('submission_deadline_time') or ''}".strip() if deadline else "",
            f"Contracting agency: {n.get('contact_organization')}" if n.get("contact_organization") else "",
            ("Awarded: " + "; ".join(f"{f['name']} ({f['country']})" for f in award["firms"])) if award["firms"] else ""]
    # 公告里的联系人邮箱、电话不需要，也不存
    body = _PHONE.sub("", _EMAIL.sub("", strip_html(n.get("notice_text") or "")))
    china_firms = [f["name"] for f in award["firms"] if f["country"].lower() == "china"]
    preset = {
        "kind": "opportunity", "relevant": True, "opportunity_type": "market",
        "countries": [iso], "primary_country": iso,
        "event_date": published.date().isoformat() if published else None,
        "opp_issuer": clean_text(n.get("contact_organization") or "") or project,
        "opp_amount": award["amount"], "opp_deadline": deadline, "opp_stage": stage,
        "organizations": [f["name"] for f in award["firms"]],
        "source_ref": "wb:" + (n.get("bid_reference_no") or n.get("id") or ""),
    }
    if china_firms:
        preset["china_related"] = True
    return RawItem(
        url=WORLDBANK_DETAIL.format(id=n.get("id")),
        title=title[:500],
        summary=("\n".join(line for line in head if line) + "\n\n" + body)[:4000],
        published_at=published,
        language=_WB_LANG.get((n.get("notice_lang_name") or "").lower(), ""),
        preset=preset,
    )


def fetch_worldbank(client: PoliteClient, source) -> list[RawItem]:
    """世界银行采购公告接口。source.query 放附加参数，如 notice_type_exact=Invitation for Bids^…；
    接口不能按非洲筛选，取回后按国家过滤。"""
    params = {"format": "json", "rows": "300", "os": "0", "srt": "submission_date", "order": "desc", "fl": _WB_FIELDS}
    params.update(dict(parse_qsl(source.query or "", keep_blank_values=False)))
    resp = client.get(source.url or WORLDBANK_URL, params=params)
    try:
        data = resp.json()
    except ValueError as exc:
        raise ValueError(f"世界银行接口返回的不是 JSON：{resp.text[:200]}") from exc
    # The runner needs expired records to correct notices already in the index;
    # it still excludes expired notices that have never been collected.
    return [item for n in data.get("procnotices") or [] if (item := worldbank_item(n, include_closed=True))]


def _newsdata_page(client: PoliteClient, params: dict[str, str], key: str) -> dict:
    try:
        response = client.get(NEWSDATA_URL, params=params, headers={"X-ACCESS-KEY": key}, follow_redirects=False)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        messages = {403: "请检查密钥权限和查询参数", 422: "请检查查询参数", 429: "已达配额或限流，请稍后再试"}
        raise ValueError(f"NewsData.io HTTP {status}：{messages.get(status, '接口请求失败')}") from None
    except httpx.RequestError:
        raise ValueError("无法连接 NewsData.io") from None
    try:
        data = response.json()
    except ValueError:
        raise ValueError("NewsData.io 返回的不是 JSON") from None
    if not isinstance(data, dict) or data.get("status") != "success" or not isinstance(data.get("results"), list):
        raise ValueError("NewsData.io 未返回有效的文章列表")
    return data


def _newsdata_items(articles: list) -> list[RawItem]:
    items = []
    for article in articles:
        if not isinstance(article, dict):
            continue
        title, url = article.get("title"), article.get("link")
        if not isinstance(title, str) or not isinstance(url, str):
            continue
        try:
            parts = urlsplit(url)
        except ValueError:
            continue
        title = clean_text(title)
        if not title or parts.scheme not in ("http", "https") or not parts.hostname or len(url) > 1000:
            continue
        published = None
        try:
            stamp = datetime.fromisoformat(article.get("pubDate") or "")
            if stamp.tzinfo:
                published = stamp.astimezone(UTC).replace(tzinfo=None)
            elif article.get("pubDateTZ") in (None, "", "UTC"):
                published = stamp
        except (ValueError, TypeError):
            pass
        description, language = article.get("description"), article.get("language")
        items.append(RawItem(
            url=url, title=title, summary=strip_html(description) if isinstance(description, str) else "",
            published_at=published, language=_NEWSDATA_LANG.get(str(language).lower(), ""),
        ))
    return items


def fetch_newsdata(client: PoliteClient, source) -> list[RawItem]:
    """按页采集。查询国家限定覆盖范围，事件国别仍由打标流程判断。"""
    settings = get_settings()
    key = settings.newsdata_api_key.get_secret_value()
    if not key:
        raise ValueError("请在服务环境中配置 QS_NEWSDATA_API_KEY")
    params = dict(parse_qsl(source.query or ""))
    if source.url not in ("", NEWSDATA_URL) or any(k.casefold() == "apikey" for k in params):
        raise ValueError("NewsData.io 信源地址或鉴权配置有误")
    params.setdefault("removeduplicate", "1")
    items = []
    seen_pages = set()
    for page in range(settings.newsdata_pages_per_source):
        try:
            data = _newsdata_page(client, params, key)
        except ValueError as exc:
            if items:
                raise PartialFetch(f"第 {page + 1} 页失败，已保留前 {page} 页：{exc}", items) from None
            raise
        if page == 0:
            total = data.get("totalResults")
            log.info("%s：接口匹配 %s 篇", source.name, total if isinstance(total, int) else "数量未知")
        items.extend(_newsdata_items(data["results"]))
        cursor = data.get("nextPage")
        if len(items) >= settings.max_items_per_source or not isinstance(cursor, str) or not cursor or cursor in seen_pages:
            break
        seen_pages.add(cursor)
        params["page"] = cursor
    return items[:settings.max_items_per_source]


FETCHERS: dict[str, Callable[[PoliteClient, object], list[RawItem]]] = {
    "rss": fetch_rss,
    "html": fetch_html,
    "gdelt": fetch_gdelt,
    "worldbank": fetch_worldbank,
    "newsdata": fetch_newsdata,
}
