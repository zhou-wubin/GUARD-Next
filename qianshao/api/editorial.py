from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session
from ..db import get_session, utcnow
from ..models import EditorialEntry, User
from ..services import audit, auth, membership
from ..taxonomy import COUNTRY_ZH
from ..services.legal_catalog import load_catalog
from .deps import require
from .public import public_link, procurement_today

KINDS = {"investment": "投资项目", "risk": "风险观察", "guide": "国别指南", "research": "研究报告", "procedure": "办事参考", "training": "培训课程", "exhibition": "展览展会", "conference": "会议论坛"}
ACTIVITIES = ("exhibition", "conference")
router = APIRouter(prefix="/api/public/content", tags=["内容目录"])
admin_router = APIRouter(prefix="/api/admin/content", dependencies=[Depends(require("operator"))])


class EntryIn(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,159}$")
    kind: Literal["investment", "risk", "guide", "research", "procedure", "training", "exhibition", "conference"]
    title: str = Field(min_length=2, max_length=300)
    summary: str = Field("", max_length=1500)
    body: str = Field("", max_length=40000)
    country: str = Field("", max_length=3)
    industry: str = Field("", max_length=80)
    tags: list[str] = Field(default_factory=list, max_length=12)
    authorship: Literal["reference", "original"] = "reference"
    author: str = Field("", max_length=160)
    source_name: str = Field("", max_length=180)
    source_url: str = Field("", max_length=1200)
    source_date: date | None = None
    visibility: Literal["public", "member"] = "public"
    status: Literal["draft", "published", "archived"] = "draft"
    event_start: date | None = None
    event_end: date | None = None
    deadline: date | None = None
    venue: str = Field("", max_length=240)
    organizer: str = Field("", max_length=200)
    participation: str = Field("", max_length=160)
    revision: int = Field(1, ge=1)

    @model_validator(mode="after")
    def validate_entry(self):
        if self.country and self.country not in COUNTRY_ZH:
            raise ValueError("国家代码无效")
        if self.source_url and not public_link(self.source_url):
            raise ValueError("请填写无凭据的公开来源地址")
        if any(len(tag) > 40 for tag in self.tags):
            raise ValueError("标签不超过 40 字")
        if self.event_end and (not self.event_start or self.event_end < self.event_start):
            raise ValueError("活动结束日期需晚于或等于开始日期")
        if self.status == 'published':
            if not self.summary.strip():
                raise ValueError("发布前请填写内容摘要")
            if self.authorship == 'reference' and not (self.source_url and self.source_name):
                raise ValueError("外部资料须标注来源及原始链接")
            if self.authorship == 'original' and (not self.author.strip() or len(self.body.strip()) < 80):
                raise ValueError("原创内容发布前须填写作者及至少 80 字正文")
            if self.kind in ('investment', 'risk'):
                if not (self.source_name.strip() and self.source_date and self.source_url and self.country):
                    raise ValueError("投资项目和风险观察须标明国家、来源机构、发布日期及公开链接")
                if self.source_date > procurement_today():
                    raise ValueError("来源发布日期不能晚于今天")
            if self.kind in ('exhibition','conference') and not self.event_start:
                raise ValueError("会议和展会须核实开始日期后发布")
        return self


def entry_out(row, full=False):
    today = procurement_today()
    end = row.event_end or row.event_start
    timing = "ended" if end and end < today else "ongoing" if row.event_start and row.event_start <= today else "upcoming" if row.event_start else "on_demand" if row.kind == 'training' and row.participation == '在线课程入口' else "undated"
    result = {key: getattr(row,key) for key in ('id','slug','kind','title','summary','country','industry','tags','authorship','author','source_name','visibility','venue','organizer','participation','source_check_status','revision')}
    result |= {"kind_name": KINDS[row.kind], "country_name": COUNTRY_ZH.get(row.country, '跨国 / 线上'), "timing": timing,
               "event_start": str(row.event_start) if row.event_start else None, "event_end": str(row.event_end) if row.event_end else None,
               "deadline": str(row.deadline) if row.deadline else None,
               "source_date": str(row.source_date) if row.source_date else None,
               "updated_at": row.updated_at.isoformat()+"Z", "checked_at": row.source_checked_at.isoformat()+"Z" if row.source_checked_at else None}
    if full:
        result |= {"body": row.body, "source_url": public_link(row.source_url), "status": row.status}
    return result


