from datetime import datetime, timedelta, timezone
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from ..db import get_session, utcnow
from ..models import Article, Membership, MembershipRequest, ProcurementFollow, ProcurementSearch, SavedNoticeSnapshot, Source, User, ProcurementRevision, ProcurementUpdateRead
from ..services import audit, auth, membership
from .deps import current_user, require
from .public import _procurement_item, procurement_catalog, procurement_today, preview_key

router = APIRouter(prefix="/api/member", tags=["会员工作台"])
admin_router = APIRouter(prefix="/api/admin/memberships", dependencies=[Depends(require("admin"))])


def member(request: Request, session: Session = Depends(get_session)):
    return membership.require_product(request,session,'intelligence')


class SearchFilters(BaseModel):
    q: str = Field("", max_length=100)
    country: str = Field("", max_length=3)
    category: str = Field("", max_length=10)
    status: Literal["active", "awarded", "closed", "all"] = "active"
    due_days: int | None = Field(None, ge=0, le=365)


class FollowIn(BaseModel):
    stage: Literal["saved", "reviewing", "participating", "dismissed"] = "saved"
    note: str = Field("", max_length=3000)


class SearchIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    filters: SearchFilters


class RequestIn(BaseModel):
    note: str = Field("", max_length=1000)


class GrantIn(BaseModel):
    enabled: bool
    days: int = Field(30, ge=1, le=1095)


def notice(session, notice_id):
    result = session.execute(select(Article, Source).join(Source, Article.source_id == Source.id)
                             .where(Article.id == notice_id, Article.relevant.is_(True), Source.enabled.is_(True), Source.kind == "worldbank")).first()
    if not result or urlsplit(result[1].url).hostname != "search.worldbank.org":
        raise HTTPException(404, "公告不存在或信源已停用")
    article, source = result
    item = _procurement_item(article, source, procurement_today())
    if not item:
        raise HTTPException(404, "公告不可用")
    return article, item


def follow_out(row):
    return {"notice_id": row.article_id, "stage": row.stage, "note": row.note,
            "updated_at": row.updated_at.isoformat()+"Z"}


@router.get('/procurement-updates')
def procurement_updates_feed(limit: int = Query(20, ge=1, le=100), before_id: int | None = Query(None, ge=1),
                             user: User = Depends(member), session: Session = Depends(get_session)):
    from ..services.procurement_updates import feed
    return feed(session, user, limit, before_id)


@router.put('/procurement-updates/{revision_id}/read')
def read_procurement_update(revision_id: int, user: User = Depends(member), session: Session = Depends(get_session)):
    from ..services.procurement_updates import context, official, reasons, visible_query
    pair = session.execute(visible_query().where(ProcurementRevision.id == revision_id)).first()
    if not pair or not official(pair[1]) or not reasons(pair[0], context(session, user)):
        raise HTTPException(404, '更新不存在或不在当前关注与授权范围内')
    row = session.get(ProcurementUpdateRead, (user.id, revision_id))
    if row is None:
        session.add(ProcurementUpdateRead(user_id=user.id, revision_id=revision_id))
    session.commit()
    return {'read': True}


@router.get("/access")
def access(user: User = Depends(current_user), session: Session = Depends(get_session)):
    application=session.get(MembershipRequest,user.id)
    return membership.access(session, user) | {"display_name": user.display_name, "role": user.role,
            "request_pending": bool(application and application.status == 'pending')}


@router.post("/requests", status_code=202)
def request_membership(body: RequestIn, user: User = Depends(current_user), session: Session = Depends(get_session)):
    if user.role != 'client': raise HTTPException(400,"团队账号无需申请客户会员")
    row=session.get(MembershipRequest,user.id)
    if row is None:
        row=MembershipRequest(user_id=user.id); session.add(row)
    elif row.status == 'pending':
        return {"status":"pending"}
    row.note=body.note.strip(); row.status='pending'; row.submitted_at=utcnow()
    session.commit(); return {"status":"pending"}


@router.get("/procurement")
def search(filters: SearchFilters = Depends(), limit: int = Query(20, ge=1, le=100),
           offset: int = Query(0, ge=0, le=2000), user: User = Depends(member), session: Session = Depends(get_session)):
    scope=membership.access(session,user)['products']['intelligence']['scope']
    data=procurement_catalog(session,**filters.model_dump(),limit=limit,offset=offset,allowed_countries=scope.get('countries'),allowed_categories=scope.get('categories'))
    follows = {r.article_id: follow_out(r) for r in session.scalars(select(ProcurementFollow).where(ProcurementFollow.user_id == user.id))}
    for item in data["items"]:
        item["follow"] = follows.get(item["id"])
    return data


@router.get("/procurement/{notice_id}")
def detail(notice_id: int, user: User = Depends(member), session: Session = Depends(get_session)):
    article,item=notice(session,notice_id)
    if not membership.has_product(session,user,'intelligence',country=item['country'],category=item['category']):raise HTTPException(403,'公告超出当前情报授权范围')
    follow = session.scalar(select(ProcurementFollow).where(ProcurementFollow.user_id == user.id, ProcurementFollow.article_id == notice_id))
    return item | {"body": (article.summary or "")[:12000], "follow": follow_out(follow) if follow else None,
                   "verification": "已接入世界银行结构化公告；参与资格、附件、更正与准确截止时刻请核对官方原文。", 
                   "checklist": ["核对公告编号、最新更正和附件", "核对企业资格、类似业绩及联合体要求", "确认报名、投标保证金和提交渠道", "确认截止时刻、时区与材料语言"]}


