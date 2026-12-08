"""账号身份与按产品授权分开；旧会员原有能力通过兼容授权保留。"""
from fastapi import HTTPException
from sqlalchemy import select
from ..db import utcnow
from ..models import Membership, ProductEntitlement
from . import auth

PRODUCTS={'intelligence':'市场与商机情报','monitoring':'项目监测','research':'研究资料'}

def stamp(value):return value.isoformat()+'Z' if value else None

def access(session,user):
    valid=bool(user and user.active)
    staff=bool(valid and user.role in ('admin','operator','analyst','viewer'))
    legacy=session.get(Membership,user.id) if valid else None
    old_active=bool(legacy and legacy.enabled and legacy.expires_at and legacy.expires_at>utcnow())
    rows={r.product:r for r in session.scalars(select(ProductEntitlement).where(ProductEntitlement.user_id==user.id))} if valid else {}
    products={}
    for key,name in PRODUCTS.items():
        row=rows.get(key)
        independent=bool(row and row.enabled and row.expires_at and row.expires_at>utcnow())
        inherited=staff or old_active
        dates=[r for r in [legacy.expires_at if old_active else None,row.expires_at if independent else None] if r]
        products[key]={'name':name,'active':inherited or independent,'source':'staff' if staff else 'legacy' if old_active else 'product' if independent else 'none',
            'expires_at':None if staff else stamp(max(dates)) if dates else stamp(row.expires_at) if row else None,
            'scope':{} if inherited else (row.scope or {}) if independent else {},
            'delivery_ready':key!='monitoring'}
    return {'active':any(p['active'] for p in products.values()),'staff':staff,
            'expires_at':stamp(legacy.expires_at) if legacy else None,'products':products,
            'legacy':{'active':old_active,'enabled':bool(legacy and legacy.enabled),'expires_at':stamp(legacy.expires_at) if legacy else None}}

def has_product(session,user,product,*,country=None,category=None,entry_id=None,project_id=None):
    state=access(session,user)['products'].get(product,{})
    if not state.get('active'):return False
    scope=state.get('scope') or {}
    for key,value in [('countries',country),('categories',category),('entry_ids',entry_id),('project_ids',project_id)]:
        if value is not None and scope.get(key) and value not in scope[key]:return False
    return True

def require_product(request,session,product):
    user=auth.resolve(session,request.cookies.get(auth.SESSION_COOKIE))
    if user is None:raise HTTPException(401,'请先登录账号')
    if not has_product(session,user,product):raise HTTPException(403,'当前账号未开通有效的'+PRODUCTS[product]+'权益')
    return user

def require_member(request,session):
    # 保留旧调用名仅用于兼容；采购授权必须使用 intelligence。
    return require_product(request,session,'intelligence')
