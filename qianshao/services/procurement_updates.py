"""Version official structured notices and match changes to private saved conditions."""
from datetime import date, timedelta
from urllib.parse import urlsplit

from sqlalchemy import select

from ..db import utcnow
from ..models import (Article, ProcurementFollow, ProcurementRevision, ProcurementSearch,
                      ProcurementUpdateRead, SavedNoticeSnapshot, Source)

FIELDS = {
    'original_title': '公告标题', 'country': '国家', 'category': '采购类别',
    'stage': '公告阶段', 'deadline': '截止日期', 'issuer': '采购机构',
    'amount': '金额', 'reference': '公告编号', 'published_at': '公告发布日期', 'body': '公告正文',
    'notice_type': '公告类型', 'deadline_details': '截止说明（原公告）',
    'procurement_details': '采购方式（原公告）',
}


def official(source):
    return source.kind == 'worldbank' and urlsplit(source.url).hostname == 'search.worldbank.org'


def snapshot(article, source):
    from ..api.public import _procurement_item, procurement_today
    if not official(source) or not article.relevant:
        return None
    item = _procurement_item(article, source, procurement_today())
    if not item:
        return None
    header, _, body = (article.summary or '').partition('\n\n')
    lines = header.splitlines()
    return item | {'body': body[:12000],
                   'deadline_details': next((s.removeprefix('Deadline:').strip() for s in lines if s.startswith('Deadline:')), ''),
                   'procurement_details': next((s.removeprefix('Procurement:').strip() for s in lines if s.startswith('Procurement:')), '')}


def record(session, article, source, before=None):
    after = snapshot(article, source)
    if not after:
        return
    changed = [key for key in FIELDS if before and before.get(key) != after.get(key)]
    if before and not changed:
        return
    session.add(ProcurementRevision(article_id=article.id, before=before or {}, after=after,
                                    changed_fields=changed))


def matches(item, filters, today):
    """Same field semantics as procurement_catalog, evaluated at the reading date."""
    if not item:
        return False
    deadline = date.fromisoformat(item['deadline']) if item.get('deadline') else None
    days = (deadline - today).days if deadline else None
    status = 'awarded' if item.get('stage') == 'awarded' else 'closed' if days is not None and days < 0 else 'active'
    for key in ('country', 'category'):
        if filters.get(key) and filters[key] != item.get(key):
            return False
    if filters.get('status', 'active') not in ('all', status):
        return False
    due = filters.get('due_days')
    if due is not None and (status != 'active' or days is None or not 0 <= days <= due):
        return False
    term = filters.get('q', '').strip().casefold()
    return not term or term in ' '.join(str(item.get(key, '')) for key in
        ('title', 'original_title', 'country_name', 'issuer', 'reference', 'category_name')).casefold()


def context(session, user):
    from .membership import access
    from ..api.public import procurement_today
    scope = access(session, user)['products']['intelligence']['scope']
    follows = {r.article_id: (r, s) for r, s in session.execute(
        select(ProcurementFollow, SavedNoticeSnapshot).join(SavedNoticeSnapshot,
            (SavedNoticeSnapshot.user_id == ProcurementFollow.user_id) &
            (SavedNoticeSnapshot.article_id == ProcurementFollow.article_id))
        .where(ProcurementFollow.user_id == user.id, ProcurementFollow.stage != 'dismissed'))}
    searches = session.scalars(select(ProcurementSearch).where(
        ProcurementSearch.user_id == user.id, ProcurementSearch.enabled.is_(True))).all()
    return scope, follows, searches, procurement_today()


def reasons(row, ctx):
    scope, follows, searches, today = ctx
    # Both sides must fit today's scope; a country/category correction cannot leak an old scope.
    for item in (row.before, row.after):
        if item and any(scope.get(k) and item.get(field) not in scope[k]
                        for k, field in [('countries', 'country'), ('categories', 'category')]):
            return []
    result = []
    if row.article_id in follows:
        _, saved = follows[row.article_id]
        if row.observed_at >= saved.saved_at:
            result.append('已收藏公告')
    else:
        for _, saved in follows.values():
            if (row.observed_at >= saved.saved_at and saved.data.get('reference')
                    and any(saved.data.get('reference') == item.get('reference')
                            and saved.data.get('country') == item.get('country')
                            for item in (row.before, row.after))):
                result.append('收藏公告同编号后续公告')
                break
    for search in searches:
        if row.observed_at >= search.created_at and any(matches(item, search.filters, today)
                                                       for item in (row.before, row.after)):
            result.append('保存条件：' + search.name)
    return result


def visible_query():
    return (select(ProcurementRevision, Source).join(Article, Article.id == ProcurementRevision.article_id)
            .join(Source, Source.id == Article.source_id)
            .where(Article.relevant.is_(True), Source.enabled.is_(True), Source.kind == 'worldbank',
                   ProcurementRevision.observed_at >= utcnow() - timedelta(days=30)))


def output(row, why, read):
    return {'id': row.id, 'notice_id': row.article_id, 'kind': 'changed' if row.before else 'new',
            'notice': row.after, 'observed_at': row.observed_at.isoformat() + 'Z',
            'reasons': why, 'read': read,
            'changes': [{'field': key, 'label': FIELDS[key],
                         'before': row.before.get(key), 'after': row.after.get(key),
                         'before_text': row.before.get({'country': 'country_name', 'category': 'category_name', 'stage': 'stage_name'}.get(key, key)),
                         'after_text': row.after.get({'country': 'country_name', 'category': 'category_name', 'stage': 'stage_name'}.get(key, key))}
                        for key in row.changed_fields if key in FIELDS and key != 'body'],
            'body_changed': 'body' in row.changed_fields}


def feed(session, user, limit, before_id=None):
    ctx = context(session, user)
    query = visible_query()
    if before_id:
        query = query.where(ProcurementRevision.id < before_id)
    candidates = session.execute(query.order_by(ProcurementRevision.id.desc()).limit(501)).all()
    read_ids = set(session.scalars(select(ProcurementUpdateRead.revision_id).where(
        ProcurementUpdateRead.user_id == user.id, ProcurementUpdateRead.revision_id.in_([r.id for r, _ in candidates]))))
    items, scanned, last = [], 0, None
    for row, source in candidates[:500]:
        scanned += 1
        last = row.id
        why = reasons(row, ctx) if official(source) else []
        if why:
            items.append(output(row, why, row.id in read_ids))
        if len(items) >= limit:
            break
    return {'items': items, 'next_before_id': last if len(candidates) > scanned else None,
            'coverage': '最近30天已入库的新增与变更，按收藏和保存条件匹配。页面刷新读取入库结果；变化范围限于已采集的公告字段与正文摘要，附件及准确时刻请核对官方原文。尚未启用邮件或外部推送。'}
