"""Interpret a question and route it to the existing evidence services."""

import re
from datetime import date

from .. import taxonomy as tx
from ..country_profiles import profile
from . import ask, knowledge, legal_catalog

# Labels are shown as search terms. The public search only receives these fixed terms.
CONCEPTS = (
    ("tax", "增值税", ("增值税", "vat", "value added tax"), "VAT"),
    ("tax", "所得税", ("所得税", "企业税", "income tax", "corporate tax"), "income tax"),
    ("tax", "预提税", ("预提税", "代扣税", "withholding tax"), "withholding tax"),
    ("tax", "税务", ("税务", "纳税", "报税", "税率", "tax"), "tax"),
    ("labor", "带薪年假", ("年假", "年休假", "带薪休假", "annual leave"), "annual leave"),
    ("labor", "劳动合同", ("劳动合同", "雇佣合同", "试用期", "employment contract", "probation"), "employment contract"),
    ("labor", "解雇与通知", ("解雇", "裁员", "离职", "辞退", "解除合同", "通知期", "dismissal", "termination"), "termination notice"),
    ("labor", "最低工资", ("最低工资", "薪资", "minimum wage"), "minimum wage"),
    ("labor", "用工", ("用工", "劳动", "员工", "加班", "employment", "labour", "labor"), "employment law"),
    ("customs", "关税与报关", ("关税", "海关", "清关", "报关", "tariff", "customs"), "customs tariff"),
    ("law", "公司注册", ("公司注册", "注册公司", "公司怎么注册", "公司如何注册", "设立公司", "外资准入", "company registration", "incorporation"), "company registration"),
    ("law", "土地", ("土地", "land"), "land law"),
    ("law", "宪法", ("宪法", "constitution"), "constitution"),
    ("law", "投资法规", ("投资法", "投资法规", "投资政策", "外商投资", "investment law", "investment policy"), "investment law"),
    ("law", "数据保护", ("数据保护", "隐私", "data protection", "privacy"), "data protection"),
    ("law", "法律", ("法律", "法规", "法条", "legislation", "law"), "legislation"),
)
DETAILS = (
    ("登记门槛", ("门槛", "起征点", "登记", "注册", "threshold", "registration"), "registration threshold"),
    ("税率", ("税率", "税点", "tax rate"), "rate"),
    ("申报期限", ("申报", "缴纳", "截止", "filing", "deadline"), "filing deadline"),
)
INTEL = ("风险事件", "国别动态", "机会线索", "招标", "采购", "项目研判", "已发布研判", "风险",
         "risk", "tender", "procurement")
FULL_DATE = re.compile(r"(?<!\d)(20\d{2})\s*(?:[-/.]|年)\s*(\d{1,2})\s*(?:[-/.]|月)\s*(\d{1,2})(?:日)?(?!\d)")
PARTIAL_DATE = re.compile(r"(?<!\d)20\d{2}(?:\s*年(?:\s*\d{1,2}\s*月)?|[-/.]\d{1,2})(?!\d)")
CURRENT = ("现在", "当前", "目前", "今天", "现行", "currently", "today")
PROFILE = ("国别资料", "国家资料", "国别概况", "国家概况", "国别档案", "首都", "货币", "商务语言", "country profile", "capital city")


def _response(message, *, context=None):
    return {"kind": "clarification", "answer": message, "context": context}


