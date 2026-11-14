"""Install a small set of reviewed Chinese summaries of public sources."""

from datetime import date

from sqlalchemy import select

from . import db
from .models import KnowledgeClause

SOURCES = (
    {
        "country": "KEN", "topic": "tax", "title": "肯尼亚增值税（VAT）登记资格",
        "authority": "Kenya Revenue Authority", "reference": "VAT 指南 · Eligibility",
        "url": "https://www.kra.go.ke/individual/filing-paying/types-of-taxes/value-added-tax",
        "body": "税务局指引以年度应税供应额衡量登记义务。实际或预计达到 500 万肯尼亚先令的供应者须办理 VAT 登记，低于门槛者可以在满足规定条件后申请自愿登记。非居民通过互联网、电子网络或数字市场在肯尼亚提供相关供应时，应单独核对数字业务登记规则。",
    },
    {
        "country": "KEN", "topic": "tax", "title": "肯尼亚 VAT 登记门槛、期限与计算排除项",
        "authority": "Kenya Revenue Authority · KESRA", "reference": "VAT Act (Cap. 476) 第 34 条 · 2024-05 修订版",
        "url": "https://ikesra.kra.go.ke/server/api/core/bitstreams/de322346-9e9b-4dec-8afb-ee41b1dc09c0/content",
        "body": "这版第 34 条以任意连续 12 个月的应税供应评估登记。已发生或预计达到 500 万肯尼亚先令，或即将开业且合理预计超过该金额时，产生登记义务，通常须自义务产生起 30 日内申请。计算门槛时排除资本资产处置，以及仅因全部或部分出售业务或永久停业发生的供应。经数字渠道提供进口数字服务适用单独规则。",
    },
    {
        "country": "KEN", "topic": "labor", "title": "肯尼亚带薪年假（Annual Leave）",
        "authority": "Kenya Law", "reference": "Employment Act (Cap. 226) 第 28 条 · 2022-12-31 汇编版",
        "url": "https://new.kenyalaw.org/akn/ke/act/2007/11/eng%402022-12-31/source.pdf",
        "body": "该汇编版第 28 条规定，同一雇主下连续服务满 12 个月，员工有权享有至少 21 个工作日的全薪年假。若在一个假期累计周期中已连续工作至少 2 个月后终止雇用，每个完整服务月累计至少 1.75 天带薪年假。分段安排须取得员工同意，并核对相关协议。",
    },
    {
        "country": "GHA", "topic": "tax", "title": "加纳 2026 年 VAT 改革的货物经营者登记门槛",
        "authority": "Ghana Revenue Authority", "reference": "VAT 改革公告 · Act 1151",
        "url": "https://gra.gov.gh/news/portfolio/notice-to-all-vat-registered-taxpayers/",
        "effective_from": date(2026, 1, 1),
        "body": "税务局公告载明，自 2026 年 1 月 1 日实施的 VAT 改革，将货物经营者的增值税登记门槛提高至 750,000 加纳塞地。公告这项调整指向货物经营者。服务、跨境数字供应及混合经营的登记义务需结合税法条文另行查证。",
    },
    {
        "country": "GHA", "topic": "labor", "title": "加纳带薪年假（Annual Leave）",
        "authority": "Parliament of Ghana", "reference": "Labour Act, 2003 (Act 651) 第 20–25 条",
        "url": "https://repository.parliament.gh/items/b7841604-f48b-4e84-8879-37c5e1ac1527",
        "body": "议会资料所载第 20 条规定，劳动者在连续服务的日历年度内有权享有至少 15 个工作日全薪年假。第 21 条对非全年连续开展的工作设有连续服务认定条件。公共假日和符合规定的病假等情形另有规则，适用时应查看第 22–25 条。",
    },
    {
        "country": "ZAF", "topic": "labor", "title": "南非带薪年假（Annual Leave）",
        "authority": "South African Department of Employment and Labour", "reference": "Basic Conditions of Employment Act 第 20 条 · 部门指南",
        "url": "https://www.labour.gov.za/DocumentCenter/Pages/Basic-Guide-to-Annual-Leave.aspx",
        "body": "南非用工部门指南列明，带薪年假的一般口径为每个年假周期至少 21 个连续日。双方有协议时，也可以每工作 17 天累积 1 天或每工作 17 小时累积 1 小时。公共假日不计入年假，另须查阅该法的适用范围和例外。",
    },
    {
        "country": "UGA", "topic": "law", "title": "乌干达公司注册官方入口",
        "authority": "Uganda Registration Services Bureau", "reference": "Business Registration 官方服务",
        "url": "https://ursb.go.ug/services/business-registration/",
        "body": "乌干达注册服务局（URSB）负责依法登记商业实体。该局的 Business Registration 页面提供企业名称与公司注册入口。新设本地公司、外国公司登记等业务应在官方服务里选择对应类型并核对所需资料。",
    },
    {
        "country": "RWA", "topic": "law", "title": "卢旺达公司注册官方入口",
        "authority": "Rwanda Revenue Authority", "reference": "Business registration 指引",
        "url": "https://www.rra.gov.rw/fileadmin/img/registration-taxpayers-benefit.html",
        "body": "卢旺达税务局指引将新企业注册指向卢旺达发展署（RDB）。通过 RDB 注册后，税务识别号 TIN 可见于登记证上的公司代码栏。注册申请以 RDB 官方流程为准，后续税务义务可在税务局指引中核对。",
    },
    {
        "country": "EGY", "topic": "tax", "title": "埃及增值税（VAT）强制登记门槛",
        "authority": "Egyptian Tax Authority", "reference": "增值税官方问答 · 强制登记",
        "url": "https://eta.gov.eg/ar/taxonomy/term/109",
        "body": "埃及税务局的增值税问答将一般强制登记门槛列为 50 万埃及镑，并指出附表商品和服务、分销代理、进口商、出口商不适用该门槛。跨境业务和特定商品应结合适用日期核对税法及后续修订。",
    },
)


def seed() -> int:
    db.init_db()
    with db.SessionLocal.begin() as session:
        existing = {tuple(row) for row in session.execute(select(
            KnowledgeClause.country, KnowledgeClause.topic, KnowledgeClause.url, KnowledgeClause.reference,
        ))}
        new = [KnowledgeClause(**row, source_type="official", active=True) for row in SOURCES
               if (row["country"], row["topic"], row["url"], row["reference"]) not in existing]
        session.add_all(new)
    return len(new)
