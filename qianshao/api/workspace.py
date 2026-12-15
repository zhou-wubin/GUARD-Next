"""按个人关注与独立权益组织工作台，不把项目登记设为情报使用前提。"""
from fastapi import APIRouter,Depends,Response
from pydantic import BaseModel,Field,model_validator
from sqlalchemy import func,select
from sqlalchemy.orm import Session
from ..db import get_session,utcnow
from ..models import ClientProjectCheck,ClientPreference,ClientProject,ClientServiceRequest,EditorialEntry,ProcurementFollow,ProcurementSearch,User
from ..services import membership
from .client_services import STATES, next_action
from ..taxonomy import COUNTRY_ZH,INDUSTRIES
from .deps import current_user
from .editorial import entry_out
from .public import public_news,procurement_catalog

router=APIRouter(prefix='/api/member',tags=['工作台'])
class PreferencesIn(BaseModel):
    countries:list[str]=Field(default_factory=list,max_length=54)
    industries:list[str]=Field(default_factory=list,max_length=20)
    @model_validator(mode='after')
    def valid(self):
        if any(c not in COUNTRY_ZH for c in self.countries) or any(i not in INDUSTRIES for i in self.industries):raise ValueError('请选择已支持的国家与行业')
        self.countries=list(dict.fromkeys(self.countries));self.industries=list(dict.fromkeys(self.industries));return self

def preferences(session,user):
    row=session.get(ClientPreference,user.id)
    return {'countries':row.countries if row else [],'industries':row.industries if row else []}

@router.get('/preferences')
def get_preferences(user:User=Depends(current_user),session:Session=Depends(get_session)):
    return preferences(session,user)|{'country_options':[{'code':k,'name':v} for k,v in COUNTRY_ZH.items()],
        'industry_options':[{'code':k,'name':v['zh']} for k,v in INDUSTRIES.items()]}

@router.put('/preferences')
def put_preferences(body:PreferencesIn,user:User=Depends(current_user),session:Session=Depends(get_session)):
    row=session.get(ClientPreference,user.id)
    if row is None:row=ClientPreference(user_id=user.id);session.add(row)
    row.countries,row.industries,row.updated_at=body.countries,body.industries,utcnow()
    session.commit();return preferences(session,user)

@router.get('/research')
def research(user:User=Depends(current_user),session:Session=Depends(get_session)):
    rows=session.scalars(select(EditorialEntry).where(EditorialEntry.status=='published',EditorialEntry.kind.in_(['guide','research','procedure','investment','risk'])).order_by(EditorialEntry.updated_at.desc()).limit(100)).all()
    return {'items':[entry_out(row)|{'locked':row.visibility=='member' and not membership.has_product(session,user,'research',entry_id=row.id)} for row in rows]}

@router.get('/overview')
def overview(user:User=Depends(current_user),session:Session=Depends(get_session)):
    prefs=preferences(session,user);access=membership.access(session,user)
    feed=public_news(Response(),60,session)
    news=[x for x in feed['items'] if not prefs['countries'] or x['country'] in prefs['countries']][:5]
    notices=[];notice_total=None;due_soon=None
    if access['products']['intelligence']['active']:
        scope=access['products']['intelligence']['scope'];allowed=scope.get('countries') or []
        countries=prefs['countries'] or allowed
        if prefs['countries'] and allowed:countries=list(set(prefs['countries'])&set(allowed)) or ['__NO_MATCH__']
        data=procurement_catalog(session,limit=4,allowed_countries=countries,allowed_categories=scope.get('categories'))
        notices=data['items'];notice_total=data['total'];due_soon=data['stats']['due_soon']
    services=session.scalars(select(ClientServiceRequest).where(ClientServiceRequest.user_id==user.id).order_by(
        (ClientServiceRequest.status == 'quoted').desc(), ClientServiceRequest.status == 'closed',
        ClientServiceRequest.updated_at.desc()).limit(3)).all()
    tasks=session.execute(select(ClientProjectCheck,ClientProject.name).join(
        ClientProject,ClientProject.id==ClientProjectCheck.project_id).where(
        ClientProject.user_id==user.id,ClientProject.stage!='archived',
        ClientProjectCheck.status!='done').order_by(
        ClientProjectCheck.due_date.is_(None),ClientProjectCheck.due_date,
        ClientProjectCheck.id.desc()).limit(8)).all()
    def count(model,*conditions):return session.scalar(select(func.count()).select_from(model).where(*conditions))
    return {'preferences':prefs,'products':access['products'],'news':news,'news_filtered':bool(prefs['countries']),
        'notices':notices,'notice_total':notice_total,'due_soon':due_soon,
        'as_of':utcnow().isoformat()+'Z',
        'tasks':[{'id':t.id,'title':t.title,'project_id':t.project_id,'project_name':name,
                  'due_date':t.due_date.isoformat() if t.due_date else None,'action':t.action}
                 for t,name in tasks],
        'counts':{'countries':len(prefs['countries']),'saved_notices':count(ProcurementFollow,ProcurementFollow.user_id==user.id),
                  'searches':count(ProcurementSearch,ProcurementSearch.user_id==user.id,ProcurementSearch.enabled.is_(True)),
                  'projects':count(ClientProject,ClientProject.user_id==user.id,ClientProject.stage!='archived'),
                  'services':count(ClientServiceRequest,ClientServiceRequest.user_id==user.id,ClientServiceRequest.status!='closed')},
        'services':[{'id':r.id,'title':r.title,'status':r.status,'status_name':STATES[r.status],'next_action':next_action(r)[0]} for r in services],
        'research':[x for x in research(user,session)['items'] if not x['locked']][:3]}
