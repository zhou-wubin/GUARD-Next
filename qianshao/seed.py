"""默认信源 + 原型中的已核验样例 + 演示项目。可重复执行，已存在的不会重复导入。

已核验样例只保留原型里写明的事实边界，没有原文链接的不编造链接。
"""

from datetime import date

from sqlalchemy import select

from . import db, focus
from .config import get_settings
from .db import utcnow
from .models import Dependency, Event, Follow, Project, Relation, Source
from .pipeline.fetchers import NEWSDATA_URL
from .pipeline.runner import process_events
from .services.verification import verify

# 2026-11 实测可访问的信源
SOURCES = [
    dict(name="AllAfrica 最新要闻", kind="rss", url="https://allafrica.com/tools/headlines/rdf/latest/headlines.rdf",
         language="en", credibility="mainstream", interval_min=30),
    dict(name="Africanews", kind="rss", url="https://www.africanews.com/feed/rss", language="en",
         credibility="mainstream", interval_min=60),
    dict(name="Capital FM（肯尼亚）", kind="rss", url="https://www.capitalfm.co.ke/news/feed/", language="en",
         credibility="local", country_hint="KEN", interval_min=60),
    dict(name="Radio Okapi（刚果金）", kind="rss", url="https://www.radiookapi.net/rss.xml", language="fr",
         credibility="local", country_hint="COD", interval_min=60),
    dict(name="Actualite.cd（刚果金）", kind="rss", url="https://actualite.cd/rss.xml", language="fr",
         credibility="local", country_hint="COD", interval_min=60),
    dict(name="Lusaka Times（赞比亚）", kind="rss", url="https://www.lusakatimes.com/feed/", language="en",
         credibility="local", country_hint="ZMB", interval_min=60),
    dict(name="Zambia Monitor（赞比亚）", kind="rss", url="https://www.zambiamonitor.com/feed/", language="en",
         credibility="local", country_hint="ZMB", interval_min=60),
    dict(name="MyJoyOnline（加纳）", kind="rss", url="https://www.myjoyonline.com/feed/", language="en",
         credibility="local", country_hint="GHA", interval_min=60),
    dict(name="Premium Times（尼日利亚）", kind="rss", url="https://www.premiumtimesng.com/feed", language="en",
         credibility="local", country_hint="NGA", interval_min=60),
    dict(name="Daily Maverick（南非）", kind="rss", url="https://www.dailymaverick.co.za/dmrss/", language="en",
         credibility="mainstream", country_hint="ZAF", interval_min=60),
    # 《湖南省对非经贸合作三年行动计划》重点国别中原先只有泛非信源覆盖的 6 国，2026-11 实测 RSS 可用、robots.txt 允许
    dict(name="Mercado（安哥拉）", kind="rss", url="https://mercado.co.ao/feed/", language="pt",
         credibility="local", country_hint="AGO", interval_min=60),
    dict(name="Rádio Nacional de Angola（安哥拉）", kind="rss", url="https://rna.ao/rna.ao/feed/", language="pt",
         credibility="local", country_hint="AGO", interval_min=60),
    dict(name="Vox.cg（刚果布）", kind="rss", url="https://www.vox.cg/feed/", language="fr",
         credibility="local", country_hint="COG", interval_min=60),
    dict(name="Journal de Brazza（刚果布）", kind="rss", url="https://www.journaldebrazza.com/feed/", language="fr",
         credibility="local", country_hint="COG", interval_min=60),
    dict(name="AIP 科特迪瓦通讯社", kind="rss", url="https://www.aip.ci/feed/", language="fr",
         credibility="local", country_hint="CIV", interval_min=60),
    dict(name="Linfodrome（科特迪瓦）", kind="rss", url="https://www.linfodrome.com/rss", language="fr",
         credibility="local", country_hint="CIV", interval_min=60),
    dict(name="TelQuel（摩洛哥）", kind="rss", url="https://telquel.ma/feed", language="fr",
         credibility="local", country_hint="MAR", interval_min=60),
    dict(name="Les Inspirations ÉCO（摩洛哥）", kind="rss", url="https://leseco.ma/feed", language="fr",
         credibility="local", country_hint="MAR", interval_min=60),
    dict(name="Notícias（莫桑比克）", kind="rss", url="https://www.jornalnoticias.co.mz/feed/", language="pt",
         credibility="local", country_hint="MOZ", interval_min=60),
    dict(name="Club of Mozambique（莫桑比克）", kind="rss", url="https://clubofmozambique.com/feed/", language="en",
         credibility="local", country_hint="MOZ", interval_min=60),
    dict(name="The Citizen（坦桑尼亚）", kind="rss", url="https://www.thecitizen.co.tz/rss.xml", language="en",
         credibility="local", country_hint="TZA", interval_min=60),
    dict(name="Daily News（坦桑尼亚）", kind="rss", url="https://dailynews.co.tz/feed/", language="en",
         credibility="local", country_hint="TZA", interval_min=60),
    # 2026-11-03 扩充：原先只有 13 国有当地信源。下面每个都用项目自己的爬虫实测过——robots.txt 允许、RSS 可解析、
    # 最新一条在 7 天内。robots.txt 不允许的（津巴布韦 Herald / NewsDay、Sudan Tribune、ESI Africa、Mining.com 等）一律不收。
    # ---- 原先没有当地信源的国家
    dict(name="Fana BC（埃塞俄比亚）", kind="rss", url="https://www.fanabc.com/english/feed/", language="en",
         credibility="local", country_hint="ETH", interval_min=60),
    dict(name="Capital（埃塞俄比亚）", kind="rss", url="https://www.capitalethiopia.com/feed/", language="en",
         credibility="local", country_hint="ETH", interval_min=120),
    dict(name="Daily News Egypt（埃及）", kind="rss", url="https://www.dailynewsegypt.com/feed/", language="en",
         credibility="local", country_hint="EGY", interval_min=60),
    dict(name="Egypt Independent（埃及）", kind="rss", url="https://www.egyptindependent.com/feed/", language="en",
         credibility="local", country_hint="EGY", interval_min=60),
    dict(name="TSA Algérie（阿尔及利亚）", kind="rss", url="https://www.tsa-algerie.com/feed/", language="fr",
         credibility="local", country_hint="DZA", interval_min=60),
    dict(name="Nile Post（乌干达）", kind="rss", url="https://nilepost.co.ug/feed/", language="en",
         credibility="local", country_hint="UGA", interval_min=60),
    dict(name="263Chat（津巴布韦）", kind="rss", url="https://263chat.com/feed/", language="en",
         credibility="local", country_hint="ZWE", interval_min=60),
    dict(name="Pindula News（津巴布韦）", kind="rss", url="https://news.pindula.co.zw/feed/", language="en",
         credibility="local", country_hint="ZWE", interval_min=60),
    dict(name="Guineenews（几内亚）", kind="rss", url="https://guineenews.org/feed/", language="fr",
         credibility="local", country_hint="GIN", interval_min=60),
    dict(name="Mosaiqueguinee（几内亚）", kind="rss", url="https://mosaiqueguinee.com/feed/", language="fr",
         credibility="local", country_hint="GIN", interval_min=60),
    dict(name="Journal du Cameroun（喀麦隆）", kind="rss", url="https://www.journalducameroun.com/feed/", language="fr",
         credibility="local", country_hint="CMR", interval_min=60),
    dict(name="Cameroon News Agency（喀麦隆）", kind="rss", url="https://cameroonnewsagency.com/feed/", language="en",
         credibility="local", country_hint="CMR", interval_min=60),
    dict(name="Dakaractu（塞内加尔）", kind="rss", url="https://www.dakaractu.com/xml/syndication.rss", language="fr",
         credibility="local", country_hint="SEN", interval_min=60),
    dict(name="New Era（纳米比亚）", kind="rss", url="https://neweralive.na/feed/", language="en",
         credibility="local", country_hint="NAM", interval_min=60),
    dict(name="Studio Tamani（马里）", kind="rss", url="https://www.studiotamani.org/feed/", language="fr",
         credibility="local", country_hint="MLI", interval_min=60),
    dict(name="Tamtaminfo（尼日尔）", kind="rss", url="https://www.tamtaminfo.com/feed/", language="fr",
         credibility="local", country_hint="NER", interval_min=60),
    dict(name="Lefaso.net（布基纳法索）", kind="rss", url="https://lefaso.net/spip.php?page=backend", language="fr",
         credibility="local", country_hint="BFA", interval_min=60),
    dict(name="Midi Madagasikara（马达加斯加）", kind="rss", url="https://midi-madagasikara.mg/feed/", language="fr",
         credibility="local", country_hint="MDG", interval_min=60),
    dict(name="KT Press（卢旺达）", kind="rss", url="https://www.ktpress.rw/feed/", language="en",
         credibility="local", country_hint="RWA", interval_min=60),
    dict(name="AGP 加蓬通讯社", kind="rss", url="https://agpgabon.ga/feed/", language="fr",
         credibility="official", country_hint="GAB", interval_min=60),
    dict(name="The Botswana Gazette（博茨瓦纳）", kind="rss", url="https://www.thegazette.news/feed/", language="en",
         credibility="local", country_hint="BWA", interval_min=120),
    dict(name="Nyasa Times（马拉维）", kind="rss", url="https://www.nyasatimes.com/feed/", language="en",
         credibility="local", country_hint="MWI", interval_min=60),
    dict(name="Sierraloaded（塞拉利昂）", kind="rss", url="https://www.sierraloaded.sl/feed/", language="en",
         credibility="local", country_hint="SLE", interval_min=60),
    dict(name="Radio Dabanga（苏丹）", kind="rss", url="https://www.dabangasudan.org/en/feed", language="en",
         credibility="local", country_hint="SDN", interval_min=60),
    dict(name="Radio Tamazuj（南苏丹）", kind="rss", url="https://www.radiotamazuj.org/en/rss", language="en",
         credibility="local", country_hint="SSD", interval_min=60),
    dict(name="La Nation（吉布提）", kind="rss", url="https://www.lanation.dj/feed/", language="fr",
         credibility="official", country_hint="DJI", interval_min=120),
    dict(name="FrontPage Africa（利比里亚）", kind="rss", url="https://frontpageafricaonline.com/feed/", language="en",
         credibility="local", country_hint="LBR", interval_min=60),
    dict(name="iciLome（多哥）", kind="rss", url="https://www.icilome.com/feed/", language="fr",
         credibility="local", country_hint="TGO", interval_min=60),
    dict(name="La Nouvelle Tribune（贝宁）", kind="rss", url="https://lanouvelletribune.info/feed/", language="fr",
         credibility="local", country_hint="BEN", interval_min=60),
    dict(name="La Presse（突尼斯）", kind="rss", url="https://lapresse.tn/feed/", language="fr",
         credibility="local", country_hint="TUN", interval_min=60),
    dict(name="Libya Herald（利比亚）", kind="rss", url="https://libyaherald.com/feed/", language="en",
         credibility="local", country_hint="LBY", interval_min=60),
    dict(name="Iwacu（布隆迪）", kind="rss", url="https://www.iwacu-burundi.org/feed/", language="fr",
         credibility="local", country_hint="BDI", interval_min=120),
    dict(name="Corbeau News（中非共和国）", kind="rss", url="https://corbeaunews-centrafrique.org/feed/", language="fr",
         credibility="local", country_hint="CAF", interval_min=120),
    dict(name="Somali Guardian（索马里）", kind="rss", url="https://www.somaliguardian.com/feed/", language="en",
         credibility="local", country_hint="SOM", interval_min=60),
    dict(name="Tchadinfos（乍得）", kind="rss", url="https://tchadinfos.com/feed/", language="fr",
         credibility="local", country_hint="TCD", interval_min=60),
    dict(name="Ahora EG（赤道几内亚）", kind="rss", url="https://ahoraeg.com/feed/", language="es",
         credibility="local", country_hint="GNQ", interval_min=120),
    dict(name="Téla Nón（圣多美和普林西比）", kind="rss", url="https://www.telanon.info/feed/", language="pt",
         credibility="local", country_hint="STP", interval_min=120),
    dict(name="Le Calame（毛里塔尼亚）", kind="rss", url="https://lecalame.info/?q=rss.xml", language="fr",
         credibility="local", country_hint="MRT", interval_min=120),
    # ---- 已覆盖国家的第二信源，偏商业与矿业
    dict(name="BusinessDay（尼日利亚）", kind="rss", url="https://businessday.ng/feed/", language="en",
         credibility="mainstream", country_hint="NGA", interval_min=60),
    dict(name="Nairametrics（尼日利亚）", kind="rss", url="https://nairametrics.com/feed/", language="en",
         credibility="local", country_hint="NGA", interval_min=60),
    dict(name="Nation（肯尼亚）", kind="rss", url="https://nation.africa/kenya/rss.xml", language="en",
         credibility="mainstream", country_hint="KEN", interval_min=60),
    dict(name="Moneyweb（南非）", kind="rss", url="https://www.moneyweb.co.za/feed/", language="en",
         credibility="mainstream", country_hint="ZAF", interval_min=60),
    dict(name="Carta de Moçambique（莫桑比克）", kind="rss", url="https://cartamz.com/feed/", language="pt",
         credibility="local", country_hint="MOZ", interval_min=60),
    dict(name="Diggers News（赞比亚）", kind="rss", url="https://diggers.news/feed/", language="en",
         credibility="local", country_hint="ZMB", interval_min=60),
    # ---- 泛非行业与商业媒体：基建、能源、矿业、投资
    dict(name="Construction Review Online（非洲基建）", kind="rss", url="https://constructionreviewonline.com/feed/", language="en",
         credibility="mainstream", interval_min=120),
    dict(name="Energy Capital & Power（非洲能源）", kind="rss", url="https://energycapitalpower.com/feed/", language="en",
         credibility="mainstream", interval_min=120),
    dict(name="Mining Technology（矿业）", kind="rss", url="https://www.mining-technology.com/feed/", language="en",
         credibility="mainstream", interval_min=120),
    dict(name="African Business（非洲商业）", kind="rss", url="https://african.business/feed", language="en",
         credibility="mainstream", interval_min=120),
    dict(name="The Africa Report（非洲商业政治）", kind="rss", url="https://www.theafricareport.com/feed/", language="en",
         credibility="mainstream", interval_min=120),
    dict(name="How We Made It In Africa（非洲商业）", kind="rss", url="https://www.howwemadeitinafrica.com/feed/", language="en",
         credibility="mainstream", interval_min=360),
    dict(name="Business Insider Africa", kind="rss", url="https://africa.businessinsider.com/rss", language="en",
         credibility="mainstream", interval_min=120),
    dict(name="The East African（东非）", kind="rss", url="https://www.theeastafrican.co.ke/rss.xml", language="en",
         credibility="mainstream", interval_min=120),
    dict(name="Jeune Afrique（法语非洲）", kind="rss", url="https://www.jeuneafrique.com/feed/", language="fr",
         credibility="mainstream", interval_min=120),
    dict(name="Africa News Agency（泛非）", kind="rss", url="https://www.africannewsagency.com/feed", language="en",
         credibility="mainstream", interval_min=120),
    # ---- 官方安全提示：各国旅行建议有更新时出一条（全球都有，流水线只留非洲）
    dict(name="英国外交部 · 旅行建议更新", kind="rss", url="https://www.gov.uk/foreign-travel-advice.atom", language="en",
         credibility="official", interval_min=360),
    dict(name="中国新闻网 · 国际", kind="rss", url="https://www.chinanews.com.cn/rss/world.xml", language="zh",
         credibility="mainstream", interval_min=60),
    # ---- 世界银行采购公告（公开接口，2026-11 实测）：一次取全球最近 300 条，约覆盖 10 天，流水线只留非洲。
    # 截止日期、发起机构、阶段、授标金额都来自接口字段，不靠大模型从正文里猜；个人咨询顾问类不收
    dict(name="世界银行 · 采购公告（非洲）", kind="worldbank", url="https://search.worldbank.org/api/v2/procnotices",
         query="notice_type_exact=Invitation for Bids^Request for Expression of Interest^General Procurement Notice"
               "^Invitation for Prequalification",
         language="en", credibility="official", fetch_full_text=False, interval_min=360),
    dict(name="世界银行 · 工程合同授标（非洲）", kind="worldbank", url="https://search.worldbank.org/api/v2/procnotices",
         query="notice_type_exact=Contract Award&procurement_group_exact=CW&rows=200",
         language="en", credibility="official", fetch_full_text=False, interval_min=720),
    # GDELT 限流严格，2026-11 实测两次都被断开连接，默认停用；在「信源与采集」页可以手动启用
    dict(name="GDELT · 中资在非项目", kind="gdelt", language="en", credibility="mainstream", interval_min=180,
         enabled=False,
         query='(Chinese OR China) (mine OR mining OR quarry OR project OR factory) '
               '(Kenya OR Congo OR Zambia OR Ghana OR Nigeria OR Tanzania)'),
]

