from fastapi.testclient import TestClient
from qianshao.api.app import create_app
from qianshao.api.parks import registry
from qianshao.services import auth


def test_public_pages_share_navigation_and_detail_route(session):
    c=TestClient(create_app())
    for path in ['/about','/parks','/parks/arise-ng-remo']:
        r=c.get(path)
        assert r.status_code==200
        assert '<!--GUARD_HEADER-->' not in r.text
        assert 'href="/parks">园区资源</a>' in r.text
    assert c.get('/api/projects').status_code==401


def test_filters_and_pagination_are_applied_before_totals(session):
    c=TestClient(create_app())
    rows=c.get('/api/public/parks',params={'country':'KE','operator_key':'arise','limit':2}).json()
    assert rows['total']==4 and len(rows['items'])==2
    assert all(p['country_iso2']=='KE' and p['operator']=='arise' for p in rows['items'])
    next_page=c.get('/api/public/parks',params={'country':'KE','operator_key':'arise','limit':2,'offset':2}).json()
    assert not {p['id'] for p in rows['items']} & {p['id'] for p in next_page['items']}
    assert c.get('/api/public/parks',params={'q':'无此园区xyz'}).json()['total']==0
    assert c.get('/api/public/parks',params={'limit':1000}).status_code==422
    assert c.get('/api/public/parks',params={'offset':-1}).status_code==422


def test_historical_candidates_are_opt_in_and_details_have_no_scores(session):
    c=TestClient(create_app())
    live=c.get('/api/public/parks').json()
    full=c.get('/api/public/parks?include_history=true').json()
    assert full['total']==170 and live['total']<170
    assert full['catalog_records']==170 and full['countries_with_records']==17
    assert len(full['countries'])==54 and not full['coverage_complete']
    p=c.get('/api/public/parks/arise-ng-remo').json()
    assert p['fit_score'] is None and set(p['commercial_terms'].values())=={None}
    assert p['standardized']['areas'][0]['value_ha'] is None
    assert not {'sources', 'source_ids', 'source_count', 'observations', 'notes'} & p.keys()
    assert c.get('/api/public/parks/missing-park').status_code==404
    assert 'data_access_notes' not in p and 'country_coverage' not in p
    assert c.get('/data/parks_public.json').status_code==404


def test_parent_child_relation_is_not_lost(session):
    c=TestClient(create_app())
    p=c.get('/api/public/parks/arise-ke-ciip').json()
    assert any('Dongo Kundu' in r['name'] for r in p['related'])
    data=registry()
    assert len({p['id'] for p in data['records']})==170


def test_client_accounts_can_use_public_directory_without_new_entitlements(session):
    auth.create_user(session,'parks-client','test-password-1',role='client');session.commit()
    c=TestClient(create_app(),headers={'X-QS':'1'})
    assert c.post('/api/auth/login',json={'username':'parks-client','password':'test-password-1'}).status_code==200
    assert c.get('/api/public/parks').status_code==200
    assert c.get('/api/public/parks/arise-ng-remo').status_code==200
    assert c.get('/api/projects').status_code==403


def test_all_public_records_exclude_raw_provenance(session):
    import json
    c = TestClient(create_app())
    forbidden = {'sources', 'source_ids', 'source_count', 'source_id', 'observations', 'notes', 'locator', 'url'}
    def check(value):
        if isinstance(value, dict):
            assert not forbidden.intersection(value)
            for child in value.values():
                check(child)
        elif isinstance(value, list):
            for child in value:
                check(child)
        elif isinstance(value, str):
            assert 'http://' not in value and 'https://' not in value
    check(c.get('/api/public/parks?include_history=true').json())
    for record in registry()['records']:
        result = c.get('/api/public/parks/' + record['id'])
        assert result.status_code == 200
        check(result.json())
    assert any(p['source_ids'] for p in registry()['records'])


def test_area_normalization_preserves_scope_and_withholds_conflicts():
    from qianshao.api.park_standardization import normalized_areas, standardized
    records = {p['id']: p for p in registry()['records']}
    assert {a['scope'] for a in normalized_areas(records['arise-ga-ikolo'])} == {'developed', 'green'}
    assert {a['scope'] for a in normalized_areas(records['arise-tg-pia'])} == {'total', 'phase'}
    assert normalized_areas(records['arise-ng-remo'])[0]['value_ha'] is None
    assert normalized_areas(records['guard-ng-ajaokuta-economic-city-ftz']) == []
    sample = {'id': 'test', 'observations': [{'field': 'area', 'unit': 'acre', 'value': 100, 'scope': 'Phase1'}]}
    assert normalized_areas(sample)[0]['value_ha'] == 40.4686
    assert normalized_areas(sample)[0]['scope'] == 'phase'
    assert standardized({'status_summary': 'NEPZA列非运营名录'})['status_code'] == 'non_operational'
    assert standardized({'reviewed_at': 'unknown'})['reviewed_at'] is None
