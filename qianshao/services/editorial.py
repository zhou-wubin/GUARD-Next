"""活动目录的来源巡检：只检查白名单官方页面，检测变化后交给编辑复核，不自动生成日期。"""
import hashlib
from datetime import timedelta
from urllib.parse import urlsplit
from sqlalchemy import or_, select
from .. import db
from ..db import utcnow
from ..models import EditorialEntry
from ..pipeline.fetchers import PoliteClient

MONITOR_HOSTS = {'miningindaba.com','africaenergyindaba.com','www.iatf.africa','2025.iatf.africa',
                 'www.gepaghana.org','supplychain.intracen.org','desk.sh.gov.cn'}


def refresh_sources(limit=4):
    cutoff=utcnow()-timedelta(hours=24)
    with db.SessionLocal() as session:
        ids=session.scalars(select(EditorialEntry.id).where(EditorialEntry.status=='published',
            or_(EditorialEntry.source_checked_at.is_(None),EditorialEntry.source_checked_at<cutoff))
            .order_by(EditorialEntry.source_checked_at.asc().nulls_first(),EditorialEntry.id).limit(limit)).all()
    checked=0
    for id in ids:
        with db.SessionLocal() as session:
            row=session.get(EditorialEntry,id)
            if urlsplit(row.source_url).hostname not in MONITOR_HOSTS:
                row.source_check_status='not_monitored'; row.source_checked_at=utcnow(); session.commit(); continue
            try:
                with PoliteClient(timeout=12) as client:
                    response=client.get(row.source_url,follow_redirects=False)
                    if response.status_code != 200: raise ValueError('原站未返回可读取页面')
                    # 只保留规范化正文的摘要指纹，避免存储或复制整篇第三方报告。
                    from ..pipeline.fetchers import clean_text, strip_html
                    text=clean_text(strip_html(response.text))
                    if len(text)<150: raise ValueError('原站内容过少或需要动态加载')
                    digest=hashlib.sha256(text.encode()).hexdigest()
                row.source_check_status='changed' if row.source_hash and row.source_hash != digest else 'ok'
                # 变化状态需编辑确认；后续相同响应不能自动抹掉待复核标记。
                row.source_error=''
                if not row.source_hash: row.source_hash=digest
            except Exception as exc:
                row.source_check_status='error'; row.source_error=type(exc).__name__
            row.source_checked_at=utcnow()
            session.commit(); checked+=1
    return {'checked':checked}
