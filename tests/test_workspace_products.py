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


def revise_notice(session, ident, **preset_changes):
    from qianshao.services import procurement_updates as updates
    article = session.get(Article, ident)
    source = session.get(Source, article.source_id)
    before = updates.snapshot(article, source)
    article.labels = article.labels | {'preset': article.labels['preset'] | preset_changes}
    updates.record(session, article, source, before)
    session.commit()


def test_procurement_change_feed_is_private_scoped_and_read_state_persists(setup, session):
    users, login, notices, _ = setup
    a, b, admin = login('a'), login('b'), login('admin')
    assert login().get('/api/member/procurement-updates').status_code == 401
    assert a.get('/api/member/procurement-updates').status_code == 403
    grant(admin, users['a'], 'intelligence', {'countries':['GHA'], 'categories':['CW']})
    grant(admin, users['b'], 'intelligence')
    a.put('/api/member/follows/'+str(notices[0]), json={'stage':'saved','note':'PRIVATE NOTE'})
    a.post('/api/member/searches', json={'name':'Ghana works','filters':{'country':'GHA','category':'CW'}})
    revise_notice(session, notices[0], opp_deadline=str(date.today()+timedelta(days=20)))
    revise_notice(session, notices[1], opp_deadline=str(date.today()+timedelta(days=20)))
    feed = a.get('/api/member/procurement-updates').json()
    assert len(feed['items']) == 1
    update = feed['items'][0]
    assert update['reasons'] == ['已收藏公告','保存条件：Ghana works']
    assert update['changes'][0]['field'] == 'deadline' and not update['body_changed']
    assert not update['read'] and 'PRIVATE NOTE' not in str(feed)
    ident = update['id']
    assert b.get('/api/member/procurement-updates').json()['items'] == []
    assert b.put(f'/api/member/procurement-updates/{ident}/read').status_code == 404
    assert a.put(f'/api/member/procurement-updates/{ident}/read').json()['read']
    assert a.put(f'/api/member/procurement-updates/{ident}/read').status_code == 200
    assert a.get('/api/member/procurement-updates').json()['items'][0]['read']
    session.get(ProductEntitlement,(users['a'].id,'intelligence')).expires_at=db.utcnow()-timedelta(seconds=1)
    session.commit()
    assert a.get('/api/member/procurement-updates').status_code == 403
    assert a.put(f'/api/member/procurement-updates/{ident}/read').status_code == 403
    assert a.get('/api/member/follows').json()['items'][0]['deadline'] != update['notice']['deadline']


def test_saved_conditions_match_new_notices_and_changes_leaving_the_condition(setup, session):
    from qianshao.services import procurement_updates as updates
    users, login, notices, _ = setup
    a, admin = login('a'), login('admin')
    grant(admin, users['a'], 'intelligence')
    a.post('/api/member/searches', json={'name':'Works','filters':{'q':'GHA','country':'GHA','category':'CW','status':'active'}})
    article = session.get(Article, notices[0])
    updates.record(session, article, session.get(Source, article.source_id));session.commit()
    assert a.get('/api/member/procurement-updates').json()['items'][0]['kind'] == 'new'
    revise_notice(session, notices[0], opp_stage='awarded')
    items = a.get('/api/member/procurement-updates').json()['items']
    assert len(items) == 2 and items[0]['kind'] == 'changed'
    assert items[0]['changes'][0]['after'] == 'awarded'
    assert items[0]['changes'][0]['after_text'] == '已授标'
    search = a.get('/api/member/searches').json()[0]
    a.delete('/api/member/searches/'+str(search['id']))
    assert a.get('/api/member/procurement-updates').json()['items'] == []


def test_updates_do_not_retroactively_notify_or_leak_corrected_scope(setup, session):
    users, login, notices, _ = setup
    a, admin = login('a'), login('admin')
    grant(admin, users['a'], 'intelligence', {'countries':['GHA']})
    revise_notice(session, notices[0], opp_deadline=str(date.today()+timedelta(days=20)))
    a.put('/api/member/follows/'+str(notices[0]), json={'stage':'saved'})
    a.post('/api/member/searches', json={'name':'Ghana','filters':{'country':'GHA'}})
    assert a.get('/api/member/procurement-updates').json()['items'] == []
    revise_notice(session, notices[0], primary_country='NGA')
    assert a.get('/api/member/procurement-updates').json()['items'] == []