NEWSDATA_SOURCES = tuple(
    dict(name=f"NewsData.io · {region}", kind="newsdata", url=NEWSDATA_URL,
         query=f"country={','.join(focus.NEWS_COUNTRY_CODES[code] for code in countries)}"
               "&category=business,politics,technology,health,environment",
         language="multi", credibility="mainstream", interval_min=60, fetch_full_text=False)
    for region, countries in (
        ("重点国第 1 组", focus.FOCUS_COUNTRIES[:5]),
        ("重点国第 2 组", focus.FOCUS_COUNTRIES[5:10]),
        ("重点国第 3 组", focus.FOCUS_COUNTRIES[10:]),
    )
)

# 原型中的 4 组已核验样例（伊图里与南基伍拆成两个事件）
SAMPLE_EVENTS = [
    dict(
        title="肯尼亚奈瓦沙中资采石作业点污染抗议，NEMA 停工、法院签发保全令",
        summary="纳库鲁郡奈瓦沙 Kedong 一处采石作业点的粉尘与爆破噪音影响社区、学校和酒店经营；300 余名居民进入现场抗议并计划持续示威。"
                "NEMA 发出停工令，法院签发保全令。报道称作业无证。",
        country="KEN", countries=["KEN"], industry="mining", segment="extraction", subtypes=["quarry"],
        risk_tags=["eco_compliance", "labor_community", "legal"], severity="medium", evidence_level="fact",
        locations=["Naivasha", "Kedong", "Nakuru"], organizations=["NEMA"], china_related=True,
        event_date=date(2026, 10, 7), last_development_at=date(2026, 10, 8), source_count=2,
        attribution_note="企业身份待官方确认；「无证」为报道措辞。",
        evidence_note="前三段（事件、抗议、监管与司法介入）来自多信源核验：KBC 报道与现场多方陈述；经营影响为基于停工令与现场冲突的研判。",
    ),
    dict(
        title="南非华资服装厂豁免争议进入劳工法院",
        summary="南非一家华资服装厂的豁免争议进入劳工法院程序。具体豁免事项与企业主体以法院文书为准。",
        country="ZAF", countries=["ZAF"], industry="manufacturing", segment="light_industry",
        risk_tags=["legal", "labor_community"], severity="medium", evidence_level="fact", china_related=True,
        event_date=date(2026, 10, 6), last_development_at=date(2026, 10, 6), source_count=1,
        attribution_note="与在管项目仅有跨国用工议题相似，未识别合同、用工协议或属地法律适用关系。",
    ),
    dict(
        title="南非空管系统发现勒索软件早期阶段恶意程序",
        summary="南非空中交通与导航服务公司（ATNS）系统中发现处于早期阶段的勒索软件恶意程序。",
        country="ZAF", countries=["ZAF"], industry="infrastructure", segment="transport",
        risk_tags=["cyber"], mechanisms=["aviation"], severity="watch", evidence_level="fact",
        organizations=["ATNS"], event_date=date(2026, 9, 18), last_development_at=date(2026, 9, 18), source_count=1,
        attribution_note="事件事实已核验；是否影响具体航线与服务商未核实。",
    ),
    dict(
        title="刚果（金）伊图里朱古非正规金矿遭袭，涉中国公民伤亡",
        summary="2021 年 11 月，伊图里省朱古地区一处非正规 / 小型金矿作业点遭武装袭击，造成人员伤亡与失踪，涉及中国公民。",
        country="COD", countries=["COD"], industry="mining", segment="extraction", subtypes=["gold"],
        risk_tags=["public_security"], severity="high", evidence_level="fact", china_related=True,
        locations=["Ituri", "Djugu"], organizations=["CODECO"],
        event_date=date(2021, 11, 24), last_development_at=date(2021, 11, 24), source_count=2,
        attribution_note="军方与地方信源指认 CODECO，组织本身未认领。",
    ),
    dict(
        title="南基伍 Mukera 村附近矿场遭袭，中国公民被绑架",
        summary="2021 年 11 月，南基伍省 Mukera 村附近矿场遭武装分子袭击，中国公民被绑架。此前 2021 年 8 月省级停业令已覆盖同辖区矿场。",
        country="COD", countries=["COD"], industry="mining", segment="extraction",
        risk_tags=["public_security", "policy"], severity="high", evidence_level="fact", china_related=True,
        locations=["South Kivu", "Mukera"],
        event_date=date(2021, 11, 21), last_development_at=date(2021, 11, 21), source_count=2,
        attribution_note="实施者不明，不应归因于任何具体组织；停业令早于袭击，二者不构成前后因果。",
    ),
]

