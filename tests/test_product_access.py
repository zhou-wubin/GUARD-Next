from datetime import datetime,timedelta,date
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from qianshao import db
from qianshao.api.app import create_app
from qianshao.models import Article,EditorialEntry,Membership,ProcurementFollow,ProcurementSearch,Source
from qianshao.services import auth
from qianshao.seed_editorial import seed_editorial

PASSWORD='test-password-1'

def client(app,name=None):
    c=TestClient(app,headers={'X-QS':'1'},follow_redirects=False)
    if name: assert c.post('/api/auth/login',json={'username':name,'password':PASSWORD}).status_code==200
    return c

@pytest.fixture()
def setup(session):
    users={name:auth.create_user(session,name,PASSWORD,role=role) for name,role in [('admin','admin'),('op','operator'),('customer','client'),('other','client')]}
    source=Source(name='WB',kind='worldbank',url='https://search.worldbank.org/api/v2/procnotices',enabled=True,public_listing=True)
    session.add(source);session.flush()
    for i in range(6):
        url=f'https://projects.worldbank.org/en/projects-operations/procurement-detail/OP-{i}'
        session.add(Article(source_id=source.id,title=f'Construction {i}',url=url,url_hash=str(i).zfill(40),relevant=True,
                    summary='World Bank procurement notice: Invitation for Bids\nProcurement: RFB (CW)\n\nOfficial notice body.',
                    labels={'preset':{'primary_country':'GHA','opp_stage':'tendering','opp_deadline':(date.today()+timedelta(days=10)).isoformat(),'opp_issuer':'Agency','source_ref':'wb:'+str(i)}}))
    session.commit();return create_app(),users


def test_public_preview_cannot_enumerate_member_inventory(setup):
    app,_=setup;c=client(app);preview=c.get('/api/public/procurement').json()
    assert len(preview['items'])==3 and preview['indexed_count']==6 and preview['membership_required']
    assert all(set(item)=={'title','country_name','category_name','deadline','stage_name'} for item in preview['items'])
    for query in ['?offset=3&limit=100','?q=Construction%205','?country=NGA','?status=all','?due_days=1']:
        assert c.get('/api/public/procurement'+query).json()==preview
    assert c.get('/api/member/procurement').status_code==401
    assert c.get('/api/member/procurement/1').status_code==401
    assert c.get('/api/member/follows').status_code==401


def test_customer_membership_and_internal_boundary(setup,session):
    app,users=setup;c=client(app,'customer');admin=client(app,'admin');op=client(app,'op')
    assert not c.get('/api/member/access').json()['active']
    assert c.get('/api/member/procurement').status_code==403
    assert c.post('/api/member/requests',json={'note':'Ghana works'}).status_code==202
    assert c.get('/api/member/access').json()['request_pending']
    assert c.get('/api/member/procurement').status_code==403
    assert '公开动态' in c.get('/').text
    assert c.get('/team').headers['location']=='/member'
    assert c.get('/login').headers['location']=='/member'
    assert op.put('/api/admin/memberships/'+str(users['customer'].id),json={'enabled':True,'days':30}).status_code==403
    assert admin.put('/api/admin/memberships/'+str(users['customer'].id),json={'enabled':True,'days':30}).status_code==200
    assert c.get('/api/member/procurement').status_code==200
    assert c.get('/api/member/procurement/1').json()['body'].endswith('Official notice body.')
    for path in ['/api/projects','/api/radar','/api/events','/api/stats','/api/meta','/api/v1/ask','/api/v1/decisions','/api/admin/overview','/api/admin/content']:
        assert c.get(path).status_code==403
    row=session.get(Membership,users['customer'].id);row.expires_at=db.utcnow()-timedelta(seconds=1);session.commit()
    assert c.get('/api/member/procurement').status_code==403
    assert c.get('/api/member/procurement/1').status_code==403
    assert not c.get('/api/member/access').json()['active']