@router.get("/preview/{key}")
def resolve_preview(key: str, user: User = Depends(member), session: Session = Depends(get_session)):
    for item in procurement_catalog(session, public_only=True, limit=3)["items"]:
        if preview_key(item) == key:
            return detail(item["id"], user, session)
    raise HTTPException(404, "这条公告已退出公开精选，请按标题检索最新公告。")


@router.get("/follows")
def follows(user:User=Depends(current_user),session:Session=Depends(get_session)):
    result=[]
    for row in session.scalars(select(ProcurementFollow).where(ProcurementFollow.user_id==user.id).order_by(ProcurementFollow.updated_at.desc()).limit(200)):
        snap=session.get(SavedNoticeSnapshot,(user.id,row.article_id))
        item=snap.data if snap else {"id":row.article_id,"title":"已保存公告（快照暂不可用）","country_name":"","category_name":"","status":"unknown"}
        result.append(item|{"follow":follow_out(row),"snapshot_at":snap.saved_at.isoformat()+"Z" if snap else None})
    return {"items":result}


@router.put("/follows/{notice_id}")
def follow(notice_id:int,body:FollowIn,request:Request,user:User=Depends(current_user),session:Session=Depends(get_session)):
    row=session.scalar(select(ProcurementFollow).where(ProcurementFollow.user_id==user.id,ProcurementFollow.article_id==notice_id))
    if row is None:
        membership.require_product(request,session,'intelligence')
        _,item=notice(session,notice_id)
        if not membership.has_product(session,user,'intelligence',country=item['country'],category=item['category']):raise HTTPException(403,'公告超出当前情报授权范围')
        if session.scalar(select(func.count()).select_from(ProcurementFollow).where(ProcurementFollow.user_id==user.id))>=200:raise HTTPException(409,'收藏最多 200 条，请先整理现有记录')
        row=ProcurementFollow(user_id=user.id,article_id=notice_id);session.add(row)
        if session.get(SavedNoticeSnapshot,(user.id,notice_id)) is None:session.add(SavedNoticeSnapshot(user_id=user.id,article_id=notice_id,data=item))
    row.stage,row.note,row.updated_at=body.stage,body.note,utcnow()
    session.commit();return follow_out(row)


@router.get("/searches")
def searches(user: User = Depends(current_user), session: Session = Depends(get_session)):
    return [{"id": r.id, "name": r.name, "filters": r.filters} for r in session.scalars(select(ProcurementSearch).where(ProcurementSearch.user_id == user.id, ProcurementSearch.enabled.is_(True)).order_by(ProcurementSearch.id.desc()))]


@router.post("/searches", status_code=201)
def save_search(body: SearchIn, user: User = Depends(current_user), session: Session = Depends(get_session)):
    if session.scalar(select(func.count()).select_from(ProcurementSearch).where(ProcurementSearch.user_id == user.id, ProcurementSearch.enabled.is_(True))) >= 20:
        raise HTTPException(409, "最多保存 20 组检索条件")
    row = ProcurementSearch(user_id=user.id, name=body.name.strip(), filters=body.filters.model_dump())
    session.add(row); session.commit()
    return {"id": row.id, "name": row.name, "filters": row.filters}


@router.delete("/searches/{search_id}", status_code=204)
def archive_search(search_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    row = session.scalar(select(ProcurementSearch).where(ProcurementSearch.id == search_id, ProcurementSearch.user_id == user.id))
    if row is None:
        raise HTTPException(404, "条件不存在")
    row.enabled = False
    session.commit()


@admin_router.get("")
def memberships(session: Session = Depends(get_session)):
    applications={r.user_id:r for r in session.scalars(select(MembershipRequest).where(MembershipRequest.status=='pending'))}
    return [{"user_id": u.id, "username": u.username, "display_name": u.display_name, "role": u.role,
             "request_note": applications[u.id].note if u.id in applications else None,
             **membership.access(session, u)} for u in session.scalars(select(User).order_by(User.id))]


@admin_router.put("/{user_id}")
def grant(user_id: int, body: GrantIn, administrator: User = Depends(require("admin")), session: Session = Depends(get_session)):
    user = session.get(User, user_id)
    if user is None or user.role != "client":
        raise HTTPException(400, "请选择客户账号；团队角色由内部权限单独管理")
    row = session.get(Membership, user_id)
    if row is None:
        row = Membership(user_id=user_id); session.add(row)
    before = {"enabled": row.enabled, "expires_at": str(row.expires_at)}
    row.enabled = body.enabled
    # 从当前到期日续期；暂停或过期后重新开通从当前时间算起。
    base = max(utcnow(), row.expires_at) if row.enabled and row.expires_at and before['enabled'] else utcnow()
    row.expires_at = base + timedelta(days=body.days) if body.enabled else row.expires_at
    row.updated_at = utcnow()
    application=session.get(MembershipRequest,user_id)
    if application and body.enabled: application.status='approved'
    audit.record(session, administrator, "membership.update", "user", user_id, "调整客户会员权益", before,
                 {"enabled": row.enabled, "expires_at": row.expires_at.isoformat() if row.expires_at else None})
    session.commit()
    return membership.access(session, user)