def respond(session, *, question, context, on: date, use_model, use_web, include_internal):
    text = tx.normalize(question).casefold()
    countries = ask.countries_in(text)
    previous = context or {}
    explicit = [concept for concept in CONCEPTS if any(ask.contains(word, text) for word in concept[2])]
    generic = {"税务", "用工", "法律"}
    concepts = [concept for concept in explicit if concept[1] not in generic] or explicit
    if any(ask.contains(term, text) for term in INTEL) and not concepts:
        result = ask.answer(session, question, "all", None)
        return {"kind": "intel", "answer": result["answer"], "intel": result, "context": None}

    country = countries[0] if len(countries) == 1 else previous.get("country") if not countries else None
    profile_requested = any(ask.contains(term, text) for term in PROFILE)
    if not concepts and (profile_requested or previous.get("topic") == "profile" and countries):
        scope = {"country": country, "topic": "profile"}
        if country is None:
            return _response("你想看哪个国家的资料？", context=scope)
        return {"kind": "profile", "country": country, "profile": profile(country), "context": scope,
                "catalog": legal_catalog.coverage(country)}
    topics = {concept[0] for concept in concepts}
    if len(topics) > 1:
        return _response("这个问题涉及多个主题。你想先查哪一项？", context={"country": country, "as_of": previous.get("as_of")})
    topic = next(iter(topics), previous.get("topic"))
    if topic == "profile":
        topic = None
    details = [detail for detail in DETAILS if topic == "tax" and any(ask.contains(word, text) for word in detail[1])]
    previous_labels = set(previous.get("concepts") or ()) if topic == previous.get("topic") else set()
    if not concepts or all(concept[1] in generic for concept in concepts):
        remembered = [concept for concept in CONCEPTS if concept[0] == topic and concept[1] in previous_labels]
        concepts = remembered or concepts
    if not details and not explicit:
        details = [detail for detail in DETAILS if detail[0] in previous_labels]
    labels = list(dict.fromkeys([item[1] for item in concepts] + [item[0] for item in details]))
    scope = {"country": country, "topic": topic, "concepts": labels, "as_of": previous.get("as_of")}

    dates = FULL_DATE.findall(text)
    if len(set(dates)) > 1:
        return _response("提到了多个日期。想先查哪一天的适用版本？", context=scope)
    if dates:
        try:
            scope["as_of"] = date(*(int(value) for value in dates[0]))
        except ValueError:
            return _response("这个日期无效。请给一个具体日期，例如 2025-12-31。", context=scope)
    elif PARTIAL_DATE.search(text):
        return _response("同一年内规则可能变化。请补充具体日期，例如 2025-12-31。", context=scope)
    elif any(ask.contains(term, text) for term in CURRENT):
        scope["as_of"] = None

    if len(countries) > 1:
        return _response("这条问题提到了多个国家。先查哪一个？", context=scope)
    if not country and not topic:
        return _response("你可以问一个带国家名的法规问题，例如「加纳增值税登记门槛是多少？」。")
    if not country:
        return _response("你想查哪个国家？直接回复国家名就可以。", context=scope)
    if not topic:
        return _response(f"你想查{tx.COUNTRY_ZH[country]}的什么问题？例如增值税登记、带薪年假或报关。", context=scope)

    as_of = scope["as_of"] or on
    # Reuse the prior subject to retrieve documents when the next message is a short follow-up.
    query = " ".join([question, *labels])
    public_terms = " ".join(dict.fromkeys([item[3] for item in concepts] + [item[2] for item in details]))
    result = knowledge.answer(session, question=question, retrieval_query=query, country=country, topic=topic,
                              as_of=as_of, use_model=use_model, web_query=public_terms[:75] if use_web and public_terms else None,
                              include_internal=include_internal, required_terms=[item[2] for item in concepts if item[1] not in generic]
                              + [item[1] for item in details])
    if result["points"]:
        message = ""
    elif result["evidence"]:
        message = "找到以下与问题相关的资料。"
    elif result["catalog"] and result["catalog"]["matches"]:
        message = "本地知识库缺少能回答这个问题的条款。找到了法规目录中的相关文件，可以顺着下面的链接核对。"
    else:
        message = "本地资料暂时不足以回答这个问题。你可以补充业务类型、法规名称或条款编号。"
    return {"kind": "research", "answer": message, "research": result, "context": scope,
            "keywords": labels, "topic_label": knowledge.TOPICS[topic]}
