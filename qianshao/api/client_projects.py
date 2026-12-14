"""客户项目中心：私有台账、公告快照、巡检行动和有明确边界的同国背景。"""
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_session, utcnow
from ..models import ClientProject, ClientProjectCheck, ClientProjectNotice, ClientProjectService, ClientServiceRequest, User
from ..services import audit, membership
from ..taxonomy import COUNTRY_ZH, INDUSTRIES
from .deps import current_user
from .client_services import STATES, next_action
from .public import public_link, public_news, procurement_today

router=APIRouter(prefix="/api/member/projects",tags=["客户项目中心"])
STAGES={"investigating":"前期考察","bidding":"投标准备","contracting":"签约筹备","construction":"建设实施","operating":"运营维护","archived":"已归档"}
CHECK_STATES={"open":"待核对","watching":"持续跟踪","done":"已完成"}
RequiredText=Annotated[str,StringConstraints(strip_whitespace=True,min_length=1)]

class DependencyIn(BaseModel):
    kind: Literal['site','route','provider','contract','port','power','other']='site'
    name: RequiredText=Field(max_length=200)
    aliases: list[str]=Field(default_factory=list,max_length=12)
    @model_validator(mode='after')
    def clean_aliases(self):
        if any(len(x)>100 for x in self.aliases):raise ValueError('别名过长')
        self.aliases=list(dict.fromkeys(x.strip() for x in self.aliases if x.strip()));return self

class ProjectIn(BaseModel):
    name: RequiredText=Field(max_length=200)
    country: str=Field(min_length=3,max_length=3)
    industry: str=Field(max_length=30)
    stage: Literal['investigating','bidding','contracting','construction','operating','archived']='investigating'
    location: str=Field('',max_length=300)
    manager: str=Field('',max_length=100)
    dependencies: list[DependencyIn]=Field(default_factory=list,max_length=30)
    note: str=Field('',max_length=5000)
    revision: int=Field(1,ge=1)
    @model_validator(mode='after')
    def known_codes(self):
        if self.country not in COUNTRY_ZH or self.industry not in INDUSTRIES:raise ValueError('请选择国家与行业')
        return self

class CheckIn(BaseModel):
    title: RequiredText=Field(max_length=160)
    dependency: str=Field('',max_length=300)
    observation: str=Field('',max_length=3000)
    action: str=Field('',max_length=3000)
    evidence_url: str=Field('',max_length=1000)
    due_date: date | None=None
    status: Literal['open','watching','done']='open'
    revision: int=Field(1,ge=1)
    @model_validator(mode='after')
    def safe_evidence(self):
        if self.evidence_url and not public_link(self.evidence_url):raise ValueError('证据须为不含密钥的公开网页链接')
        if self.status=='done' and not self.action.strip():raise ValueError('完成巡检须记录处理结果')
        return self

def writer(request: Request,session: Session=Depends(get_session)):
    return current_user(request,session)

def owned(session,ident,user):
    row=session.scalar(select(ClientProject).where(ClientProject.id==ident,ClientProject.user_id==user.id))
    if row is None:raise HTTPException(404,'项目不存在')
    return row

def stamp(value):return value.isoformat()+'Z' if value else None

def project_out(row):
    return {k:getattr(row,k) for k in ['id','name','country','industry','stage','location','manager','dependencies','note','revision']}|{
        'country_name':COUNTRY_ZH[row.country],'industry_name':INDUSTRIES[row.industry]['zh'],'stage_name':STAGES[row.stage],
        'created_at':stamp(row.created_at),'updated_at':stamp(row.updated_at)}

def check_out(row):
    return {k:getattr(row,k) for k in ['id','project_id','title','dependency','observation','action','evidence_url','status','revision']}|{
        'status_name':CHECK_STATES[row.status],'due_date':str(row.due_date) if row.due_date else None,
        'created_at':stamp(row.created_at),'updated_at':stamp(row.updated_at),'attribution':'客户自行记录；未经 GUARD 关系核验'}

