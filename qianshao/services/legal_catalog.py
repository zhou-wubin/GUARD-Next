"""Offline index of GitHub document paths, with no statute text."""

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path, PurePosixPath
from urllib.parse import quote

from .. import taxonomy as tx

CATALOG_PATH = Path(__file__).resolve().parents[1] / "data" / "legal_catalog.json"

TITLE_TERMS = {
    "增值税": ("value added tax", "vat", "taxe sur la valeur ajoutee", "valor acrescentado", "iva", "tva"),
    "所得税": ("income tax", "impot sur le revenu", "imposto sobre o rendimento", "irpc", "irps"),
    "预提税": ("withholding tax", "retenue a la source", "retencao na fonte"),
    "公司": ("companies", "company", "societe", "societes", "sociedades", "comercial"),
    "土地": ("land", "foncier", "terras"), "采购": ("procurement", "marches publics", "contratacao publica"),
    "用工": ("labour", "labor", "employment", "travail", "trabalho", "laboral"),
    "年假": ("annual leave", "labour", "employment", "travail", "trabalho", "conge annuel", "ferias"),
    "宪法": ("constitution", "constituicao", "constitucion", "dustur"),
    "关税": ("tariff", "customs", "douane", "alfandegas", "aduaneiro"),
    "投资": ("investment", "investissement", "investimentos", "investimento"),
    "环保": ("environment", "environnement", "ambiente"),
    "数据保护": ("data protection", "donnees personnelles", "dados pessoais"),
}
KEY_ALIASES = {"劳动": "用工", "带薪休假": "年假", "海关": "关税"}
IGNORED = {"act", "acts", "and", "are", "does", "how", "law", "laws", "the", "what", "when", "which"}


@lru_cache(maxsize=1)
def load_catalog() -> dict:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def country_sources(country: str, topic: str | None = None) -> list[dict]:
    source = load_catalog()[country]
    iso2 = source["iso2"]
    links = {
        "law": [
            {"label": "UNCTAD 投资法规导航", "url": "https://investmentpolicy.unctad.org/investment-laws"},
            {"label": "WIPO Lex 国别知识产权法规", "url": f"https://www.wipo.int/wipolex/en/members/profile/{iso2}"},
        ],
        "labor": [{"label": "ILO 国家劳动法规目录（NATLEX）", "url": "https://www.ilo.org/normlex/"}],
        "tax": [{"label": "非洲税务管理论坛（ATAF）", "url": "https://ataftax.org/who-we-are/"}],
        "customs": [{"label": "WTO 关税与贸易资料", "url": "https://data.wto.org/en/dataset/wtp"}],
    }
    if topic:
        return links[topic]
    return [link for group in links.values() for link in group] + [
        {"label": "世界银行国别数据", "url": f"https://api.worldbank.org/v2/country/{country}?format=json"},
    ]


def coverage(country: str) -> dict:
    source = load_catalog()[country]
    return {"repository": f'{source["repository"]}/tree/{source["revision"]}',
            "revision": source["revision"], "count": len(source["paths"]), "cached_on": source["cached_on"],
            "publisher_url": source.get("publisher_url")}


def _normalized(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))


def search(country: str, question: str) -> dict | None:
    source = load_catalog().get(country)
    if source is None:
        return None

    country_names = {word for name in tx.COUNTRY_TERMS[country]
                     for word in re.findall(r"[a-z][a-z0-9]+", _normalized(name))}
    terms = set(re.findall(r"[a-z][a-z0-9]+", _normalized(question))) - IGNORED - country_names - {country.lower()}
    for alias, canonical in KEY_ALIASES.items():
        if alias in question:
            question += " " + canonical
    for chinese, equivalents in TITLE_TERMS.items():
        if chinese in question or terms.intersection(equivalents):
            terms.update(equivalents)

    ranked = []
    for path in source["paths"]:
        title = PurePosixPath(path).stem.replace("-", " ")
        words = f" {_normalized(title)} "
        score = sum(len(term.split()) for term in terms if f" {term} " in words)
        if score:
            year = PurePosixPath(path).parent.name
            ranked.append((score, int(year) if year.isdecimal() else 0, path, title))

    repository = source["repository"]
    revision = source["revision"]
    matches = [
        {"title": title.title(), "url": f"{repository}/blob/{revision}/{quote(path)}"}
        for _, _, path, title in sorted(ranked, key=lambda row: (-row[0], -row[1], row[2]))[:5]
    ]
    return {**coverage(country), "matches": matches}
