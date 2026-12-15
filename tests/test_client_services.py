from datetime import date,timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from qianshao.api.app import create_app
from qianshao.models import ClientServiceRequest,User
from qianshao.services import auth

@pytest.fixture()
def setup(session):
    users={n:auth.create_user(session,n,'test-password-1',role=r) for n,r in [('admin','admin'),('op','operator'),('a','client'),('b','client')]}
    session.commit();app=create_app()
    def login(name=None):
        c=TestClient(app,headers={'X-QS':'1'})
        if name: assert c.post('/api/auth/login',json={'username':name,'password':'test-password-1'}).status_code==200
        return c
    return users,login

def create(c):
    r=c.post('/api/member/services',json={'service':'research','title':'Ghana market','brief':'Assess the engineering market','country':'Ghana','industry':'Engineering'})
    assert r.status_code==201;return r.json()

def quote(user_id,revision=1,**extra):
    return {'revision':revision,'status':'quoted','owner_id':user_id,'internal_note':'PRIVATE_OPERATIONS','quote_cny':1200,'scope':'A dated source list and a five-page assessment','due_date':str(date.today()+timedelta(days=10)),**extra}

def test_unpaid_customer_service_privacy_and_csrf(setup):
    users,login=setup;a,b,guest=login('a'),login('b'),login();row=create(a);id=row['id']
    assert a.get('/api/member/procurement').status_code==403
    assert b.get('/api/member/services').json()['items']==[]
    for suffix in ['', '/messages','/confirm']:
        r=b.get(f'/api/member/services/{id}') if not suffix else b.post(f'/api/member/services/{id}'+suffix,json={'revision':1,'body':'not mine'})
        assert r.status_code==404
    assert guest.get('/api/member/services').status_code==401
    assert a.get('/api/admin/client-services').status_code==403
    a.headers.pop('X-QS');assert a.post('/api/member/services',json={}).status_code==403

def test_quote_customer_confirmation_and_delivery(setup):
    users,login=setup;a,op=login('a'),login('op');id=create(a)['id'];url=f'/api/admin/client-services/{id}'
    payload=quote(users['op'].id)
    for invalid in [{'scope':''},{'owner_id':users['a'].id},{'quote_cny':None},{'quote_cny':1.25},{'due_date':str(date.today()-timedelta(days=1))}]:
        assert op.put(url,json=payload|invalid).status_code==422
    assert op.put(url,json=payload|{'status':'in_progress'}).status_code==409
    r=op.put(url,json=payload);assert r.status_code==200;r=r.json();assert r['revision']==2
    visible=a.get(f'/api/member/services/{id}');assert 'PRIVATE_OPERATIONS' not in visible.text and 'owner_id' not in visible.json()
    assert visible.json()['status']=='quoted'
    assert a.post(f'/api/member/services/{id}/confirm',json={'revision':1}).status_code==409
    assert a.post(f'/api/member/services/{id}/confirm',json={'revision':2}).status_code==200
    assert a.get('/api/member/procurement').status_code==403  # quotation never grants access
    assert a.post(f'/api/member/services/{id}/confirm',json={'revision':3}).status_code==409
    assert op.put(url,json=payload|{'revision':3,'status':'in_progress','quote_cny':1300}).status_code==409
    r=op.put(url,json=payload|{'revision':3,'status':'in_progress'});assert r.status_code==200
    assert op.put(url,json=payload|{'revision':4,'status':'delivered'}).status_code==422
    r=op.put(url,json=payload|{'revision':4,'status':'delivered','reply':'Delivered findings in this service record.'});assert r.status_code==200
    assert 'Delivered findings' in a.get(f'/api/member/services/{id}').text
    assert op.put(url,json=payload|{'revision':5,'status':'closed'}).status_code==200
    assert a.post(f'/api/member/services/{id}/messages',json={'revision':6,'body':'more'}).status_code==409

def test_reply_updates_revision_and_whitespace_is_rejected(setup):
    users,login=setup;a=login('a');id=create(a)['id']
    assert a.post('/api/member/services',json={'service':'research','title':'  ','brief':'text'}).status_code==422
    url=f'/api/member/services/{id}/messages'
    assert a.post(url,json={'revision':1,'body':'Please focus on Ghana'}).status_code==200
    assert a.post(url,json={'revision':1,'body':'stale update'}).status_code==409
    assert a.get(f'/api/member/services/{id}').json()['messages'][0]['body']=='Please focus on Ghana'

def test_approved_registration_creates_account_without_initial_service(setup,session):
    users,login=setup;guest,admin=login(),login('admin')
    body={'username':'new-customer','display_name':'Customer','organization':'Engineering Co','password':'test-password-1'}
    assert guest.post('/api/auth/registration-requests',json=body).status_code==202
    request=admin.get('/api/admin/registration-requests').json()[0]
    url=f"/api/admin/registration-requests/{request['id']}/review"
    assert admin.post(url,json={'action':'approve'}).status_code==200
    assert admin.post(url,json={'action':'approve'}).status_code==409
    customer=session.scalar(select(User).where(User.username=='new-customer'))
    rows=session.scalars(select(ClientServiceRequest).where(ClientServiceRequest.user_id==customer.id)).all()
    assert rows==[]