PROJECTS = [
    dict(code="Q1", name="奈瓦沙 Kedong 采石作业点（案例 A）", country="KEN", industry="mining", segment="extraction",
         subtype="quarry", region="纳库鲁郡", location="奈瓦沙 Kedong", status="operating", data_status="verified_sample",
         note="原型案例 A：仅对该具体作业点建立直接影响。",
         dependencies=[dict(kind="site", name="Kedong 采石作业点", aliases=["Kedong"])]),
    dict(code="M1", name="中非铜钴开采示范项目", country="COD", industry="mining", segment="extraction", subtype="cobalt",
         region="卢阿拉巴省", location="科卢韦齐", status="operating", data_status="prototype_demo",
         dependencies=[
             dict(kind="route", name="科卢韦齐—卢本巴希外运路线", aliases=["Kolwezi-Lubumbashi", "N39"], mechanism="road"),
             dict(kind="power", name="SNEL 供电", aliases=["SNEL"], mechanism="power"),
         ]),
    dict(code="M2", name="南部非洲铜矿冶炼示范项目", country="ZMB", industry="mining", segment="smelting", subtype="copper",
         region="铜带省", location="基特韦", status="construction", data_status="prototype_demo",
         dependencies=[
             dict(kind="power", name="ZESCO 供电", aliases=["ZESCO"], mechanism="power"),
             dict(kind="port", name="达累斯萨拉姆港外运走廊", aliases=["Dar es Salaam port", "TAZARA"], mechanism="port"),
         ]),
    dict(code="A1", name="东非花卉种植示范项目", country="KEN", industry="agriculture", segment="planting", subtype="flower",
         region="纳库鲁郡", location="奈瓦沙湖畔", status="operating", data_status="prototype_demo",
         dependencies=[
             dict(kind="site", name="奈瓦沙种植基地", aliases=["Naivasha"]),
             dict(kind="airport", name="JKIA 航空冷链出口", aliases=["JKIA", "Jomo Kenyatta International Airport"],
                  mechanism="aviation"),
             dict(kind="water", name="奈瓦沙湖取水许可", aliases=["Lake Naivasha"], mechanism="water"),
         ]),
    dict(code="A2", name="西非咖啡加工示范项目", country="GHA", industry="agriculture", segment="processing",
         subtype="coffee", region="阿散蒂省", location="库马西", status="operating", data_status="prototype_demo",
         dependencies=[
             dict(kind="port", name="特马港", aliases=["Tema port", "Port of Tema"], mechanism="port"),
             dict(kind="power", name="ECG 供电", aliases=["Electricity Company of Ghana"], mechanism="power"),
         ]),
]

