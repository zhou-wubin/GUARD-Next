from datetime import date
from sqlalchemy import select
from .models import EditorialEntry

# 精选目录只给简短说明并链接原始页面；原创稿件保持草稿，由运营人员整理后发布。
ENTRIES = [
    dict(slug='south-africa-country-reference',kind='guide',title='南非投资合作指南 · 外部参考',country='ZAF',
         summary='国别研究资料入口，供查阅投资环境与营商规则。GUARD 自编指南将由编辑另行整理发布。',
         source_name='上海企业出海平台 / 商务部相关编制机构',source_date=date(2026,12,4),
         source_url='https://desk.sh.gov.cn/zxfw/yjbg/gb/xyfz/nf/20261204/173c957105f74d8893d3fca49ad1c24c.html'),
    dict(slug='congo-mining-reference',kind='research',title='刚果（金）矿业研究 · 外部参考',country='COD',industry='矿业',
         summary='外部行业研究入口，作为矿业市场资料检索的起点。该报告并非 GUARD 原创研究。',source_name='上海企业出海平台 / 上海对外经贸大学相关研究机构',source_date=date(2026,12,7),
         source_url='https://desk.sh.gov.cn/zxfw/yjbg/hybg/cgnyzykf/20261207/e83dfb78efb54005bcf215fdab01dd7f.html'),
    dict(slug='shanghai-odi-process-reference',kind='procedure',title='境外投资办理指引 · 上海属地参考',
         summary='上海商务、发改等境外投资办理入口。适用地区为上海，湖南及其他地区应另行核实属地办理要求。',
         source_name='上海企业出海综合服务平台',source_url='https://desk.sh.gov.cn/bszn/dwtz/'),
    dict(slug='mining-indaba-2027',kind='conference',title='Mining Indaba 2027 · 非洲矿业投资大会',country='ZAF',industry='矿业',
         summary='面向矿业企业、投资人和项目服务商的交流线索。可查看官方议程、参会与展商入口。',
         source_name='Mining Indaba 官方网站',source_url='https://miningindaba.com/',event_start=date(2027,2,8),event_end=date(2027,2,11),
         venue='开普敦 CTICC，南非',organizer='Mining Indaba',participation='线下参会 / 展商咨询'),
    dict(slug='africa-energy-indaba-2027',kind='exhibition',title='Africa Energy Indaba 2027 · 能源展览',country='ZAF',industry='能源',
         summary='非洲能源展览线索，涉及电力、可再生能源、输配电和相关设备。参展条件与费用以主办方公布为准。',
         source_name='Africa Energy Indaba 官方网站',source_url='https://africaenergyindaba.com/events/exhibition/',event_start=date(2027,3,2),event_end=date(2027,3,4),
         venue='开普敦 CTICC，南非',organizer='Africa Energy Indaba',participation='线下观展 / 参展咨询'),
    dict(slug='iatf-2027-lagos',kind='exhibition',title='IATF 2027 · 非洲内部贸易博览会',country='NGA',industry='综合贸易',
         summary='拉各斯举办的综合贸易与投资展会线索。关注商品展示、企业对接与贸易投资议程，具体安排继续核对官方更新。',
         source_name='IATF 官方网站',source_url='https://www.iatf.africa/events/tradeshow',event_start=date(2027,11,5),event_end=date(2027,11,11),
         venue='拉各斯，尼日利亚',organizer='Afreximbank / 非盟 / AfCFTA 秘书处',participation='观展 / 买家与展商报名'),
    dict(slug='itc-supply-chain-learning',kind='training',title='ITC 供应链与采购学习入口',industry='供应链',
         summary='国际贸易中心的供应链学习资源，涵盖采购、物流、供应商管理等主题。课程形式与开放时间以平台目录为准。',
         source_name='International Trade Centre',source_url='https://supplychain.intracen.org/',organizer='International Trade Centre',participation='在线课程入口',venue='线上'),
    dict(slug='ghana-gepa-export-school',kind='training',title='加纳 GEPA Export School · 出口营销培训入口',country='GHA',industry='贸易',
         summary='加纳出口促进机构的课程入口，涉及出口流程、市场研究、合同与展会参与。当前具体开班日期尚需向主办方核实。',
         source_name='Ghana Export Promotion Authority',source_url='https://www.gepaghana.org/guide-to-export/gepa-export-school/',organizer='Ghana Export Promotion Authority',participation='排期及报名条件待核实',venue='具体地点见主办方安排'),
]


def seed_editorial(session):
    added=0
    for data in ENTRIES:
        if session.scalar(select(EditorialEntry.id).where(EditorialEntry.slug==data['slug'])): continue
        session.add(EditorialEntry(**data,status='published',authorship='reference',visibility='public',tags=[data.get('industry') or '出海']))
        added+=1
    for slug,kind,title,country in [('ghana-guide','guide','加纳市场进入指南','GHA'),('west-africa-project-research','research','西非工程项目机会研究','GHA'),('hunan-odi-procedure','procedure','湖南企业境外投资办事参考',''),('guard-export-training','training','GUARD 出海项目研习计划','')]:
        if not session.scalar(select(EditorialEntry.id).where(EditorialEntry.slug==slug)):
            session.add(EditorialEntry(slug=slug,kind=kind,title=title,country=country,authorship='original',status='draft',visibility='member'))
    session.flush()
    return added
