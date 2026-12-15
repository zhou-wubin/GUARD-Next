from datetime import timedelta,date
import re
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from qianshao import db
from qianshao.api.app import create_app
from qianshao.models import Article,ClientProject,ClientProjectNotice,Membership,Project,Source
from qianshao.services import auth

PASSWORD='project-test-password'
@pytest.fixture()
def setup(session):
    users={n:auth.create_user(session,n,PASSWORD,role=r) for n,r in [('admin','admin'),('a','client'),('b','client'),('unpaid','client')]}
    for n in ['a','b']:session.add(Membership(user_id=users[n].id,enabled=True,expires_at=db.utcnow()+timedelta(days=3)))
    session.add(Project(code='TEAM-PRIVATE',name='PRIVATE_TEAM_PROJECT',country='GHA',industry='mining'))
    source=Source(name='WB',kind='worldbank',url='https://search.worldbank.org/api/v2/procnotices',enabled=True,public_listing=True)
    session.add(source);session.flush()
    article=Article(source_id=source.id,title='Official construction notice',url='https://projects.worldbank.org/en/projects-operations/procurement-detail/OP-123',url_hash='123'.zfill(40),relevant=True,
        summary='World Bank procurement notice: Invitation for Bids\nProcurement: RFB (CW)\n\nOfficial body',labels={'preset':{'primary_country':'GHA','opp_stage':'tendering','opp_deadline':str(date.today()+timedelta(days=10)),'source_ref':'wb:123'}})
    session.add(article);session.commit();app=create_app()
    def login(name=None):
        c=TestClient(app,headers={'X-QS':'1'},follow_redirects=False)
        if name:assert c.post('/api/auth/login',json={'username':name,'password':PASSWORD}).status_code==200
        return c
    return users,login,article.id

def project(c,**extra):
    payload={'name':'Ghana infrastructure project','country':'GHA','industry':'infrastructure','dependencies':[{'kind':'route','name':'Tema road','aliases':['Tema highway']}],**extra}
    r=c.post('/api/member/projects',json=payload);assert r.status_code==201;return r.json()

def test_project_ownership_and_internal_boundary(setup):
    users,login,_=setup;a,b,guest=login('a'),login('b'),login();p=project(a)
    assert a.get('/api/member/projects').json()['stats']['projects']==1
    assert b.get('/api/member/projects').json()['items']==[]
    assert 'PRIVATE_TEAM_PROJECT' not in a.get('/api/member/projects').text
    for suffix in ['','/context']:
        assert b.get(f"/api/member/projects/{p['id']}"+suffix).status_code==404
        assert guest.get(f"/api/member/projects/{p['id']}"+suffix).status_code==401
    assert b.put('/api/member/projects/'+str(p['id']),json=p).status_code==404
    assert a.get('/api/projects').status_code==403
    a.headers.pop('X-QS');assert a.post('/api/member/projects',json={}).status_code==403

def test_expired_members_retain_basic_records_but_cannot_link_new_procurement(setup,session):
    users,login,notice=setup;a=login('a');p=project(a)
    assert a.put(f"/api/member/projects/{p['id']}/notices/{notice}").status_code==200
    membership=session.get(Membership,users['a'].id);membership.expires_at=db.utcnow()-timedelta(seconds=1);session.commit()
    assert a.get('/api/member/projects').json()['can_edit']
    assert len(a.get(f"/api/member/projects/{p['id']}").json()['notices'])==1
    assert a.put('/api/member/projects/'+str(p['id']),json=p).status_code==200
    assert a.put(f"/api/member/projects/{p['id']}/notices/{notice}").status_code==403
    assert a.post(f"/api/member/projects/{p['id']}/checks",json={'title':'check'}).status_code==201
    assert a.get('/api/member/procurement').status_code==403
    assert login('unpaid').post('/api/member/projects',json={'name':'test','country':'GHA','industry':'mining'}).status_code==201

def test_project_revision_archive_and_validation(setup):
    _,login,_=setup;a=login('a');p=project(a)
    body={**p,'stage':'construction'}
    r=a.put('/api/member/projects/'+str(p['id']),json=body);assert r.status_code==200
    assert a.put('/api/member/projects/'+str(p['id']),json=body).status_code==409
    assert a.post('/api/member/projects',json=body|{'country':'USA'}).status_code==422
    assert a.post('/api/member/projects',json=body|{'name':' '}).status_code==422
    body=r.json()|{'stage':'archived'}
    assert a.put('/api/member/projects/'+str(p['id']),json=body).status_code==200
    assert a.get('/api/member/projects').json()['stats']['projects']==0
    assert a.get('/api/member/projects').json()['items'][0]['stage']=='archived'