def test_service_routes_and_shared_navigation(setup):
    _,login=setup;c=login()
    for url in ['/services','/about','/procurement','/guides','/login']:
        r=c.get(url);assert r.status_code==200
        assert 'href="/services"' in r.text and '/assets/site-shell.js' in r.text
    home=c.get('/about').text
    assert '项目巡检 <small>WATCH' not in home
    assert '精选公告' in c.get('/procurement').text
    member=c.get('/member').text
    assert 'href="#services"' in member and '/assets/member.js' in member
    assert '/assets/site-shell.js' not in member


def test_park_research_request_preserves_public_snapshot_and_customer_isolation(setup, session, monkeypatch):
    from qianshao.api.parks import registry
    from qianshao.models import ClientServicePark, ClientProject
    users, login = setup
    a, b, op = login('a'), login('b'), login('op')
    park_id = 'arise-ng-remo'
    original = next(p for p in registry()['records'] if p['id'] == park_id)
    name = original['name']
    response = a.post('/api/member/services', json={
        'service': 'research', 'title': 'Evaluate this candidate', 'brief': 'Confirm power and plots',
        'park_id': park_id,
    })
    assert response.status_code == 201
    created = response.json()
    ident = created['id']
    assert created['park']['park_id'] == park_id
    snapshot = created['park']['snapshot']
    assert snapshot['name'] == name
    assert snapshot['standardized']['areas'][0]['value_ha'] is None
    assert not {'sources', 'source_ids', 'observations', 'notes', 'url'} & snapshot.keys()
    assert created['project_id'] is None
    assert session.scalar(select(ClientProject).where(ClientProject.user_id == users['a'].id)) is None
    assert session.get(ClientServicePark, ident).park_id == park_id
    assert a.get('/api/member/procurement').status_code == 403
    monkeypatch.setitem(original, 'name', 'Updated public park name')
    mine = a.get(f'/api/member/services/{ident}').json()
    assert mine['park']['snapshot']['name'] == name  # Submitted context must not change with the registry.
    assert op.get(f'/api/admin/client-services/{ident}').json()['park'] == mine['park']
    assert b.get(f'/api/member/services/{ident}').status_code == 404
    assert b.get('/api/member/services').json()['items'] == []


def test_invalid_park_context_creates_no_service_or_relation(setup, session):
    from qianshao.models import ClientServicePark
    _, login = setup
    a = login('a')
    body = {'service': 'research', 'title': 'Selection', 'brief': 'Need assessment'}
    assert a.post('/api/member/services', json=body | {'park_id': 'missing-park'}).status_code == 404
    for value in ['', '../private', 'https://invalid.example', 'a' * 101]:
        assert a.post('/api/member/services', json=body | {'park_id': value}).status_code == 422
    assert session.scalar(select(ClientServiceRequest)) is None
    assert session.scalar(select(ClientServicePark)) is None


def test_existing_service_without_park_stays_usable(setup):
    _, login = setup
    a = login('a')
    created = create(a)
    assert created['park'] is None
    assert a.get(f"/api/member/services/{created['id']}").json()['park'] is None


def test_service_handoff_draft_expiry_and_refreshed_quote(setup, monkeypatch):
    from qianshao.api import client_services
    users, login = setup
    a, op, b = login('a'), login('op'), login('b')
    ident = create(a)['id']
    url = f'/api/admin/client-services/{ident}'
    mine = f'/api/member/services/{ident}'
    draft = quote(users['op'].id, status='clarifying')
    assert op.put(url, json=draft).status_code == 200
    for entry in [a.get(mine).json(), a.get('/api/member/services').json()['items'][0]]:
        assert not entry['can_confirm'] and not entry['scope']
        assert entry['quote_cny'] is None and entry['due_date'] is None
    assert op.get(url).json()['scope'] == draft['scope']
    assert op.put(url, json=quote(users['op'].id, revision=2)).status_code == 200
    assert op.get('/api/admin/overview').json()['service_counts']['quoted'] == 1
    assert a.get('/api/member/overview').json()['services'][0]['status_name']=='待确认方案'
    assert b.get('/api/member/overview').json()['services']==[]
    assert a.get(mine).json()['can_confirm']
    tomorrow = date.today()+timedelta(days=11)
    monkeypatch.setattr(client_services,'business_day',lambda:tomorrow)
    assert not a.get(mine).json()['can_confirm']
    assert a.post(mine+'/confirm',json={'revision':3}).status_code == 409
    fresh=quote(users['op'].id,revision=3,due_date=str(tomorrow+timedelta(days=2)))
    assert op.put(url,json=fresh).status_code == 200
    assert a.post(mine+'/confirm',json={'revision':3}).status_code == 409
    assert a.post(mine+'/confirm',json={'revision':4}).status_code == 200
    assert op.get('/api/admin/client-services?status=confirmed').json()['total']==1
    assert op.get('/api/admin/client-services?status=quoted').json()['items']==[]
    assert a.get('/api/member/procurement').status_code==403


def test_queue_counts_and_paging_cover_old_requests(setup,session):
    users, login=setup
    for i in range(53):
        session.add(ClientServiceRequest(user_id=users['a'].id,service='research',title=str(i),brief='sample',status='submitted'))
    session.commit()
    op=login('op')
    first=op.get('/api/admin/client-services').json()
    last=op.get('/api/admin/client-services?offset=50').json()
    assert first['total']==53 and first['counts']=={'submitted':53}
    assert len({item['id'] for item in first['items']+last['items']})==53
    assert op.get('/api/admin/client-services?status=typo').status_code==422