def test_follows_and_saved_searches_are_per_account(setup,session):
    app,users=setup
    for name in ['customer','other']: session.add(Membership(user_id=users[name].id,enabled=True,expires_at=db.utcnow()+timedelta(days=2)))
    session.commit();a,b=client(app,'customer'),client(app,'other')
    assert a.put('/api/member/follows/1',json={'stage':'reviewing','note':'PRIVATE_CUSTOMER_NOTE'}).status_code==200
    assert b.get('/api/member/follows').json()['items']==[]
    assert b.get('/api/member/procurement/1').json()['follow'] is None
    assert 'PRIVATE_CUSTOMER_NOTE' not in b.get('/api/member/procurement').text
    assert a.get('/api/member/follows').json()['items'][0]['follow']['note']=='PRIVATE_CUSTOMER_NOTE'
    saved=a.post('/api/member/searches',json={'name':'Ghana works','filters':{'country':'GHA','category':'CW'}}).json()
    assert b.get('/api/member/searches').json()==[]
    assert b.delete('/api/member/searches/'+str(saved['id'])).status_code==404
    assert a.delete('/api/member/searches/'+str(saved['id'])).status_code==204
    assert a.get('/api/member/searches').json()==[]
    assert a.put('/api/member/follows/1',json={'stage':'not-a-stage'}).status_code==422
    a.headers.pop('X-QS');assert a.put('/api/member/follows/1',json={'stage':'saved'}).status_code==403


def test_draft_publication_and_member_body(setup,session):
    app,users=setup;admin=client(app,'admin');guest=client(app);customer=client(app,'customer')
    body={'slug':'ghana-guard-guide','kind':'guide','title':'加纳自编指南','summary':'PUBLIC_SUMMARY',
          'body':'PRIVATE_MEMBER_BODY '+('经过编辑整理的原创内容。'*12),'authorship':'original','author':'GUARD编辑','visibility':'member','status':'draft'}
    result=admin.post('/api/admin/content',json=body);assert result.status_code==201
    id=result.json()['id'];assert guest.get('/api/public/content/ghana-guard-guide').status_code==404
    assert guest.get('/api/public/content').json()['total']==0
    body['status']='published';assert admin.put(f'/api/admin/content/{id}',json=body).status_code==200
    public=guest.get('/api/public/content/ghana-guard-guide');assert public.json()['locked'] and 'PRIVATE_MEMBER_BODY' not in public.text
    assert 'source_url' not in public.json() and 'body' not in public.json()
    assert customer.get('/api/public/content/ghana-guard-guide').json()['locked']
    session.add(Membership(user_id=users['customer'].id,enabled=True,expires_at=db.utcnow()+timedelta(days=1)));session.commit()
    assert 'PRIVATE_MEMBER_BODY' in customer.get('/api/public/content/ghana-guard-guide').text
    # 防止两个编辑用同一旧版本相互覆盖。
    assert admin.put(f'/api/admin/content/{id}',json=body).status_code==409
    invalid=body|{'slug':'fake-event','kind':'exhibition','event_start':None};assert admin.post('/api/admin/content',json=invalid).status_code==422
    assert guest.get('/api/admin/content').status_code==401
    assert customer.post('/api/admin/content',json=body).status_code==403


def test_seed_catalog_has_real_references_and_original_drafts(session):
    assert seed_editorial(session)==8;session.commit();assert seed_editorial(session)==0;session.commit()
    c=client(create_app());assert c.get('/api/public/content?kind=activities').json()['total']==3
    assert c.get('/api/public/content?authorship=original').json()['total']==0
    assert c.get('/api/public/content?kind=training&timing=on_demand').json()['total']==1
    for path in ['/guides','/research','/procedures','/training','/events','/library/itc-supply-chain-learning']:
        assert c.get(path).status_code==200 and '/assets/catalog.js' in c.get(path).text
    itc=c.get('/api/public/content/itc-supply-chain-learning').json()
    gepa=c.get('/api/public/content/ghana-gepa-export-school').json()
    assert itc['timing']=='on_demand' and gepa['timing']=='undated'
    assert gepa['event_start'] is None


def test_official_source_monitor_detects_changes_without_rewriting_content(session,monkeypatch):
    from types import SimpleNamespace
    from qianshao.services import editorial
    row=EditorialEntry(slug='monitor-example',kind='conference',title='Verified event',summary='Existing summary',
                       body='EDITORIAL_BODY',source_name='Official',source_url='https://miningindaba.com/',
                       status='published',event_start=date(2027,2,8))
    session.add(row);session.commit()
    payload=['A'*300]
    class FakeClient:
        def __init__(self,**kw): pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def get(self,url,**kw):return SimpleNamespace(status_code=200,text='<p>'+payload[0]+'</p>')
    monkeypatch.setattr(editorial,'PoliteClient',FakeClient)
    assert editorial.refresh_sources()['checked']==1
    session.expire_all();row=session.get(EditorialEntry,row.id);assert row.source_check_status=='ok'
    row.source_checked_at=None;session.commit();payload[0]='B'*300
    editorial.refresh_sources();session.expire_all();row=session.get(EditorialEntry,row.id)
    assert row.source_check_status=='changed' and row.body=='EDITORIAL_BODY' and row.event_start==date(2027,2,8)
    row.source_checked_at=None;session.commit();editorial.refresh_sources();session.expire_all()
    assert session.get(EditorialEntry,row.id).source_check_status=='changed'


