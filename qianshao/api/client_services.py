"""客户需求、明确报价与交付记录；报价确认不代表付款或自动开通权益。"""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..db import get_session, utcnow
from ..models import ClientServiceMessage, ClientServiceRequest, ClientServicePark, ClientProjectService, User
from ..services import audit
from .deps import current_user, require

router = APIRouter(prefix="/api/member/services", tags=["客户服务"])
admin_router = APIRouter(prefix="/api/admin/client-services", dependencies=[Depends(require("operator"))])
SERVICES = {"procurement":"情报订阅咨询","monitoring":"项目监测评估","research":"专题研究委托","project_support":"项目研判委托"}
STATES = {"submitted": "已提交", "clarifying": "需求沟通", "quoted": "待确认方案", "confirmed": "方案已确认",
          "in_progress": "服务进行中", "delivered": "已交付", "closed": "已结束"}
TRANSITIONS = {"submitted": {"submitted", "clarifying", "quoted", "closed"},
               "clarifying": {"clarifying", "quoted", "closed"}, "quoted": {"quoted", "clarifying", "closed"},
               "confirmed": {"confirmed", "in_progress", "closed"}, "in_progress": {"in_progress", "delivered", "closed"},
               "delivered": {"delivered", "closed"}, "closed": {"closed"}}
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

class NewRequest(BaseModel):
    service: Literal["procurement", "monitoring", "research", "project_support"]
    title: Text = Field(max_length=160)
    country: str = Field("", max_length=100)
    industry: str = Field("", max_length=100)
    brief: Text = Field(max_length=3000)
    notice_id: int | None = Field(None, ge=1)
    project_id: int | None = Field(None, ge=1)
    park_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100,
                                            pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")] | None = None

class RevisionIn(BaseModel):
    revision: int = Field(ge=1)

class MessageIn(RevisionIn):
    body: Text = Field(max_length=3000)

class ReviewIn(RevisionIn):
    status: Literal["submitted", "clarifying", "quoted", "confirmed", "in_progress", "delivered", "closed"]
    owner_id: int | None = None
    internal_note: str = Field("", max_length=3000)
    quote_cny: int | None = Field(None, ge=0, le=100000000, strict=True)
    scope: str = Field("", max_length=5000)
    due_date: date | None = None
    reply: str = Field("", max_length=3000)


def stamp(value): return value.isoformat()+"Z" if value else None

def business_day():
    return datetime.now(ZoneInfo("Asia/Shanghai")).date()


def next_action(row):
    """One state machine, with different instructions for each participant."""
    if row.status == "quoted":
        if not row.due_date or row.due_date < business_day():
            return ("交付日期已过，请联系运营更新方案", "请更新交付日期并重新报价", False)
        return ("请核对并确认方案", "等待客户确认方案", True)
    if row.status in ("confirmed", "in_progress") and row.due_date and row.due_date < business_day():
        return ("交付已逾期，可联系运营", "交付逾期，请跟进并回复客户", False)
    customer, operator = {
        "submitted": ("等待运营受理", "受理需求并分配负责人"),
        "clarifying": ("查看沟通记录，按需补充资料", "核对需求并准备方案"),
        "confirmed": ("方案已确认，等待启动", "确认执行安排并启动服务"),
        "in_progress": ("服务进行中，可查看进展", "跟进交付进度"),
        "delivered": ("查看交付说明和成果", "核对反馈后结束服务"),
        "closed": ("服务已结束，可回顾记录", "已结束"),
    }[row.status]
    return customer, operator, False


def output(row, internal=False):
    data = {key: getattr(row,key) for key in ["id", "service", "title", "country", "industry", "brief", "notice_id", "status", "quote_cny", "scope", "revision"]}
    data.update(service_name=SERVICES[row.service],status_name=STATES[row.status],due_date=str(row.due_date) if row.due_date else None,
                confirmed_at=stamp(row.confirmed_at),created_at=stamp(row.created_at),updated_at=stamp(row.updated_at))
    customer, operator, confirmable = next_action(row)
    data["next_action"] = operator if internal else customer
    data["can_confirm"] = confirmable and not internal
    if not internal and row.status != "quoted" and not row.confirmed_at:
        data.update(quote_cny=None, scope="", due_date=None)
    if internal: data.update(user_id=row.user_id,owner_id=row.owner_id,internal_note=row.internal_note)
    return data