def test_notice_association_is_owned_idempotent_snapshot(setup,session):
    _,login,id=setup;a,b=login('a'),login('b');p=project(a);url=f"/api/member/projects/{p['id']}/notices/{id}"
    assert b.put(url).status_code==404
    first=a.put(url);assert first.status_code==200
    article=session.get(Article,id);article.title='CHANGED_AFTER_SNAPSHOT';session.commit()
    assert a.put(url).json()==first.json()
    assert len(session.scalars(select(ClientProjectNotice)).all())==1
    detail=a.get('/api/member/projects/'+str(p['id'])).json();assert detail['notices'][0]['title']=='Official construction notice'
    assert a.get('/api/member/projects').json()['stats']['linked_notices']==1

def test_inspections_are_manual_with_actions_and_revision(setup):
    _,login,_=setup;a,b=login('a'),login('b');p=project(a);url=f"/api/member/projects/{p['id']}/checks"
    payload={'title':'Road access','dependency':'Tema road','observation':'Need to check current access','due_date':str(date.today()-timedelta(days=1))}
    assert b.post(url,json=payload).status_code==404
    r=a.post(url,json=payload);assert r.status_code==201;item=r.json()
    assert item['status']=='open' and '未经 GUARD' in item['attribution']
    stats=a.get('/api/member/projects').json()['stats'];assert stats['open_checks']==1 and stats['overdue_checks']==1
    assert a.put(url+'/'+str(item['id']),json=item|{'status':'done'}).status_code==422
    assert a.put(url+'/'+str(item['id']),json=item|{'evidence_url':'javascript:alert(1)'}).status_code==422
    assert a.put(url+'/'+str(item['id']),json=item|{'status':'done','action':'Confirmed access with local operator'}).status_code==200
    assert a.put(url+'/'+str(item['id']),json=item).status_code==409
    assert a.get('/api/member/projects').json()['stats']['open_checks']==0

def test_project_context_never_contains_internal_events_or_notes(setup,session):
    _,login,_=setup;a=login('a');p=project(a)
    public=Source(name='Public news',kind='rss',url='https://example.org/rss',enabled=True,public_listing=True)
    private=Source(name='SECRET_SOURCE',kind='rss',url='https://example.org/private',enabled=True,public_listing=False)
    session.add_all([public,private]);session.flush()
    for i,source in enumerate([public,private]):session.add(Article(source_id=source.id,title='Ghana market news' if not i else 'SECRET_TITLE',url=f'https://example.org/{i}',url_hash=str(i).zfill(40),relevant=True,summary='PRIVATE_SUMMARY',content='PRIVATE_BODY',labels={'primary_country':'GHA'}))
    session.commit();r=a.get(f"/api/member/projects/{p['id']}/context");assert r.status_code==200
    assert r.json()['items'][0]['title']=='Ghana market news'
    assert 'PRIVATE_' not in r.text and 'SECRET_' not in r.text
    assert '未证明' in r.json()['attribution']

def test_research_request_links_only_owned_project(setup):
    _,login,_=setup;a,b=login('a'),login('b');p=project(a)
    body={'service':'project_support','title':'Project assessment','brief':'Check site access','project_id':p['id']}
    assert b.post('/api/member/services',json=body).status_code==404
    r=a.post('/api/member/services',json=body);assert r.status_code==201
    assert a.get('/api/member/services/'+str(r.json()['id'])).json()['project_id']==p['id']
    assert len(a.get('/api/member/projects/'+str(p['id'])).json()['services'])==1

def test_shared_public_shell_and_workbench_naming(setup):
    _,login,_=setup;c=login();headers=[]
    for path in ['/about','/procurement','/guides','/research','/procedures','/training','/events','/services','/login']:
        response=c.get(path);assert response.status_code==200
        assert '<!--GUARD_' not in response.text and '机会工作台' not in response.text
        headers.append(re.search(r'<header class="site-header.*?</header>',response.text,re.S).group())
    assert len(set(headers))==1
    html=c.get('/member').text
    assert all(label in html for label in ['客户中心','市场与情报','我的项目','研究资料','我的关注','我的服务','账号与权益'])
    assert 'product-header' not in html and '运营后台' not in html
    assert '/assets/member.js' in html
    for path in ['/about.html','/member.html','/login.html']:assert c.get(path).status_code==302


def test_notice_research_can_be_found_after_project_creation_without_sharing(setup):
    _,login,notice=setup
    a,b=login('a'),login('b')
    body={'service':'research','notice_id':notice,'title':'Earlier research','brief':'Check qualifications'}
    original=a.post('/api/member/services',json=body).json()
    assert b.post('/api/member/services',json=body|{'title':'Other buyer'}).status_code==201
    p=project(a)
    url='/api/member/projects/'+str(p['id'])
    assert not a.get(url).json()['notice_services']
    assert a.put(f'{url}/notices/{notice}').status_code==200
    result=a.get(url).json()
    assert [r['id'] for r in result['notice_services']]==[original['id']]
    assert not result['services']
    assert a.get('/api/member/services/'+str(original['id'])).json()['project_id'] is None
    assert b.get(url).status_code==404
