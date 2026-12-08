"""独立产品权益；旧会员兼容权益独立保留，不由新授权覆盖。"""
from datetime import timedelta
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field,model_validator
from sqlalchemy import select,update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..db import get_session,utcnow
from ..models import ClientProject,EditorialEntry,ProductEntitlement,User
from ..services import audit,membership
from ..taxonomy import COUNTRY_ZH
from .deps import require

router=APIRouter(prefix='/api/admin/entitlements',dependencies=[Depends(require('admin'))])
class ScopeIn(BaseModel):
    countries:list[str]=Field(default_factory=list,max_length=60)
    categories:list[str]=Field(default_factory=list,max_length=5)
    project_ids:list[int]=Field(default_factory=list,max_length=100)
    entry_ids:list[int]=Field(default_factory=list,max_length=500)
    @model_validator(mode='after')
    def codes(self):
        if any(x not in COUNTRY_ZH for x in self.countries) or any(x not in ['CW','GO','CS','NC','other'] for x in self.categories):raise ValueError('国家或采购类别无效')
        if any(x<1 for x in self.project_ids+self.entry_ids):raise ValueError('对象编号无效')
        for name in ['countries','categories','project_ids','entry_ids']:setattr(self,name,list(dict.fromkeys(getattr(self,name))))
        return self
class GrantIn(BaseModel):
    enabled:bool
    days:int|None=Field(None,ge=1,le=1095)
    revision:int=Field(0,ge=0)
    scope:ScopeIn=Field(default_factory=ScopeIn)

def row_out(row):
    return {'enabled':row.enabled,'expires_at':membership.stamp(row.expires_at),'scope':row.scope or {},'revision':row.revision}

@router.get('')
def customers(session:Session=Depends(get_session)):
    clients=session.scalars(select(User).where(User.role=='client').order_by(User.id)).all()
    grants={(r.user_id,r.product):row_out(r) for r in session.scalars(select(ProductEntitlement))}
    return {'items':[{'user_id':u.id,'username':u.username,'display_name':u.display_name,'account_active':u.active,
        **membership.access(session,u),'grants':{k:grants.get((u.id,k),{'enabled':False,'expires_at':None,'scope':{},'revision':0}) for k in membership.PRODUCTS},
        'projects':[{'id':p.id,'name':p.name} for p in session.scalars(select(ClientProject).where(ClientProject.user_id==u.id))]} for u in clients],
        'countries':[{'code':k,'name':v} for k,v in COUNTRY_ZH.items()],
        'entries':[{'id':r.id,'title':r.title} for r in session.scalars(select(EditorialEntry).where(EditorialEntry.status=='published',EditorialEntry.visibility=='member'))],
        'products':membership.PRODUCTS}

@router.put('/{user_id}/{product}')
def grant(user_id:int,product:Literal['intelligence','monitoring','research'],body:GrantIn,user:User=Depends(require('admin')),session:Session=Depends(get_session)):
    customer=session.get(User,user_id)
    if customer is None or customer.role!='client':raise HTTPException(400,'请选择客户账号')
    scope=body.scope.model_dump()
    if product=='intelligence' and (scope['project_ids'] or scope['entry_ids']):raise HTTPException(422,'情报范围只设置国家与采购类别')
    if product=='research' and (scope['countries'] or scope['categories'] or scope['project_ids']):raise HTTPException(422,'研究范围只设置已发布资料')
    if product=='monitoring':
        if scope['countries'] or scope['categories'] or scope['entry_ids']:raise HTTPException(422,'监测范围按客户项目确认')
        if body.enabled and not scope['project_ids']:raise HTTPException(422,'请先确认监测评估涉及的客户项目')
        valid=set(session.scalars(select(ClientProject.id).where(ClientProject.user_id==user_id,ClientProject.id.in_(scope['project_ids']))))
        if valid!=set(scope['project_ids']):raise HTTPException(422,'监测对象必须属于该客户')
    if scope['entry_ids']:
        valid=set(session.scalars(select(EditorialEntry.id).where(EditorialEntry.id.in_(scope['entry_ids']),EditorialEntry.status=='published',EditorialEntry.visibility=='member')))
        if valid!=set(scope['entry_ids']):raise HTTPException(422,'请选择已发布的会员资料')
    row=session.get(ProductEntitlement,(user_id,product));before=row_out(row) if row else None
    if (row.revision if row else 0)!=body.revision:raise HTTPException(409,'权益已更新，请刷新后处理')
    expiry=row.expires_at if row else None
    if body.enabled and body.days is not None:
        base=max(utcnow(),expiry) if row and row.enabled and expiry else utcnow()
        expiry=base+timedelta(days=body.days)
    if body.enabled and (expiry is None or expiry<=utcnow()):raise HTTPException(422,'开通或恢复已过期权益时请填写增加天数')
    if row:
        result=session.execute(update(ProductEntitlement).where(ProductEntitlement.user_id==user_id,ProductEntitlement.product==product,ProductEntitlement.revision==body.revision)
            .values(enabled=body.enabled,expires_at=expiry,scope=scope,revision=body.revision+1,updated_at=utcnow()).execution_options(synchronize_session=False))
        if result.rowcount!=1:raise HTTPException(409,'权益已更新，请刷新后处理')
        session.expire(row)
    else:
        row=ProductEntitlement(user_id=user_id,product=product,enabled=body.enabled,expires_at=expiry,scope=scope)
        session.add(row)
        try:session.flush()
        except IntegrityError:session.rollback();raise HTTPException(409,'权益已由其他操作建立，请刷新') from None
    audit.record(session,user,'entitlement.update','entitlement',f'{user_id}:{product}','调整独立产品权益',before,row_out(row))
    session.commit();return row_out(row)|{'effective':membership.access(session,customer)['products'][product]}