def get_row(session, ident, user=None):
    row=session.scalar(select(ClientServiceRequest).where(ClientServiceRequest.id==ident,
            *([ClientServiceRequest.user_id==user.id] if user else [])))
    if row is None: raise HTTPException(404,"需求不存在")
    return row

def cas(session, row, revision, values):
    result=session.execute(update(ClientServiceRequest).where(ClientServiceRequest.id==row.id,ClientServiceRequest.revision==revision)
                .values(**values,revision=revision+1,updated_at=utcnow()).execution_options(synchronize_session=False))
    if result.rowcount!=1: raise HTTPException(409,"记录已更新，请刷新后重试")
    session.expire(row)

def add_message(session,row,user,body,role):
    count=session.scalar(select(func.count()).select_from(ClientServiceMessage).where(ClientServiceMessage.request_id==row.id))
    if count>=200: raise HTTPException(409,"本需求沟通记录已达上限，请联系运营归档后另建需求")
    session.add(ClientServiceMessage(request_id=row.id,author_id=user.id,author_role=role,body=body))

def detail_out(session,row,internal=False):
    messages=session.scalars(select(ClientServiceMessage).where(ClientServiceMessage.request_id==row.id).order_by(ClientServiceMessage.id).limit(200))
    project_id=session.scalar(select(ClientProjectService.project_id).where(ClientProjectService.request_id==row.id))
    park = session.get(ClientServicePark, row.id)
    return output(row,internal)|{"project_id":project_id,
            "park": ({"park_id": park.park_id, "snapshot": park.snapshot, "saved_at": stamp(park.created_at)} if park else None),
            "messages":[{"id":m.id,"role":m.author_role,"body":m.body,"created_at":stamp(m.created_at)} for m in messages]}

@router.get("")
def mine(user: User=Depends(current_user),session: Session=Depends(get_session)):
    return {"items":[output(r) for r in session.scalars(select(ClientServiceRequest).where(ClientServiceRequest.user_id==user.id).order_by(ClientServiceRequest.updated_at.desc()).limit(100))]}

@router.post("",status_code=201)
def create(body: NewRequest,user: User=Depends(current_user),session: Session=Depends(get_session)):
    if user.role!='client': raise HTTPException(400,"内部团队请在运营后台处理客户需求")
    count=session.scalar(select(func.count()).select_from(ClientServiceRequest).where(ClientServiceRequest.user_id==user.id,ClientServiceRequest.status!='closed'))
    recent=session.scalar(select(func.count()).select_from(ClientServiceRequest).where(ClientServiceRequest.user_id==user.id,ClientServiceRequest.created_at>=utcnow()-timedelta(days=1)))
    if count>=20 or recent>=10: raise HTTPException(429,"请先跟进已有需求，暂时无法新增")
    if body.notice_id:
        from .member import notice
        from ..services.membership import has_product
        if not has_product(session,user,'intelligence'): raise HTTPException(403,"关联公告需要有效会员")
        _,item=notice(session,body.notice_id)
        if not has_product(session,user,'intelligence',country=item['country'],category=item['category']):raise HTTPException(403,'公告超出当前情报授权范围')
    if body.project_id:
        from .client_projects import owned
        owned(session,body.project_id,user)
    park_snapshot = None
    if body.park_id:
        from .parks import detail as park_detail
        park = park_detail(body.park_id)
        # Server-selected whitelist; never persist raw evidence from the registry or a client payload.
        park_snapshot = {k: park[k] for k in ('id', 'name', 'country_iso2', 'country_zh', 'location_text',
                                            'entity_type', 'operator_name', 'status_summary', 'standardized', 'reviewed_at')}
    row=ClientServiceRequest(user_id=user.id,**body.model_dump(exclude={'project_id', 'park_id'}));session.add(row);session.flush()
    if body.project_id:session.add(ClientProjectService(request_id=row.id,project_id=body.project_id))
    if park_snapshot is not None:
        session.add(ClientServicePark(request_id=row.id, park_id=body.park_id, snapshot=park_snapshot))
    audit.record(session,user,"service.create","client_service",row.id,"提交客户需求")
    session.commit();return detail_out(session, row)

@router.get("/{ident}")
def detail(ident:int,user: User=Depends(current_user),session: Session=Depends(get_session)):
    return detail_out(session,get_row(session,ident,user))

