"""保留客户已收藏公告的快照，到期后不重新读取付费索引更新。"""
from urllib.parse import urlsplit
from sqlalchemy import select
from ..models import Article,ProcurementFollow,SavedNoticeSnapshot,Source

def snapshot_data(session,article_id):
    from ..api.public import _procurement_item,procurement_today
    article=session.get(Article,article_id)
    source=session.get(Source,article.source_id) if article and article.source_id else None
    if source and source.kind=='worldbank' and urlsplit(source.url).hostname=='search.worldbank.org':
        item=_procurement_item(article,source,procurement_today())
        if item:return item
    return {'id':article_id,'title':'已收藏公告（原记录暂不可用）','country_name':'','category_name':'','stage_name':'','status':'unknown','deadline':None,'days_remaining':None,'url':''}

def backfill(session):
    count=0
    for row in session.scalars(select(ProcurementFollow)):
        if session.get(SavedNoticeSnapshot,(row.user_id,row.article_id)) is None:
            session.add(SavedNoticeSnapshot(user_id=row.user_id,article_id=row.article_id,data=snapshot_data(session,row.article_id)));count+=1
    session.flush();return count
