from datetime import date, datetime

from qianshao import taxonomy as tx
from qianshao.pipeline.extract import explicit_date
from qianshao.pipeline.labeler import merge_llm, rule_label


def test_longest_match_wins():
    found = tx.GEO.find("Niger Delta unrest; 南苏丹与苏丹；索马里局势；Democratic Republic of the Congo")
    assert found == ["p:Niger Delta", "c:SSD", "c:SDN", "c:SOM", "c:COD"]


def test_prefix_and_accent_insensitive():
    assert tx.RISK.counts("Gunmen kidnapped workers")["public_security"] == 2
    assert tx.GEO.find("Cote d'Ivoire et Côte d’Ivoire") == ["c:CIV", "c:CIV"]
    assert tx.MECHANISM.find("load-shedding, load shedding") == ["power", "power"]


def test_rule_label_naivasha_article():
    labels = rule_label(
        "Residents protest pollution at Chinese-owned quarry in Naivasha",
        "More than 300 residents stormed the quarry in Kedong, Naivasha, complaining of dust and blasting noise. "
        "NEMA issued a stop order and the court granted an injunction.",
        datetime(2026, 10, 8, 9),
    )
    assert labels.primary_country == "KEN"
    assert labels.industry == "mining"
    assert {"eco_compliance", "labor_community", "legal"} <= set(labels.risk_tags)
    assert labels.china_related and labels.relevant
    assert labels.severity == "medium"
    assert {"Naivasha", "Kedong"} <= set(labels.locations)
    assert "NEMA" in labels.organizations
    assert labels.event_date == date(2026, 10, 8)


def test_irrelevant_article_is_not_relevant():
    labels = rule_label("Kenya wins gold at athletics championships", "The team celebrated in Nairobi.", None)
    assert labels.countries == ["KEN"]
    assert not labels.relevant


def test_country_hint_only_when_nothing_found():
    assert rule_label("Attaque armée contre une mine", "", None, country_hint="COD").countries == ["COD"]
    assert rule_label("Attack on a mine in Zambia", "", None, country_hint="COD").countries == ["ZMB"]
    # 本地媒体转发的国际新闻不套用默认国家
    assert rule_label("Shops looted as German cost of living protests turn violent",
                      "Protesters in Berlin clashed with police.", None, country_hint="GHA").countries == []


def test_title_prefix_and_place_disambiguation():
    nga = rule_label("Nigeria: Gunmen Kill Police Inspector, 11 Others in Kebbi",
                     "Gunmen attacked a checkpoint in Kebbi; residents fled to neighbouring Niger State.", None)
    assert nga.primary_country == "NGA" and "NER" not in nga.countries
    mwi = rule_label("Malawi: Police Confirm Egyptian Deputy Ambassador Beaten in Lilongwe Attack",
                     "The Egyptian diplomat was attacked in Lilongwe.", None)
    assert mwi.primary_country == "MWI"


def test_bare_congo_resolved_by_source_then_context():
    # 刚果（布）本地媒体的标题前缀「Congo : …」
    assert rule_label("Congo : le manque de gasoil fragilise les réseaux mobiles", "", None,
                      country_hint="COG").primary_country == "COG"
    assert rule_label("Congo : grève à la mine", "", None, country_hint="COD").primary_country == "COD"
    # 没有信源国时看文中其他线索，再没有就按刚果（金）
    assert rule_label("Congo: protest at port", "Dockers in Pointe-Noire downed tools.", None).primary_country == "COG"
    assert rule_label("Congo: rebels attack mine", "", None).primary_country == "COD"
    assert tx.GEO.find("Congo-Brazzaville, Congo-Kinshasa") == ["c:COG", "c:COD"]


def test_portuguese_article():
    labels = rule_label(
        "Trabalhadores de mineradora chinesa em greve na província de Tete",
        "Os trabalhadores protestam contra salários em atraso. Um ataque de homens armados fez dois mortos "
        "perto de Moatize. O tribunal aplicou uma multa à empresa por poluição.",
        None, country_hint="AGO",
    )
    assert labels.primary_country == "MOZ"
    assert {"Tete Province", "Moatize"} <= set(labels.locations)
    assert {"labor_community", "public_security", "legal"} <= set(labels.risk_tags)
    assert labels.china_related and labels.severity == "high"
    assert rule_label("Moçambique e Tanzânia assinam acordo", "", None).countries == ["MOZ", "TZA"]
    # 法语 tête 和葡语 permite 不能误判
    assert tx.GEO.find("à la tête de l'entreprise") == []
    assert tx.RISK.find("O programa permite apoiar") == []


def test_opportunity_kind():
    labels = rule_label("Zambia announces tax exemption on mining equipment, invites tenders for corridor",
                        "The tender for the logistics corridor opens next month.", None)
    assert labels.kind == "opportunity"
    assert labels.opportunity_type in {"market", "policy_incentive"}
    assert labels.risk_tags == []


def test_explicit_date_detects_old_event():
    text = "Three years on, families remember the attack on 24 November 2021 at a gold mine in Djugu."
    assert explicit_date(text, not_after=date(2026, 11, 1)) == date(2021, 11, 24)
    assert explicit_date("2021年11月21日，南基伍发生绑架", not_after=date(2026, 11, 1)) == date(2021, 11, 21)
    assert explicit_date("No date here") is None


def test_merge_llm_normalizes_places():
    base = rule_label("x", "", None)
    data = {
        "relevant": True, "kind": "risk", "countries": ["KEN"], "primary_country": "KEN", "industry": "mining",
        "segment": "extraction", "subtypes": ["quarry"], "risk_tags": ["eco_compliance"], "opportunity_type": "",
        "severity": "medium", "event_date": "2026-10-07", "locations": ["naivasha", "Some Village"],
        "organizations": ["NEMA"], "mechanisms": [], "china_related": True, "title_zh": "奈瓦沙采石抗议",
        "summary_zh": "居民抗议。", "attribution_note": "",
    }
    labels = merge_llm(base, data)
    assert labels.locations == ["Naivasha", "Some Village"]
    assert labels.event_date == date(2026, 10, 7)
    assert labels.labeler == "llm" and labels.relevant