@router.get("")
def catalog(kind: str = Query("", max_length=24), country: str = Query("", max_length=3), q: str = Query("", max_length=100), authorship: str = Query("", max_length=20),
            timing: Literal["all", "upcoming", "ended", "on_demand"] = "all", limit: int = Query(12, ge=1, le=60),
            offset: int = Query(0, ge=0, le=5000), session: Session = Depends(get_session)):
    statement = select(EditorialEntry).where(EditorialEntry.status == 'published')
    if kind == 'activities': statement = statement.where(EditorialEntry.kind.in_(ACTIVITIES))
    elif kind: statement = statement.where(EditorialEntry.kind == kind)
    if country: statement = statement.where(EditorialEntry.country == country)
    if authorship: statement = statement.where(EditorialEntry.authorship == authorship)
    if q.strip():
        term = '%'+q.strip().replace('%','\\%').replace('_','\\_')+'%'
        statement = statement.where(or_(EditorialEntry.title.ilike(term, escape='\\'),EditorialEntry.summary.ilike(term,escape='\\'),EditorialEntry.industry.ilike(term,escape='\\')))
    end = func.coalesce(EditorialEntry.event_end, EditorialEntry.event_start)
    if timing == 'upcoming': statement = statement.where(end >= procurement_today())
    if timing == 'ended': statement = statement.where(end < procurement_today())
    if timing == 'on_demand': statement = statement.where(EditorialEntry.kind == 'training', EditorialEntry.event_start.is_(None),EditorialEntry.participation == '在线课程入口')
    count = session.scalar(select(func.count()).select_from(statement.subquery()))
    rows = session.scalars(statement.order_by(EditorialEntry.event_start.asc().nulls_last(),EditorialEntry.updated_at.desc()).limit(limit).offset(offset)).all()
    # Reuse the existing country crosswalk for links into the park directory.
    countries = COUNTRY_ZH if kind in ("guide", "investment", "risk") else session.scalars(
        select(EditorialEntry.country).where(EditorialEntry.status == 'published', EditorialEntry.country != '').distinct()
    ).all()
    codes = load_catalog() if kind in ("guide", "investment", "risk") else {}
    return {"items": [entry_out(r) for r in rows], "total": count, "kinds": KINDS,
            "countries": [{"code":c,"name":COUNTRY_ZH.get(c,c),"iso2":codes.get(c,{}).get("iso2")} for c in sorted(countries)]}


@router.get("/{slug}")
def detail(slug: str, request: Request, response: Response, session: Session = Depends(get_session)):
    row = session.scalar(select(EditorialEntry).where(EditorialEntry.slug == slug,EditorialEntry.status == 'published'))
    if row is None: raise HTTPException(404,"内容不存在或尚未发布")
    response.headers['Cache-Control'] = 'private, no-store'
    user = auth.resolve(session, request.cookies.get(auth.SESSION_COOKIE))
    allowed = row.visibility == 'public' or membership.has_product(session,user,'research',entry_id=row.id)
    return entry_out(row,full=allowed) | {"locked": not allowed}


@admin_router.get("")
def entries(session: Session = Depends(get_session)):
    return {"items": [entry_out(r,True) for r in session.scalars(select(EditorialEntry).order_by(EditorialEntry.updated_at.desc()).limit(500))], "kinds": KINDS}


@admin_router.post("", status_code=201)
def create(body: EntryIn, user: User = Depends(require('operator')), session: Session = Depends(get_session)):
    if session.scalar(select(EditorialEntry.id).where(EditorialEntry.slug == body.slug)):
        raise HTTPException(409,"页面标识已使用")
    row=EditorialEntry(**body.model_dump()); session.add(row); session.flush()
    audit.record(session,user,'content.create','content',row.id,'新增内容：'+row.title)
    session.commit(); return entry_out(row,True)


@admin_router.put("/{entry_id}")
def edit(entry_id: int, body: EntryIn, user: User = Depends(require('operator')), session: Session = Depends(get_session)):
    row=session.get(EditorialEntry,entry_id)
    if row is None: raise HTTPException(404,"内容不存在")
    duplicate=session.scalar(select(EditorialEntry.id).where(EditorialEntry.slug == body.slug,EditorialEntry.id != entry_id))
    if duplicate: raise HTTPException(409,"页面标识已使用")
    values=body.model_dump(exclude={'revision'}) | {'updated_at':utcnow(),'revision':body.revision+1}
    if row.source_url != body.source_url:
        values |= {'source_check_status':'unchecked','source_checked_at':None,'source_hash':''}
    result=session.execute(update(EditorialEntry).where(EditorialEntry.id==entry_id,EditorialEntry.revision==body.revision).values(**values))
    if result.rowcount != 1: raise HTTPException(409,"内容已被其他人更新，请刷新后再编辑")
    audit.record(session,user,'content.update','content',entry_id,'编辑/发布内容：'+body.title)
    session.commit(); session.refresh(row); return entry_out(row,True)


@admin_router.post("/{entry_id}/source-review")
def source_review(entry_id: int, user: User = Depends(require('operator')), session: Session = Depends(get_session)):
    row=session.get(EditorialEntry,entry_id)
    if row is None: raise HTTPException(404,"内容不存在")
    row.source_hash=''; row.source_check_status='unchecked'; row.source_checked_at=None; row.source_error=''
    row.revision+=1; row.updated_at=utcnow()
    audit.record(session,user,'content.source_review','content',entry_id,'记录人工来源复核')
    session.commit(); return {"ok":True}