def test_public_preview_handoff_preserves_access_and_notice(setup, session):
    app, users = setup
    guest, buyer = client(app), client(app, 'customer')
    page = guest.get('/api/public/procurement').json()
    key = page['preview_keys'][0]
    path = '/api/member/preview/' + key
    target = '/member#notices/' + key
    assert buyer.get('/login', params={'next':target}).headers['location'] == target
    assert buyer.get('/login', params={'next':'/admin/'}).headers['location'] == '/member'
    assert guest.get(path).status_code == 401
    assert buyer.get(path).status_code == 403
    session.add(Membership(user_id=users['customer'].id,enabled=True,expires_at=db.utcnow()+timedelta(days=2)))
    session.commit()
    notice = buyer.get(path).json()
    assert notice['title'] == page['items'][0]['title']
    assert buyer.get('/api/member/preview/'+'a'*32).status_code == 404
    assert buyer.put('/api/member/follows/'+str(notice['id']), json={'stage':'saved','note':'personal'}).status_code == 200
    assert buyer.get(path).json()['follow']['note'] == 'personal'
    source = session.scalar(select(Source).where(Source.name=='WB'))
    source.public_listing = False
    session.commit()
    assert buyer.get(path).status_code == 404


def test_public_entry_and_single_team_shell(setup):
    app, _ = setup
    visitor = client(app)
    assert visitor.get('/team').headers['location'] == '/login?next=/team'
    assert visitor.get('/admin/').status_code == 302
    for name in [None, 'admin', 'op', 'customer']:
        c = client(app, name)
        page = c.get('/')
        assert page.status_code == 200 and 'front-tenders' in page.text
        assert 'assets/app.js' not in page.text and 'assets/public.js' in page.text
        if name in ('admin', 'op'):
            team = c.get('/team')
            assert team.status_code == 200 and 'no-store' in team.headers['cache-control']
            assert team.content == c.get('/admin/').content == c.get('/admin/index.html').content
            assert c.get('/login').headers['location'] == '/team'
            assert c.get('/login',params={'next':'//invalid.example'}).headers['location'] == '/team'
        if name == 'customer':
            assert c.get('/team').headers['location'] == '/member'
            assert c.get('/api/admin/overview').status_code == 403


@pytest.mark.parametrize('kind', ['investment', 'risk'])
def test_published_channels_require_sources_and_never_expose_private_projects(setup,kind):
    app,_=setup
    guest,op,buyer=client(app),client(app,'op'),client(app,'customer')
    channels=['/guides','/investment','/procurement','/risk','/services','/training']
    for path in channels:
        response=guest.get(path)
        assert response.status_code==200
        nav=response.text.split('aria-label="栏目导航">')[1].split('</nav>')[0]
        assert nav.count('<a ')==6 and all('href="'+p+'"' in nav for p in channels)
    api='/api/public/content?kind='+kind
    payload={'kind':kind,'title':'测试资料','slug':'pilot-'+kind,'country':'GHA','status':'draft',
             'summary':'Published abstract','body':'RESTRICTED_BODY','authorship':'reference','visibility':'member'}
    draft=op.post('/api/admin/content',json=payload)
    assert draft.status_code==201 and guest.get(api).json()['total']==0
    target='/api/admin/content/'+str(draft.json()['id'])
    payload.update(status='published')
    assert op.put(target,json=payload).status_code==422
    payload.update(source_name='Official',source_date='2025-01-01',source_url='https://example.org/notice')
    assert buyer.put(target,json=payload).status_code==403
    assert op.put(target,json=payload).status_code==200
    data=guest.get(api+'&country=GHA').json()
    assert data['total']==1 and data['items'][0]['kind']==kind
    assert next(c['iso2'] for c in data['countries'] if c['code']=='GHA')=='GH'
    assert 'RESTRICTED_BODY' not in str(data)
    assert guest.get('/api/public/content/pilot-'+kind).json()['locked']
    assert guest.get(api+'&country=KEN').json()['total']==0
    assert buyer.get('/api/member/projects').json()['items']==[]
