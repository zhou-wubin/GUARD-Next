from datetime import date,timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from qianshao import db
from qianshao.api.app import create_app
from qianshao.models import Article,ClientServiceRequest,EditorialEntry,Membership,ProductEntitlement,ProcurementFollow,SavedNoticeSnapshot,Source,User
from qianshao.services import auth,saved_records

@pytest.fixture()
def setup(session):
    users={n:auth.create_user(session,n,'test-password-1',role=r) for n,r in [('admin','admin'),('op','operator'),('a','client'),('b','client')]}
    source=Source(name='World Bank',kind='worldbank',url='https://search.worldbank.org/api/v2/procnotices',enabled=True,public_listing=True)
    session.add(source);session.flush();notices=[]
    for i,(country,category) in enumerate([('GHA','CW'),('NGA','GO')],1):
        article=Article(source_id=source.id,title=f'Notice {country}',url=f'https://projects.worldbank.org/en/projects-operations/procurement-detail/OP-{i}',url_hash=str(i).zfill(40),relevant=True,
            summary=f'World Bank procurement notice: Invitation for Bids\nProcurement: RFB ({category})',labels={'preset':{'primary_country':country,'opp_stage':'tendering','source_ref':'wb:'+str(i),'opp_deadline':str(date.today()+timedelta(days=10))}})
        session.add(article);session.flush();notices.append(article.id)
    docs=[]
    for i in range(2):
        row=EditorialEntry(slug=f'private-{i}',kind='research',title=f'Research {i}',summary='Public abstract',body=f'PRIVATE_RESEARCH_BODY_{i}',authorship='original',author='Author',visibility='member',status='published')
        session.add(row);session.flush();docs.append(row.id)
    session.commit();app=create_app()
    def login(name=None):
        c=TestClient(app,headers={'X-QS':'1'},follow_redirects=False)
        if name:assert c.post('/api/auth/login',json={'username':name,'password':'test-password-1'}).status_code==200
        return c
    return users,login,notices,docs

def grant(admin,user,product,scope=None,**extra):
    return admin.put(f'/api/admin/entitlements/{user.id}/{product}',json={'enabled':True,'days':30,'revision':0,'scope':scope or {},**extra})

def test_account_preferences_records_without_product_or_purchase(setup,session):
    users,login,_,_=setup;a=login('a');guest=login()
    assert guest.get('/api/member/overview').status_code==401
    assert a.get('/api/member/overview').status_code==200
    assert a.get('/api/member/overview').json()['notices']==[]
    assert a.get('/api/member/services').json()['items']==[]
    assert a.put('/api/member/preferences',json={'countries':['GHA','GHA'],'industries':['infrastructure']}).status_code==200
    assert a.get('/api/member/preferences').json()['countries']==['GHA']
    assert login('b').get('/api/member/preferences').json()['countries']==[]
    assert a.put('/api/member/preferences',json={'countries':['USA']}).status_code==422
    assert a.post('/api/member/projects',json={'name':'My project','country':'GHA','industry':'energy'}).status_code==201
    assert not a.get('/api/member/access').json()['products']['monitoring']['active']
    assert a.get('/api/member/procurement').status_code==403
    assert a.post('/api/member/searches',json={'name':'Ghana','filters':{'country':'GHA'}}).status_code==201
    assert len(a.get('/api/member/searches').json())==1
    assert session.scalars(select(ClientServiceRequest)).all()==[]

def test_intelligence_scope_enforced_in_search_detail_links_and_overview(setup):
    users,login,notices,_=setup;a,admin=login('a'),login('admin')
    assert grant(admin,users['a'],'intelligence',{'countries':['GHA'],'categories':['CW']}).status_code==200
    result=a.get('/api/member/procurement').json();assert result['stats']['all']==1 and result['total']==1
    assert result['countries']==[{'code':'GHA','name':'加纳'}]
    assert a.get('/api/member/procurement/'+str(notices[0])).status_code==200
    assert a.get('/api/member/procurement/'+str(notices[1])).status_code==403
    assert a.put('/api/member/follows/'+str(notices[1]),json={'stage':'saved'}).status_code==403
    assert a.post('/api/member/services',json={'service':'research','title':'Assess','brief':'Assess notice','notice_id':notices[1]}).status_code==403
    p=a.post('/api/member/projects',json={'name':'My project','country':'GHA','industry':'energy'}).json()
    assert a.put(f"/api/member/projects/{p['id']}/notices/{notices[1]}").status_code==403
    a.put('/api/member/preferences',json={'countries':['NGA']})
    assert a.get('/api/member/overview').json()['notices']==[]
    assert a.get('/api/public/content/private-0').json()['locked']
    assert 'PRIVATE_RESEARCH' not in a.get('/api/member/research').text

def test_research_scope_independent_of_intelligence_and_monitoring(setup):
    users,login,_,docs=setup;a,admin=login('a'),login('admin')
    assert grant(admin,users['a'],'research',{'entry_ids':[docs[0]]}).status_code==200
    assert 'PRIVATE_RESEARCH_BODY_0' in a.get('/api/public/content/private-0').text
    assert a.get('/api/public/content/private-1').json()['locked']
    assert a.get('/api/member/procurement').status_code==403
    assert not a.get('/api/member/access').json()['products']['monitoring']['active']
    assert a.get('/api/member/research').json()['items'][0]['locked']
    assert len(a.get('/api/member/overview').json()['research'])==1

