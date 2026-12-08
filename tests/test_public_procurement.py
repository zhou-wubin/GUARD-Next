from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from qianshao.api.app import create_app
from qianshao.api import public
from qianshao.models import Article, Source
from qianshao.services import auth
from qianshao.pipeline.fetchers import url_hash


@pytest.fixture()
def client(session, monkeypatch):
    monkeypatch.setattr(public, 'procurement_today', lambda: date(2026, 12, 7))
    source = Source(name='WB Public', kind='worldbank', url='https://search.worldbank.org/api/v2/procnotices', public_listing=True)
    private = Source(name='PRIVATE_SOURCE', kind='worldbank', url='https://search.worldbank.org/api/v2/procnotices')
    rss = Source(name='RSS', kind='rss', url='https://example.org/rss', public_listing=True)
    fake = Source(name='OTHER_HOST', kind='worldbank', url='https://example.org/rss', public_listing=True)
    session.add_all([source, private, rss, fake]); session.flush()
    def add(id, source=source, country='GHA', deadline='2026-12-10', stage='tendering', ref=None, day=7, url=None, category='CW'):
        url = url or f'https://projects.worldbank.org/en/projects-operations/procurement-detail/{id}'
        session.add(Article(source_id=source.id, title=f'Road works {id}', url=url, url_hash=url_hash(url),
                            relevant=True, fetched_at=datetime(2026,12,7,13), published_at=datetime(2026,12,day),
                            summary=f'World Bank procurement notice: Invitation for Bids\nProcurement: Request for Bids ({category})\n\nPRIVATE_BODY',
                            content='PRIVATE_CONTENT', labels={'primary_country':'NGA', 'opp_deadline':'2099-01-01',
                            'project_notes':'PRIVATE_PROJECT', 'preset': {'primary_country':country, 'opp_deadline':deadline,
                            'opp_stage':stage, 'opp_issuer':'Road Authority', 'source_ref':'wb:'+(ref or id)}}))
    add('OPEN'); add('TODAY', deadline='2026-12-07', category='GO'); add('PAST', deadline='2026-12-06')
    add('AWARD', stage='awarded', deadline=None, ref='SAME', day=7)
    add('OLD_TENDER', ref='SAME', day=6)
    add('ANNOUNCED', country='KEN', stage='announced', deadline=None, category='CS')
    add('INVALID_DATE', country='KEN', deadline='invalid')
    add('PRIVATE', source=private); add('RSS', source=rss); add('WRONG_HOST', source=fake)
    add('UNSAFE', url='https://example.org/private')
    session.commit()
    auth.create_user(session,'staff-procurement','test-password-1',role='admin'); session.commit()
    client=TestClient(create_app(),headers={'X-QS':'1'}); client.post('/api/auth/login',json={'username':'staff-procurement','password':'test-password-1'})
    return client


def test_public_procurement_projection_and_current_status(client):
    data = client.get('/api/member/procurement').json()
    assert data['indexed_count'] == 7 and data['total'] == 5
    items = {item['reference']: item for item in data['items']}
    assert set(items) == {'TODAY','OPEN','ANNOUNCED','INVALID_DATE','PRIVATE'}
    assert items['OPEN']['days_remaining'] == 3 and items['TODAY']['days_remaining'] == 0
    assert items['OPEN']['deadline_precision'] == 'date'
    assert items['INVALID_DATE']['deadline'] is None
    assert items['OPEN']['country'] == 'GHA'  # preset wins over model inference
    assert items['OPEN']['category'] == 'CW' and items['TODAY']['category'] == 'GO'
    assert data['as_of_date'] == '2026-12-07'
    response = client.get('/api/member/procurement?status=all')
    assert 'PRIVATE_BODY' not in response.text and 'PRIVATE_CONTENT' not in response.text and 'PRIVATE_PROJECT' not in response.text
    assert 'WRONG_HOST' not in response.text and 'UNSAFE' not in response.text
    assert 'OLD_TENDER' not in response.text
    assert response.headers['cache-control'] == 'no-store'
    assert TestClient(create_app()).get('/api/projects').status_code == 401
    assert TestClient(create_app()).get('/api/radar').status_code == 401


def test_filters_pagination_and_stage(client):
    assert client.get('/api/member/procurement?due_days=7').json()['total'] == 3
    assert client.get('/api/member/procurement?due_days=0').json()['total'] == 1
    assert client.get('/api/member/procurement?country=KEN').json()['total'] == 2
    assert client.get('/api/member/procurement?category=GO').json()['total'] == 1
    assert client.get('/api/member/procurement?q=Road%20Authority').json()['total'] == 5
    assert client.get('/api/member/procurement?q=missing').json()['total'] == 0
    assert client.get('/api/member/procurement?status=awarded').json()['total'] == 1
    closed = client.get('/api/member/procurement?status=closed').json()['items']
    assert len(closed) == 1 and closed[0]['days_remaining'] == -1
    first = client.get('/api/member/procurement?limit=1').json()['items']
    second = client.get('/api/member/procurement?limit=1&offset=1').json()['items']
    assert first[0]['reference'] == 'TODAY' and second[0]['reference'] == 'OPEN'
    for query in ('limit=101','offset=-1','offset=2001','due_days=-1','status=invalid','q='+'x'*101):
        assert client.get('/api/member/procurement?'+query).status_code == 422


def test_public_procurement_page_and_no_mock_inventory(session):
    client = TestClient(create_app())
    assert '/assets/procurement.js' in client.get('/procurement').text
    assert '/procurement' in client.get('/about').text and '国别指南' in client.get('/about').text
    assert client.get('/api/public/procurement').json()['indexed_count'] == 0
    assert client.get('/api/member/procurement').status_code == 401


def test_date_boundary_uses_beijing_day(monkeypatch):
    monkeypatch.setattr(public, 'utcnow', lambda: datetime(2026,12,6,16,30))
    assert public.procurement_today() == date(2026,12,7)