def test_update_cursor_paging_dismissed_and_disabled_source(setup, session):
    from qianshao.models import ProcurementRevision
    users, login, notices, _ = setup
    a, admin = login('a'), login('admin')
    grant(admin, users['a'], 'intelligence')
    a.put('/api/member/follows/'+str(notices[0]), json={'stage':'saved'})
    for days in [20,21,22]:revise_notice(session, notices[0], opp_deadline=str(date.today()+timedelta(days=days)))
    first = a.get('/api/member/procurement-updates?limit=2').json()
    assert len(first['items']) == 2 and first['next_before_id']
    second = a.get('/api/member/procurement-updates?limit=2&before_id='+str(first['next_before_id'])).json()
    assert len(second['items']) == 1 and not second['next_before_id']
    assert not {r['id'] for r in first['items']} & {r['id'] for r in second['items']}
    oldest = session.get(ProcurementRevision, second['items'][0]['id'])
    oldest.observed_at = db.utcnow()-timedelta(days=31);session.commit()
    assert len(a.get('/api/member/procurement-updates').json()['items']) == 2
    a.put('/api/member/follows/'+str(notices[0]), json={'stage':'dismissed'})
    assert a.get('/api/member/procurement-updates').json()['items'] == []
    a.put('/api/member/follows/'+str(notices[0]), json={'stage':'saved'})
    source = session.get(Source, session.get(Article,notices[0]).source_id)
    source.enabled=False;session.commit()
    assert a.get('/api/member/procurement-updates').json()['items'] == []


def test_same_reference_follow_matches_later_notice_without_changing_saved_snapshot(setup, session):
    from qianshao.services import procurement_updates as updates
    users, login, notices, _ = setup
    a, admin = login('a'), login('admin')
    grant(admin, users['a'], 'intelligence')
    a.put('/api/member/follows/'+str(notices[0]), json={'stage':'saved'})
    original = session.get(Article, notices[0])
    award = Article(source_id=original.source_id,title='Contract award for the same reference',
        url='https://projects.worldbank.org/en/projects-operations/procurement-detail/NEW-AWARD',
        url_hash='award-hash',relevant=True,summary=original.summary,
        labels={'preset':original.labels['preset'] | {'opp_stage':'awarded'}})
    session.add(award);session.flush()
    updates.record(session,award,session.get(Source,original.source_id));session.commit()
    item = a.get('/api/member/procurement-updates').json()['items'][0]
    assert item['notice_id'] == award.id
    assert item['reasons'] == ['收藏公告同编号后续公告']
    assert a.get('/api/member/follows').json()['items'][0]['stage'] == 'tendering'


def test_sparse_update_pagination_has_a_cursor_without_losing_matching_rows(setup, session):
    from qianshao.models import ProcurementRevision
    from qianshao.services import procurement_updates as updates
    users, login, notices, _ = setup
    a, admin = login('a'), login('admin')
    grant(admin, users['a'], 'intelligence')
    a.post('/api/member/searches',json={'name':'Ghana','filters':{'country':'GHA'}})
    article = session.get(Article,notices[0]);source = session.get(Source,article.source_id)
    updates.record(session,article,source);session.flush()
    other = session.get(Article,notices[1]);data = updates.snapshot(other,source)
    session.add_all([ProcurementRevision(article_id=other.id,after=data) for _ in range(501)])
    session.commit()
    first = a.get('/api/member/procurement-updates').json()
    assert first['items'] == [] and first['next_before_id']
    second = a.get('/api/member/procurement-updates?before_id='+str(first['next_before_id'])).json()
    assert len(second['items']) == 1 and second['items'][0]['notice_id'] == article.id