def revise(session,model,row,revision,values):
    result=session.execute(update(model).where(model.id==row.id,model.revision==revision).values(**values,revision=revision+1,updated_at=utcnow()).execution_options(synchronize_session=False))
    if result.rowcount!=1:raise HTTPException(409,'记录已被更新，请刷新后再保存')
    session.expire(row)

@router.get('/meta')
def meta(user:User=Depends(current_user)):
    return {'countries':[{'code':k,'name':v} for k,v in COUNTRY_ZH.items()],
            'industries':[{'code':k,'name':v['zh']} for k,v in INDUSTRIES.items()],'stages':STAGES,'check_states':CHECK_STATES}

@router.get('')
def projects(user:User=Depends(current_user),session:Session=Depends(get_session)):
    rows=session.scalars(select(ClientProject).where(ClientProject.user_id==user.id).order_by(ClientProject.updated_at.desc()).limit(100)).all()
    ids=[p.id for p in rows]
    checks=session.scalars(select(ClientProjectCheck).where(ClientProjectCheck.project_id.in_(ids)).order_by(ClientProjectCheck.due_date.is_(None),ClientProjectCheck.due_date,ClientProjectCheck.id)).all() if ids else []
    counts=dict(session.execute(select(ClientProjectNotice.project_id,func.count()).where(ClientProjectNotice.project_id.in_(ids)).group_by(ClientProjectNotice.project_id)).all()) if ids else {}
    active_ids={r.id for r in rows if r.stage!='archived'}
    pending=[c for c in checks if c.project_id in active_ids and c.status!='done']
    today=procurement_today()
    return {'items':[project_out(p)|{'notice_count':counts.get(p.id,0),'open_checks':sum(c.project_id==p.id and c.status!='done' for c in checks)} for p in rows],
            'stats':{'projects':len(active_ids),'open_checks':len(pending),'overdue_checks':sum(c.due_date is not None and c.due_date<today for c in pending),'linked_notices':sum(counts.get(i,0) for i in active_ids)},
            'checks':[check_out(c)|{'project_name':next(p.name for p in rows if p.id==c.project_id)} for c in pending[:50]],
            'can_edit':True,'as_of_date':str(today)}

@router.post('',status_code=201)
def create(body:ProjectIn,user:User=Depends(writer),session:Session=Depends(get_session)):
    if session.scalar(select(func.count()).select_from(ClientProject).where(ClientProject.user_id==user.id))>=100:raise HTTPException(409,'当前账号最多登记 100 个项目')
    row=ClientProject(user_id=user.id,**body.model_dump(exclude={'revision'}));session.add(row);session.flush()
    audit.record(session,user,'client_project.create','client_project',row.id,'登记客户私有项目');session.commit();return project_out(row)

@router.put('/{ident}')
def edit(ident:int,body:ProjectIn,user:User=Depends(writer),session:Session=Depends(get_session)):
    row=owned(session,ident,user);revise(session,ClientProject,row,body.revision,body.model_dump(exclude={'revision'}))
    audit.record(session,user,'client_project.update','client_project',ident,'更新客户私有项目');session.commit();return project_out(row)

@router.get('/{ident}')
def detail(ident:int,user:User=Depends(current_user),session:Session=Depends(get_session)):
    row=owned(session,ident,user)
    links=session.scalars(select(ClientProjectNotice).where(ClientProjectNotice.project_id==row.id).order_by(ClientProjectNotice.id.desc())).all()
    checks=session.scalars(select(ClientProjectCheck).where(ClientProjectCheck.project_id==row.id).order_by(ClientProjectCheck.updated_at.desc())).all()
    requests=session.scalars(select(ClientServiceRequest).join(ClientProjectService,ClientProjectService.request_id==ClientServiceRequest.id)
            .where(ClientProjectService.project_id==row.id,ClientServiceRequest.user_id==user.id).order_by(ClientServiceRequest.updated_at.desc())).all()
    # An assessment ordered before project creation is discoverable by its original
    # notice. Never create a new relation or expose another buyer's request.
    related = []
    if links:
        related = session.scalars(select(ClientServiceRequest).where(
            ClientServiceRequest.user_id == user.id,
            ClientServiceRequest.notice_id.in_([link.article_id for link in links]),
            ~ClientServiceRequest.id.in_(select(ClientProjectService.request_id)),
        ).order_by(ClientServiceRequest.updated_at.desc())).all()

    def summary(request):
        return {'id':request.id, 'title':request.title, 'status':request.status,
                'status_name':STATES[request.status], 'next_action':next_action(request)[0],
                'updated_at':stamp(request.updated_at)}

    return project_out(row)|{'notices':[r.snapshot|{'snapshot_at':stamp(r.saved_at)} for r in links],
            'checks':[check_out(c) for c in checks],'services':[summary(r) for r in requests],
            'notice_services':[summary(r) for r in related],
            'can_edit':True}

