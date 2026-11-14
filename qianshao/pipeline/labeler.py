"""打标：规则词典打底，可选 Claude 增强，人工修正优先级最高（在事件层锁定）。"""

import json
import logging
import re
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import date, datetime

from .. import taxonomy as tx
from ..config import get_settings
from ..services.settings import cached
from .extract import explicit_date

log = logging.getLogger(__name__)

SEVERITY_ORDER = {"watch": 0, "medium": 1, "high": 2}
_TITLE_PREFIX = re.compile(r"^\s*([^:：]{3,40})[:：]\s")


@dataclass
class Labels:
    kind: str = "risk"
    relevant: bool = False
    countries: list[str] = field(default_factory=list)
    primary_country: str = ""
    industry: str = "other"
    segment: str = ""
    subtypes: list[str] = field(default_factory=list)
    risk_tags: list[str] = field(default_factory=list)
    opportunity_type: str = ""
    severity: str = "watch"
    event_date: date | None = None
    locations: list[str] = field(default_factory=list)
    organizations: list[str] = field(default_factory=list)
    mechanisms: list[str] = field(default_factory=list)
    china_related: bool = False
    title_zh: str = ""
    summary_zh: str = ""
    attribution_note: str = ""
    # 机会要素：只在 kind=opportunity 且大模型打标时填写
    opp_issuer: str = ""
    opp_amount: str = ""
    opp_deadline: str = ""
    opp_stage: str = ""
    labeler: str = "rule"
    # 结构化信源：公告编号（同号只合并修订 / 授标，不按标题相似度聚类）与信源直接给出的字段
    source_ref: str = ""
    preset: dict = field(default_factory=dict)

    def to_json(self) -> dict:
        data = asdict(self)
        data["event_date"] = self.event_date.isoformat() if self.event_date else None
        return data

    @classmethod
    def from_json(cls, data: dict) -> "Labels":
        known = {f.name for f in fields(cls)}
        kwargs = {k: v for k, v in (data or {}).items() if k in known}
        if kwargs.get("event_date"):
            kwargs["event_date"] = date.fromisoformat(kwargs["event_date"])
        return cls(**kwargs)


def _score(matcher: tx.TermMatcher, title: str, body: str) -> dict[str, int]:
    """标题命中权重 3，正文命中权重 1。"""
    t, b = matcher.counts(title), matcher.counts(body)
    return {k: 3 * t.get(k, 0) + b.get(k, 0) for k in t.keys() | b.keys()}


def _top(scores: dict[str, int], minimum: int = 1) -> str:
    if not scores:
        return ""
    key = max(scores, key=lambda k: (scores[k], k))
    return key if scores[key] >= minimum else ""


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(i for i in items if i))


def _geo_country(key: str, country_hint: str, scores: dict[str, int]) -> str:
    kind, name = key.split(":", 1)
    if kind == "c":
        return name
    if kind == "p":
        return tx.PLACE_COUNTRY[name]
    # 「Congo」这类两国共用的叫法：信源所在国优先，其次看文中其他线索，都没有时取第一个
    candidates = tx.AMBIGUOUS_COUNTRIES[name]
    if country_hint in candidates:
        return country_hint
    return max(candidates, key=lambda c: (scores.get(c, 0), -candidates.index(c)))