FOLLOWS = [
    dict(target_type="country", target_value="KEN", pref="all"),
    dict(target_type="industry", target_value="mining", pref="major"),
    dict(target_type="risk_tag", target_value="eco_compliance", pref="all"),
]


def seed_newsdata_sources(session) -> int:
    if not get_settings().newsdata_api_key.get_secret_value():
        return 0
    existing = set(session.scalars(select(Source.name).where(Source.kind == "newsdata")))
    missing = [source for source in NEWSDATA_SOURCES if source["name"] not in existing]
    session.add_all(Source(**source) for source in missing)
    return len(missing)


def seed(demo: bool = True) -> str:
    db.init_db()
    added = {"sources": 0, "events": 0, "projects": 0, "follows": 0}
    with db.SessionLocal() as session:
        for data in SOURCES:
            if not session.scalar(select(Source.id).where(Source.name == data["name"])):
                session.add(Source(**data))
                added["sources"] += 1
        added["sources"] += seed_newsdata_sources(session)
        if not demo:
            session.commit()
            return f"已导入：信源 {added['sources']}"

        new_events = []
        for data in SAMPLE_EVENTS:
            if session.scalar(select(Event.id).where(Event.title == data["title"])):
                continue
            now = utcnow()
            ev = Event(kind="risk", data_status="verified_sample", review_status="confirmed", labels_locked=True,
                       article_count=0, first_seen_at=now, last_seen_at=now, **data)
            session.add(ev)
            new_events.append(ev)
            added["events"] += 1
        for data in PROJECTS:
            if session.scalar(select(Project.id).where(Project.code == data["code"])):
                continue
            deps = data.pop("dependencies")
            session.add(Project(dependencies=[Dependency(**d) for d in deps], **data))
            data["dependencies"] = deps
            added["projects"] += 1
        for data in FOLLOWS:
            if not session.scalar(select(Follow.id).where(Follow.target_type == data["target_type"],
                                                          Follow.target_value == data["target_value"])):
                session.add(Follow(**data))
                added["follows"] += 1
        session.flush()

        process_events(session, {ev.id: "created" for ev in new_events})
        _verify_case_a(session)
        session.commit()
    return "已导入：" + "，".join(f"{k} {v}" for k, v in added.items())


def _verify_case_a(session) -> None:
    """案例 A 走与界面相同的核验入口：具体地点 + 业务受扰证据齐全 → 已核实直接影响。"""
    rel = session.scalar(
        select(Relation).join(Project).join(Event)
        .where(Project.code == "Q1", Event.title.like("%奈瓦沙%"), Relation.tier == "pending")
    )
    if rel is None:
        return
    verify(
        session, rel,
        evidence=[{"kind": "location", "detail": "抗议现场与停工令所指均为奈瓦沙 Kedong 作业点（纳库鲁郡）", "source_url": ""}],
        disruption={"detail": "NEMA 停工令生效，法院签发保全令，作业点停工", "source_url": ""},
        reviewer="样例核验",
        note="原型案例 A：仅对该具体作业点建立直接影响；向其他项目扩展需逐项目核验。",
    )