@router.get('/{ident}/context')
def context(ident:int,user:User=Depends(current_user),session:Session=Depends(get_session)):
    row=owned(session,ident,user)
    # 只复用公开资讯投影，绝不返回团队内部事件、关系证据和研判。
    data=public_news(Response(),60,session)
    items=[x for x in data['items'] if x['country']==row.country][:12]
    return {'items':items,'attribution':'同国公开动态，仅供背景阅读；未证明与本项目有关，不计作项目风险告警。'}

@router.put('/{ident}/notices/{notice_id}')
def link_notice(ident:int,notice_id:int,user:User=Depends(writer),session:Session=Depends(get_session)):
    row=owned(session,ident,user)
    from .member import notice
    if not membership.has_product(session,user,'intelligence'):
        raise HTTPException(403,'关联新采购公告需要有效情报权益')
    _,item=notice(session,notice_id)
    if not membership.has_product(session,user,'intelligence',country=item['country'],category=item['category']):
        raise HTTPException(403,'此公告超出当前情报授权范围')
    existing=session.scalar(select(ClientProjectNotice).where(ClientProjectNotice.project_id==ident,ClientProjectNotice.article_id==notice_id))
    if existing:return existing.snapshot|{'snapshot_at':stamp(existing.saved_at)}
    if session.scalar(select(func.count()).select_from(ClientProjectNotice).where(ClientProjectNotice.project_id==ident))>=100:raise HTTPException(409,'一个项目最多关联 100 条公告')
    link=ClientProjectNotice(project_id=ident,article_id=notice_id,snapshot=item)
    session.add(link)
    try:session.commit()
    except IntegrityError:
        session.rollback();link=session.scalar(select(ClientProjectNotice).where(ClientProjectNotice.project_id==ident,ClientProjectNotice.article_id==notice_id))
        if link is None:raise
    return link.snapshot|{'snapshot_at':stamp(link.saved_at)}

@router.post('/{ident}/checks',status_code=201)
def new_check(ident:int,body:CheckIn,user:User=Depends(writer),session:Session=Depends(get_session)):
    owned(session,ident,user)
    if session.scalar(select(func.count()).select_from(ClientProjectCheck).where(ClientProjectCheck.project_id==ident))>=200:raise HTTPException(409,'一个项目最多保留 200 条巡检记录')
    row=ClientProjectCheck(project_id=ident,**body.model_dump(exclude={'revision'}));session.add(row);session.flush()
    audit.record(session,user,'client_project.check','client_project',ident,'新增客户巡检记录');session.commit();return check_out(row)

@router.put('/{ident}/checks/{check_id}')
def edit_check(ident:int,check_id:int,body:CheckIn,user:User=Depends(writer),session:Session=Depends(get_session)):
    owned(session,ident,user);row=session.scalar(select(ClientProjectCheck).where(ClientProjectCheck.id==check_id,ClientProjectCheck.project_id==ident))
    if row is None:raise HTTPException(404,'巡检记录不存在')
    revise(session,ClientProjectCheck,row,body.revision,body.model_dump(exclude={'revision'}))
    audit.record(session,user,'client_project.check','client_project',ident,'更新客户巡检记录');session.commit();return check_out(row)