def test_monitoring_uses_owned_objects_without_unlocking_other_products(setup):
    users,login,_,_=setup;a,b,admin=login('a'),login('b'),login('admin')
    p=a.post('/api/member/projects',json={'name':'Mine','country':'GHA','industry':'mining'}).json()
    assert grant(admin,users['a'],'monitoring',{'project_ids':[]}).status_code==422
    assert grant(admin,users['b'],'monitoring',{'project_ids':[p['id']]}).status_code==422
    assert grant(admin,users['a'],'monitoring',{'project_ids':[p['id']]}).status_code==200
    state=a.get('/api/member/access').json()['products']['monitoring'];assert state['active'] and not state['delivery_ready']
    assert a.get('/api/member/procurement').status_code==403
    assert a.get('/api/public/content/private-0').json()['locked']
    assert b.get('/api/member/projects/'+str(p['id'])).status_code==404
    assert a.get('/api/projects').status_code==403

def test_admin_revision_duration_and_legacy_compatibility(setup,session):
    users,login,notices,_=setup;a,admin,op=login('a'),login('admin'),login('op')
    url=f"/api/admin/entitlements/{users['a'].id}/intelligence"
    assert op.put(url,json={'enabled':True,'days':30,'scope':{}}).status_code==403
    assert a.get('/api/admin/entitlements').status_code==403
    first=grant(admin,users['a'],'intelligence',{'countries':['GHA']});assert first.status_code==200
    expiry=first.json()['expires_at']
    assert admin.put(url,json={'enabled':True,'revision':0,'scope':{}}).status_code==409
    r=admin.put(url,json={'enabled':True,'revision':1,'scope':{'countries':['NGA']}});assert r.status_code==200 and r.json()['expires_at']==expiry
    session.add(Membership(user_id=users['a'].id,enabled=True,expires_at=db.utcnow()+timedelta(days=2)));session.commit()
    assert a.get('/api/member/procurement').json()['total']==2
    assert not a.get('/api/public/content/private-0').json()['locked']
    assert admin.put(url,json={'enabled':False,'revision':2,'scope':{}}).status_code==200
    assert a.get('/api/member/procurement').status_code==200  # Independent pause cannot remove old promises.
    assert a.get('/api/member/access').json()['products']['intelligence']['source']=='legacy'
    session.get(Membership,users['a'].id).expires_at=db.utcnow()-timedelta(seconds=1);session.commit()
    assert grant(admin,users['a'],'research').status_code==200
    customer=next(x for x in admin.get('/api/admin/memberships').json() if x['user_id']==users['a'].id)
    assert customer['active'] and not customer['legacy']['active']
    assert a.get('/api/member/procurement').status_code==403

def test_expiry_retains_owned_snapshots_and_conditions(setup,session):
    users,login,notices,_=setup;a,b,admin=login('a'),login('b'),login('admin')
    grant(admin,users['a'],'intelligence')
    assert a.put('/api/member/follows/'+str(notices[0]),json={'stage':'saved','note':'MY_NOTE'}).status_code==200
    a.post('/api/member/searches',json={'name':'Saved','filters':{'country':'GHA'}})
    row=session.get(ProductEntitlement,(users['a'].id,'intelligence'));row.expires_at=db.utcnow()-timedelta(seconds=1)
    session.get(Article,notices[0]).title='NEW_AFTER_EXPIRY';session.commit()
    assert a.get('/api/member/procurement').status_code==403
    saved=a.get('/api/member/follows');assert saved.status_code==200 and saved.json()['items'][0]['title']=='Notice GHA'
    assert 'NEW_AFTER_EXPIRY' not in saved.text
    assert a.put('/api/member/follows/'+str(notices[0]),json={'stage':'reviewing','note':'Updated private note'}).status_code==200
    assert a.put('/api/member/follows/'+str(notices[1]),json={'stage':'saved'}).status_code==403
    assert len(a.get('/api/member/searches').json())==1
    assert b.get('/api/member/follows').json()['items']==[] and b.get('/api/member/searches').json()==[]

def test_snapshot_backfill_is_idempotent_and_does_not_rewrite_history(setup,session):
    users,_,notices,_=setup;session.add(ProcurementFollow(user_id=users['a'].id,article_id=notices[0],note='Existing note'));session.commit()
    assert saved_records.backfill(session)==1;session.commit()
    assert saved_records.backfill(session)==0
    session.get(Article,notices[0]).title='Changed source';session.commit()
    assert session.get(SavedNoticeSnapshot,(users['a'].id,notices[0])).data['title']=='Notice GHA'
    assert session.scalar(select(ProcurementFollow)).note=='Existing note'

def test_registration_creates_account_without_fabricated_intent(setup,session):
    _,login,_,_=setup;guest,admin=login(),login('admin')
    assert guest.post('/api/auth/registration-requests',json={'username':'new-client','display_name':'New','organization':'Company','password':'test-password-1'}).status_code==202
    app=admin.get('/api/admin/registration-requests').json()[0]
    assert admin.post(f"/api/admin/registration-requests/{app['id']}/review",json={'action':'approve'}).status_code==200
    u=session.scalar(select(User).where(User.username=='new-client'));assert u and u.role=='client'
    assert session.scalars(select(ClientServiceRequest).where(ClientServiceRequest.user_id==u.id)).all()==[]
    assert login('new-client').get('/api/member/overview').status_code==200