def rule_label(title: str, body: str, published_at: datetime | None = None, country_hint: str = "") -> Labels:
    body = (body or "")[:8000]
    title = title or ""

    country_scores: dict[str, int] = {}
    locations: list[str] = []
    geo = _score(tx.GEO, title, body)
    for key in sorted(geo, key=lambda k: k.startswith("a:")):  # 两国共用的叫法放最后，先攒齐其他线索
        iso = _geo_country(key, country_hint, country_scores)
        if key.startswith("p:"):
            locations.append(key[2:])
        country_scores[iso] = country_scores.get(iso, 0) + geo[key]
    # AllAfrica 等媒体的标题前缀「Nigeria: …」直接点明主国家
    if (prefix := _TITLE_PREFIX.match(title)) and (hits := tx.GEO.find(prefix.group(1))):
        iso = _geo_country(hits[0], country_hint, country_scores)
        country_scores[iso] = country_scores.get(iso, 0) + 10
    foreign = sum(_score(tx.FOREIGN, title, body).values())
    if foreign > 2 * sum(country_scores.values()):
        country_scores, locations = {}, []  # 主要讲非洲以外的事
    elif not country_scores and country_hint and not foreign:
        country_scores[country_hint] = 1
    ranked = sorted(country_scores, key=lambda k: (-country_scores[k], k))
    primary = ranked[0] if ranked else ""
    countries = [c for c in ranked if c == primary or country_scores[c] >= 2]

    industry = _top(_score(tx.INDUSTRY, title, body), minimum=2) or "other"
    segment, subtypes = "", []
    if industry != "other":
        segment = _top(_score(tx.SEGMENTS[industry], title, body))
        subtypes = [k for k, v in _score(tx.SUBTYPES[industry], title, body).items() if v >= 1]

    risk = _score(tx.RISK, title, body)
    risk_tags = [k for k, v in sorted(risk.items(), key=lambda kv: -kv[1]) if v >= 2]
    opp = _score(tx.OPPORTUNITY, title, body)
    opp_total, risk_total = sum(opp.values()), sum(risk.values())
    kind = "opportunity" if opp_total >= 3 and opp_total > risk_total else "risk"

    severity = "watch"
    if kind == "risk":
        sev_t, sev_b = tx.SEVERITY.counts(title), tx.SEVERITY.counts(body)
        if sev_t.get("high") or sev_b.get("high", 0) >= 2:
            severity = "high"
        elif sev_t.get("medium") or sev_b.get("medium") or sev_b.get("high"):
            severity = "medium"

    text = f"{title}\n{body}"
    china = bool(tx.CHINA.find(text))
    published = published_at.date() if published_at else None
    lead_date = explicit_date(f"{title}\n{body[:600]}", not_after=published)
    relevant = bool(countries) and (bool(risk_tags) or kind == "opportunity") and (
        industry != "other" or china or severity != "watch" or kind == "opportunity"
    )
    return Labels(
        kind=kind,
        relevant=relevant,
        countries=countries,
        primary_country=primary,
        industry=industry,
        segment=segment,
        subtypes=subtypes,
        risk_tags=risk_tags if kind == "risk" else [],
        opportunity_type=_top(opp) if kind == "opportunity" else "",
        severity=severity,
        event_date=lead_date or published,
        locations=_unique(locations),
        organizations=_unique(tx.ORGS.find(text)),
        mechanisms=[k for k, v in _score(tx.MECHANISM, title, body).items() if v >= 2],
        china_related=china,
    )


