"""重点范围：12 个重点国别 × 6 大优势产业 = 72 个研究单元。

口径取自《湖南省对非经贸合作三年行动计划（2026—2028年）》（湘政办发〔2026〕35 号），与《中非产学研项目架构》一致。
其余 42 国照常采集和打标，只是界面默认收起；切到「全部 54 国」就能看到。

重点产业不是一个新的打标字段，而是从事件已有的 行业 / 细分环节 / 细分品类 推出来：
- 矿业、汽车及零部件、医疗器械、工程机械：行业就是它本身；
- 现代农业：农业行业全部算（种业、农机、加工、灌溉都在里面）；
- 绿色能源：能源行业里，细分环节是「新能源」，或细分品类有光伏、风电、水电、地热、储能、绿氢之一。油气、火电不算。
"""

from . import taxonomy as tx

FOCUS_COUNTRIES = ("AGO", "COG", "COD", "GHA", "CIV", "KEN", "MAR", "MOZ", "ZAF", "NGA", "TZA", "ZMB")
NEWS_COUNTRY_CODES = dict(zip(FOCUS_COUNTRIES, ("ao", "cg", "cd", "gh", "ci", "ke", "ma", "mz", "za", "ng", "tz", "zm"),
                              strict=True))
FOCUS_INDUSTRIES = {
    "mining": "矿业",
    "automotive": "汽车及零部件",
    "medical_devices": "医疗器械",
    "construction_machinery": "工程机械",
    "modern_agriculture": "现代农业",
    "green_energy": "绿色能源",
}
GREEN_SUBTYPES = {"solar", "wind", "hydro", "geothermal", "storage", "hydrogen"}
SOURCE = "湘政办发〔2026〕35 号《湖南省对非经贸合作三年行动计划（2026—2028年）》"
RULE = ("重点产业由行业推出：矿业、汽车及零部件、医疗器械、工程机械按行业本身；农业全部归入现代农业；"
        "能源里只有新能源（光伏、风电、水电、地热、储能、绿氢）归入绿色能源，油气、火电不算")


def is_focus_country(iso: str) -> bool:
    return iso in FOCUS_COUNTRIES


def focus_industry(industry: str, segment: str = "", subtypes=()) -> str:
    """返回重点产业的键；不属于 6 大产业时返回空字符串。"""
    if industry in ("mining", "automotive", "medical_devices", "construction_machinery"):
        return industry
    if industry == "agriculture":
        return "modern_agriculture"
    if industry == "energy" and (segment == "renewables" or GREEN_SUBTYPES & set(subtypes or ())):
        return "green_energy"
    return ""


def event_focus_industry(ev) -> str:
    return focus_industry(ev.industry, ev.segment, ev.subtypes)


def meta() -> dict:
    return {
        "countries": {iso: tx.COUNTRY_ZH[iso] for iso in FOCUS_COUNTRIES},
        "industries": FOCUS_INDUSTRIES,
        "units": len(FOCUS_COUNTRIES) * len(FOCUS_INDUSTRIES),
        "source": SOURCE,
        "rule": RULE,
    }