@router.post("/{ident}/messages")
def reply(ident:int,body:MessageIn,user:User=Depends(current_user),session:Session=Depends(get_session)):
    row=get_row(session,ident,user)
    if row.status=='closed': raise HTTPException(409,"需求已结束，请另建需求")
    cas(session,row,body.revision,{})
    add_message(session,row,user,body.body,'customer');session.commit();return detail_out(session,row)

@router.post("/{ident}/confirm")
def confirm(ident:int,body:RevisionIn,user:User=Depends(current_user),session:Session=Depends(get_session)):
    row=get_row(session,ident,user)
    if row.status!='quoted': raise HTTPException(409,"当前没有待确认的方案")
    if not next_action(row)[2]:
        raise HTTPException(409,"交付日期已过，请运营更新方案后再确认")
    cas(session,row,body.revision,{"status":"confirmed","confirmed_at":utcnow()})
    add_message(session,row,user,f"客户确认方案：人民币 {row.quote_cny} 元；交付日期 {row.due_date}。\n服务范围：{row.scope}\n此确认不代表已付款或会员已开通。",'system')
    audit.record(session,user,"service.confirm","client_service",ident,"客户确认报价与服务范围")
    session.commit();return detail_out(session,row)

@admin_router.get("")
def queue(status: str = "", offset: int = 0, session: Session = Depends(get_session)):
    if (status and status not in STATES) or offset < 0:
        raise HTTPException(422, "请选择有效的状态和页码")
    model = ClientServiceRequest
    query = select(model)
    if status:
        query = query.where(model.status == status)
    counts = dict(session.execute(select(model.status, func.count()).group_by(model.status)).all())
    total = counts.get(status, 0) if status else sum(counts.values())
    rows = session.scalars(query.order_by(model.status == "closed", model.updated_at.desc(),
                                          model.id.desc()).offset(offset).limit(50)).all()
    users = {u.id: u for u in session.scalars(select(User).where(
        (User.id.in_([row.user_id for row in rows])) | User.role.in_(["operator", "admin"])))}
    return {"total":total, "counts":counts, "offset":offset, "limit":50, "items":[output(r,True)|{"customer":users[r.user_id].display_name,"username":users[r.user_id].username} for r in rows],
            "owners":[{"id":u.id,"name":u.display_name} for u in users.values() if u.active and u.role in ['operator','admin']]}

@admin_router.get("/{ident}")
def admin_detail(ident:int,session:Session=Depends(get_session)):
    return detail_out(session,get_row(session,ident),True)

@admin_router.put("/{ident}")
def review(ident:int,body:ReviewIn,user:User=Depends(require("operator")),session:Session=Depends(get_session)):
    row=get_row(session,ident)
    if row.status == "closed":
        raise HTTPException(409, "需求已结束，请另建需求")
    if body.status not in TRANSITIONS[row.status]: raise HTTPException(409,"状态转换不允许；方案须由客户确认后再开始服务")
    if body.owner_id:
        owner=session.get(User,body.owner_id)
        if owner is None or not owner.active or owner.role not in ['operator','admin']: raise HTTPException(422,"请选择有效的运营或管理员作为负责人")
    if body.status=='quoted' and (not body.scope.strip() or body.quote_cny is None or not body.due_date or body.due_date<business_day() or not body.owner_id):
        raise HTTPException(422,"报价须填写负责人、人民币金额、具体范围与未过期的交付日期")
    if row.confirmed_at and (row.quote_cny!=body.quote_cny or row.scope!=body.scope or row.due_date!=body.due_date):
        raise HTTPException(409,"已确认的报价与范围不能覆盖；范围变更请另建需求并重新确认")
    if body.status=='delivered' and row.status!='delivered' and not body.reply.strip(): raise HTTPException(422,"交付时请填写客户可见的交付说明")
    previous=row.status
    values=body.model_dump(exclude={'revision','reply'})
    cas(session,row,body.revision,values)
    if body.reply.strip(): add_message(session,row,user,body.reply.strip(),'team')
    if previous!=body.status or body.status=='quoted':
        text=f"状态更新：{STATES[body.status]}。"
        if body.status=='quoted': text+=f"人民币 {body.quote_cny} 元；交付日期 {body.due_date}。\n服务范围：{body.scope}\n请客户确认；报价不代表已付款或自动开通会员。"
        add_message(session,row,user,text,'system')
    audit.record(session,user,"service.update","client_service",ident,"更新客户服务",{"status":previous},{"status":body.status,"owner_id":body.owner_id,"revision":body.revision+1})
    session.commit();return detail_out(session,row,True)