# ---------------------------------------------------------------- Claude 增强
_ALL_SEGMENTS = sorted({s for v in tx.INDUSTRIES.values() for s in v["segments"]})
_ALL_SUBTYPES = sorted({s for v in tx.INDUSTRIES.values() for s in v["subtypes"]})
# 这些模型支持服务端拒答回退；换成其他模型时不发送该参数。
_FALLBACK_MODELS = {"claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}


def _enum_list(name: str, values: list[str]) -> dict:
    return {"type": "array", "items": {"type": "string", "enum": values}, "description": name}


LLM_SCHEMA = {
    "type": "object",
    "properties": {
        "relevant": {"type": "boolean"},
        "kind": {"type": "string", "enum": ["risk", "opportunity", "none"]},
        "countries": _enum_list("涉及的非洲国家 ISO3", list(tx.COUNTRY_ZH)),
        "primary_country": {"type": "string", "enum": [*tx.COUNTRY_ZH, ""]},
        "industry": {"type": "string", "enum": list(tx.INDUSTRY_ZH)},
        "segment": {"type": "string", "enum": [*_ALL_SEGMENTS, ""]},
        "subtypes": _enum_list("矿种 / 作物", _ALL_SUBTYPES),
        "risk_tags": _enum_list("风险标签", list(tx.RISK_TAG_ZH)),
        "opportunity_type": {"type": "string", "enum": [*tx.OPPORTUNITY_ZH, ""]},
        "severity": {"type": "string", "enum": ["high", "medium", "watch"]},
        "event_date": {"type": "string", "description": "事件实际发生日期 YYYY-MM-DD；无法确定时为空字符串"},
        "locations": {"type": "array", "items": {"type": "string"}, "description": "英文地名"},
        "organizations": {"type": "array", "items": {"type": "string"}},
        "mechanisms": _enum_list("影响机制", list(tx.MECHANISM_ZH)),
        "china_related": {"type": "boolean"},
        "title_zh": {"type": "string"},
        "summary_zh": {"type": "string"},
        "attribution_note": {"type": "string"},
        "opp_issuer": {"type": "string", "description": "机会的发起方 / 招标方 / 出资方，报道原名"},
        "opp_amount": {"type": "string", "description": "金额与币种，如 USD 5 billion；报道没写就留空"},
        "opp_deadline": {"type": "string", "description": "投标或申请截止日期 YYYY-MM-DD；没有就留空"},
        "opp_stage": {"type": "string", "enum": [*tx.OPPORTUNITY_STAGE_ZH, ""]},
    },
    "required": ["relevant", "kind", "countries", "primary_country", "industry", "segment", "subtypes",
                 "risk_tags", "opportunity_type", "severity", "event_date", "locations", "organizations",
                 "mechanisms", "china_related", "title_zh", "summary_zh", "attribution_note",
                 "opp_issuer", "opp_amount", "opp_deadline", "opp_stage"],
    "additionalProperties": False,
}


def system_prompt() -> str:
    def fmt(d: dict[str, str]) -> str:
        return "；".join(f"{k}={v}" for k, v in d.items())

    segments = "；".join(
        f"{tx.INDUSTRY_ZH[k]}：" + "、".join(f"{s}={z}" for s, (z, _) in v["segments"].items())
        for k, v in tx.INDUSTRIES.items()
    )
    subtypes = "；".join(f"{s}={z}" for v in tx.INDUSTRIES.values() for s, (z, _) in v["subtypes"].items())
    return f"""你是「GUARD」商业情报平台的数据标注员。GUARD 服务在非洲有在营或拟投项目的中资企业，帮助它们判断新闻事件是否影响自己的项目。
你会收到一篇新闻报道（可能是英文、法文或中文），请按下面的标签体系输出结构化标签。只根据报道本身标注，不要补充报道之外的事实。

【相关性】relevant=true 必须同时满足两条：
  (1) 事件发生在非洲，或直接作用于在非企业 / 项目（例如他国对非洲产品的贸易措施）；
  (2) 对在非企业的经营、人员安全、合规或投资决策有实际影响，属于下列之一：
      - 安全形势：武装冲突、袭击、绑架、恐袭、大规模骚乱、疫情暴发，以及建筑倒塌、矿难、工业事故等可能引发行业整顿的重大事故；
      - 政策监管：税收、关税、矿业法、许可、外汇管制、国有化、出口禁令、针对外资或中资的政策；
      - 法律合规：针对企业的诉讼、处罚、停工令、环保执法；
      - 劳工与社区：罢工、社区抗议、土地纠纷；
      - 供应链与基础设施：港口、道路、电力、燃油、物流中断；
      - 宏观金融：汇率剧烈波动、外汇短缺、债务违约；
      - 涉及中资企业、中国公民、中国资金或对华政策的事件——即使是政治争议或评论文章，也算 relevant=true；
      - 商业机会：招标、招商与投资优惠、矿权出让、融资合作。
  以下为 false：纯国内政治人事与党派之争；与企业无关的个人刑事或司法案件；外交会谈与礼节性访问（除非当场宣布了具体政策、协议或制裁）；
  体育、文娱、社会花边；没有新事实的评论观点；发生在非洲以外且不直接作用于非洲的事件。拿不准时，问自己「在当地有项目的中资企业负责人需要知道这件事吗」。
【类型】kind：risk=风险事件；opportunity=机会信号，只用于可执行的商业机会（招标、招商、优惠政策、融资窗口、
  具体项目的签约或合资、政府公布的新建 / 扩建项目与可研、国企资产出售与 PPP / 特许经营）；泛泛的合作备忘录和外交表态不算；
  对中资或外资不利的政策动向（如加征关税的呼吁、提高特许权使用费的提案）属于 risk，标「政策监管」；none=都不是。
【国家】ISO3 代码：{fmt(tx.COUNTRY_ZH)}
【行业】{fmt(tx.INDUSTRY_ZH)}
【细分环节】{segments}
【矿种 / 作物】{subtypes}
【风险标签】{fmt(tx.RISK_TAG_ZH)}
【机会类型】{fmt(tx.OPPORTUNITY_ZH)}
【影响机制】{fmt(tx.MECHANISM_ZH)}。只在报道明确涉及该环节受扰时标注。
【严重度】high=已经发生的人员伤亡、绑架、武装袭击；medium=停工、抗议、诉讼、处罚、勒索软件、供应中断等经营受阻；
  watch=其余，包括外交会谈、政策讨论、评论文章、尚未落地的提案。

规则：
1. event_date 是事件实际发生的日期，不是报道发布日期。回顾旧事件的报道要填旧事件的日期；只写「周一」之类时，结合发布时间推算；推算不出就留空。
2. 归因要谨慎：报道说「据称」「军方指认」「未认领」时，在 attribution_note 中写明谁指认、是否证实，例如「军方与地方信源指认 CODECO，组织本身未认领」。没有归因问题时留空。
3. organizations 只列报道中出现的企业、武装组织、监管机构名称，用报道中的原名；企业身份未确认时不要猜测母公司。
4. china_related：报道涉及中国企业、中国公民或中国资金时为 true。
5. title_zh 用一句中文概括事件（不超过 40 字）；summary_zh 用中文写 1–3 句事实摘要（不超过 150 字），只写报道陈述的事实，推断不要写进摘要。
6. locations 用英文地名，尽量具体到城镇、矿区、港口。
7. 只有 kind=opportunity 时填机会要素，否则全部留空：opp_issuer 写发起方 / 招标方 / 出资方原名；opp_amount 写报道里的金额和币种原文；
   opp_deadline 写投标或申请截止日期（YYYY-MM-DD，报道没写就留空，不要推测）；opp_stage 从【机会阶段】里选，判断不了留空。
【机会阶段】{fmt(tx.OPPORTUNITY_STAGE_ZH)}
"""


_JSON_EXAMPLE = {
    "relevant": True, "kind": "risk", "countries": ["KEN"], "primary_country": "KEN", "industry": "mining",
    "segment": "extraction", "subtypes": ["quarry"], "risk_tags": ["eco_compliance", "labor_community", "legal"],
    "opportunity_type": "", "severity": "medium", "event_date": "2026-10-07", "locations": ["Naivasha", "Kedong"],
    "organizations": ["NEMA"], "mechanisms": [], "china_related": True,
    "title_zh": "肯尼亚奈瓦沙中资采石点污染抗议，NEMA 下令停工",
    "summary_zh": "奈瓦沙 Kedong 一处采石点的粉尘和爆破噪音引发 300 余名居民抗议；NEMA 发出停工令，法院签发保全令。",
    "attribution_note": "企业身份待官方确认",
    "opp_issuer": "", "opp_amount": "", "opp_deadline": "", "opp_stage": "",
}


def json_format_instructions() -> str:
    """给不支持字段级结构化输出的模型（如 DeepSeek 的 JSON 模式）补充格式说明和示例。"""
    return (
        "\n输出格式：只输出一个 json 对象，不要输出任何其他文字。必须包含以下全部字段，"
        "枚举字段只能使用上面列出的英文代码，没有内容时用空字符串或空数组：\n"
        + "、".join(LLM_SCHEMA["required"])
        + "\n示例（仅示意格式）：\n"
        + json.dumps(_JSON_EXAMPLE, ensure_ascii=False)
    )


def build_user_message(*, title: str, body: str, source_name: str, published_at: datetime | None) -> str:
    limit = get_settings().llm_max_chars
    if len(body) > limit:
        log.info("正文 %d 字，超过 %d 字上限，只送前 %d 字给模型：%s", len(body), limit, limit, title)
        body = body[:limit]
    return (f"信源：{source_name}\n发布时间：{published_at.isoformat() if published_at else '未知'}\n"
            f"标题：{title}\n\n正文：\n{body or '（无正文，仅标题）'}")


_ENUM_FALLBACK = {"kind": "none", "industry": "other", "severity": "watch"}


def coerce_llm_output(data: dict) -> dict:
    """按 LLM_SCHEMA 补齐缺失字段、丢掉枚举外的值。Claude 的结构化输出本身已保证格式，
    DeepSeek 的 JSON 模式只保证是合法 JSON，所以两边统一过一遍。"""
    data = data if isinstance(data, dict) else {}
    out: dict = {}
    for key, spec in LLM_SCHEMA["properties"].items():
        value = data.get(key)
        upper = key in ("countries", "primary_country")  # 模型偶尔给小写的 ISO 代码
        if spec["type"] == "boolean":
            out[key] = value if isinstance(value, bool) else False
        elif spec["type"] == "array":
            allowed = spec["items"].get("enum")
            items = [i.strip().upper() if upper else i.strip() for i in value or [] if isinstance(i, str) and i.strip()] \
                if isinstance(value, list) else []
            out[key] = [i for i in items if allowed is None or i in allowed]
        else:
            text = value.strip() if isinstance(value, str) else ""
            text = text.upper() if upper else text
            allowed = spec.get("enum")
            out[key] = text if allowed is None or text in allowed else _ENUM_FALLBACK.get(key, "")
    return out


DEFAULT_CLAUDE_MODEL = "claude-opus-5-5"


class ClaudeLabeler:
    def __init__(self, model: str | None = None, api_key: str | None = None):
        import anthropic

        self._anthropic = anthropic
        key = api_key or get_settings().anthropic_api_key
        self.client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
        self.model = model or DEFAULT_CLAUDE_MODEL
        self.system = system_prompt()
        self.last_usage = None  # 最近一次调用的 token 用量，供对比 / 成本统计
        self.last_error = ""

    def label(self, *, title: str, body: str, source_name: str, published_at: datetime | None,
              base: Labels) -> Labels | None:
        anthropic = self._anthropic
        user = build_user_message(title=title, body=body, source_name=source_name, published_at=published_at)
        kwargs = {
            "model": self.model,
            "max_tokens": 4096,
            "system": [{"type": "text", "text": self.system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": user}],
            "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": LLM_SCHEMA}},
        }
        if self.model in _FALLBACK_MODELS:
            kwargs |= {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        self.last_usage, self.last_error = None, ""
        try:
            resp = self.client.beta.messages.create(**kwargs)
        except anthropic.RateLimitError:
            self.last_error = "限流"
            log.warning("Claude 限流，本篇回退到规则打标：%s", title)
            return None
        except anthropic.APIStatusError as exc:
            self.last_error = f"接口错误 {exc.status_code}：{exc.message}"
            log.warning("Claude %s，本篇回退到规则打标：%s", self.last_error, title)
            return None
        except anthropic.APIConnectionError:
            self.last_error = "连接失败"
            log.warning("连接 Claude 失败，本篇回退到规则打标：%s", title)
            return None
        u = resp.usage
        self.last_usage = {"input": u.input_tokens, "output": u.output_tokens,
                           "cache_write": u.cache_creation_input_tokens or 0, "cache_read": u.cache_read_input_tokens or 0}
        if resp.stop_reason in ("refusal", "max_tokens"):
            self.last_error = f"未完成（{resp.stop_reason}）"
            log.warning("Claude 未完成标注（%s），回退到规则打标：%s", resp.stop_reason, title)
            return None
        text = next((b.text for b in resp.content if b.type == "text"), None)
        if not text:
            return None
        return merge_llm(base, coerce_llm_output(json.loads(text)))


def merge_llm(base: Labels, data: dict) -> Labels:
    """模型结果覆盖规则结果；地名尽量归一到词典里的键，方便跨语言聚类。"""
    place_keys = {k.lower(): k for k in tx.PLACE_COUNTRY}
    locations = _unique([place_keys.get(loc.strip().lower(), loc.strip()) for loc in data["locations"]])
    try:
        event_date = date.fromisoformat(data["event_date"]) if data["event_date"] else base.event_date
    except ValueError:
        event_date = base.event_date
    countries = _unique([data["primary_country"], *data["countries"]]) or base.countries
    kind = data["kind"] if data["kind"] != "none" else base.kind
    # 兜底：涉中资的非洲事件对本产品最重要。50 篇实测中模型两次把这类新闻当作「国内政治 / 评论」漏掉
    china_net = bool(data["china_related"]) and cached("china_safety_net")
    relevant = (bool(data["relevant"]) or china_net) and data["kind"] != "none" and bool(countries)
    return Labels(
        kind=kind,
        relevant=relevant,
        countries=countries,
        primary_country=data["primary_country"] or (countries[0] if countries else ""),
        industry=data["industry"],
        segment=data["segment"],
        subtypes=data["subtypes"],
        risk_tags=data["risk_tags"] if kind == "risk" else [],
        opportunity_type=data["opportunity_type"] if kind == "opportunity" else "",
        severity=data["severity"],
        event_date=event_date,
        locations=locations,
        organizations=_unique(data["organizations"]),
        mechanisms=data["mechanisms"],
        china_related=bool(data["china_related"]),
        title_zh=data["title_zh"].strip(),
        summary_zh=data["summary_zh"].strip(),
        attribution_note=data["attribution_note"].strip(),
        **({"opp_issuer": data["opp_issuer"], "opp_amount": data["opp_amount"],
            "opp_deadline": _iso_date(data["opp_deadline"]), "opp_stage": data["opp_stage"]} if kind == "opportunity" else {}),
        labeler="llm",
    )


def apply_preset(labels: Labels, preset: dict | None) -> Labels:
    """结构化信源给出的字段比打标可靠，直接覆盖；中文标题、摘要、行业、地点仍用打标结果。
    preset 本身也存进标签，重标（relabel）后能再覆盖一次。"""
    if not preset:
        return labels
    values = {}
    for key, value in preset.items():
        if key == "organizations":
            value = _unique([*labels.organizations, *value])
        elif key == "china_related":
            value = labels.china_related or bool(value)
        elif key == "event_date":
            value = date.fromisoformat(value) if value else labels.event_date
        values[key] = value
    if values.get("kind", labels.kind) == "opportunity":
        values |= {"risk_tags": [], "severity": "watch"}
    return replace(labels, **values, preset=dict(preset))


def _iso_date(text: str) -> str:
    try:
        return date.fromisoformat(text).isoformat() if text else ""
    except ValueError:
        return ""
