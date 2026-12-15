"""Operator-only provenance and review. No public or tenant routes."""
import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..catalog_pipeline import digest
from ..data_engine import DOMAINS, now, uid
from ..db import get_session
from ..models import User
from ..services import audit
from .deps import require

router = APIRouter(prefix='/api/admin/catalog',dependencies=[Depends(require('operator'))])


def ready(session):
    if not inspect(session.connection()).has_table('de_migrations'):
        raise HTTPException(503,'数据目录尚未迁移')


@router.get('')
def overview(status: str=Query('conflict',pattern='^(conflict|pending|accepted|rejected)$'),
             kind: str='', q: str=Query('',max_length=100), offset: int=Query(0,ge=0),
             session: Session=Depends(get_session)):
    ready(session)
    if kind and kind not in DOMAINS:
        raise HTTPException(422,'未知数据域')
    summary={r.kind:r for r in session.execute(text('SELECT * FROM de_domain_summary'))}
    domains=[dict(kind=k,label=v,entities=summary[k].entities if k in summary else 0,
                  outstanding=summary[k].outstanding if k in summary else 0) for k,v in DOMAINS.items()]
    params=dict(kind=kind,status=status,q=q.strip(),offset=offset)
    where=""" FROM de_field_claims c JOIN de_entities e ON c.entity_id=e.id
      JOIN de_source_snapshots s ON s.id=c.snapshot_id
      WHERE (:kind='' OR e.kind=:kind) AND (instr(lower(e.name),lower(:q))>0 OR instr(lower(e.business_code),lower(:q))>0
      OR instr(lower(s.source_url),lower(:q))>0)"""
    counts=dict(session.execute(text('SELECT c.review_status,count(*)'+where+' GROUP BY c.review_status'),params).all())
    rows=session.execute(text("""SELECT c.id,e.kind,e.business_code,e.name,c.field_name,c.normalized_value,
        c.observed_at,c.review_status,c.reviewer""" + where +
        ' AND c.review_status=:status ORDER BY c.observed_at DESC,c.id LIMIT 25 OFFSET :offset'),params)
    return dict(domains=domains,counts=counts,items=[dict(x) for x in rows.mappings()])


@router.get('/{claim_id}')
def detail(claim_id:UUID, session:Session=Depends(get_session)):
    ready(session)
    params=dict(id=str(claim_id))
    row=session.execute(text("""SELECT c.*,e.business_code,e.kind,e.name,s.sha256,s.source_url,s.fetched_at,p.payload
      FROM de_field_claims c JOIN de_entities e ON c.entity_id=e.id JOIN de_source_snapshots s ON s.id=c.snapshot_id
      JOIN de_snapshot_payloads p ON p.snapshot_id=s.id WHERE c.id=:id"""),params).mappings().first()
    if not row:
        raise HTTPException(404,'记录不存在')
    item=dict(row)
    payload=item.pop('payload')
    if digest(payload)!=item['sha256']:
        raise HTTPException(409,'原始快照校验失败')
    # Only disclose the reference identifiers, not the full snapshot or restricted URLs.
    record=json.loads(payload)
    item['sources']=record.get('sources',[])
    if item['kind']=='procurement':
        item['notice_url']=record['url']
        item['article_id']=record['article_id']
    item['reviews']=[dict(x) for x in session.execute(text(
        'SELECT actor,result,reason,reviewed_at FROM de_review_log WHERE claim_id=:id ORDER BY reviewed_at'),params).mappings()]
    item['verified']=session.scalar(text('SELECT normalized_value FROM de_verified_facts WHERE entity_id=:eid AND field_name=:field'),
                                    {'eid':item['entity_id'],'field':item['field_name']})
    uncertain = item['field_name']=='status' and item['normalized_value'] in ('"conflicting"', '"unverified"')
    item['can_accept'] = (item['review_status'] in ('pending','conflict') and not uncertain
                          and item['normalized_value'] is not None and item['verified'] is None)
    return item


class Decision(BaseModel):
    accept: bool
    reason: str=Field(min_length=2,max_length=500)
    sha256: str=Field(pattern='^[0-9a-f]{64}$')


@router.post('/{claim_id}/review')
def review(claim_id:UUID,body:Decision,user:User=Depends(require('operator')),session:Session=Depends(get_session)):
    item=detail(claim_id,session)
    if len(body.reason.strip())<2:
        raise HTTPException(422,'请填写核验依据')
    if item['sha256']!=body.sha256 or item['review_status'] not in ('conflict','pending'):
        raise HTTPException(409,'记录已变更，请刷新后重试')
    if body.accept and not item['can_accept']:
        raise HTTPException(409,'缺少明确值或已有核验结论，请复查原始证据')
    params=dict(id=str(claim_id),actor='user:'+str(user.id),ts=now().isoformat(),
                reason=body.reason.strip(),result='accepted' if body.accept else 'rejected')
    try:
        changed=session.execute(text("""UPDATE de_field_claims SET review_status=:result,reviewer=:actor,reviewed_at=:ts
                WHERE id=:id AND review_status IN ('pending','conflict')"""),params)
        if changed.rowcount!=1:
            raise HTTPException(409,'此记录已被其他人处理')
        session.execute(text("""INSERT INTO de_review_log (id,claim_id,actor,result,reason,reviewed_at)
            VALUES (:log,:id,:actor,:result,:reason,:ts)"""),params | {'log':uid()})
        audit.record(session,user,'catalog.review','field_claim',str(claim_id),item['business_code']+' '+params['result'])
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409,'该字段已有核验结论') from None
    return {'result':params['result']}
