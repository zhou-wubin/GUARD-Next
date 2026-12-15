import json
import sqlite3
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from qianshao import data_engine, db
from qianshao.api.app import create_app
from qianshao.catalog_migrate import legacy_hash, migrate
from qianshao.catalog_pipeline import DATA, digest, sync_worker
from qianshao.services import auth


@pytest.fixture
def conn():
    with db.engine.connect() as connection:
        yield connection.connection.driver_connection


def test_additive_and_repeatable(conn):
    before = legacy_hash(conn)
    data = migrate(conn)
    assert data['domains']['country']==54 and data['domains']['park']==170
    assert data['review']['conflict']>0
    assert set(data_engine.metadata.tables)<=set(inspect(db.engine).get_table_names())
    for name,t in data_engine.metadata.tables.items():
        assert [x[1] for x in conn.execute('pragma table_info('+name+')')]==list(t.columns.keys())
    assert legacy_hash(conn)==before
    changes = conn.total_changes
    assert migrate(conn)==data and changes==conn.total_changes
    assert not conn.execute('select 1 from de_entities where published').fetchone()
    assert all(digest(raw)==sha for raw,sha in conn.execute(
        'select p.payload,s.sha256 from de_snapshot_payloads p join de_source_snapshots s on p.snapshot_id=s.id'))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE de_snapshot_payloads SET payload='tamper'")
    conn.rollback()
    conn.execute("drop view de_verified_facts")
    with pytest.raises(ValueError,match='drift'):
        migrate(conn)


def test_failure_rolls_back_schema_and_data(conn):
    data=json.loads((DATA/'parks_public.json').read_text())
    data['records'].append(deepcopy(data['records'][0]))
    before=legacy_hash(conn)
    with pytest.raises(ValueError,match='duplicate'):
        migrate(conn,data)
    assert legacy_hash(conn)==before
    assert not conn.execute("select 1 from sqlite_master where name glob 'de_*'").fetchone()
    conn.execute("create table de_entities (id int)")
    with pytest.raises(ValueError,match='unversioned'):
        migrate(conn)


def test_evidence_permissions_change_detection_and_review(conn,session):
    for role in ['operator','analyst','client']:
        auth.create_user(session,role,'test-password-1',role=role)
    session.commit()
    app=create_app()
    def client(role):
        c=TestClient(app,headers={'X-QS':'1'})
        assert c.post('/api/auth/login',json={'username':role,'password':'test-password-1'}).is_success
        return c
    path='/api/admin/catalog'
    op=client('operator')
    assert op.get(path).status_code==503
    assert TestClient(app).get(path).status_code==401
    migrate(conn)
    assert len(op.get(path).json()['domains'])==12
    unknown=next(x for x in op.get(path+'?status=pending&q=guard-za-vaal-sez').json()['items'] if x['field_name']=='status')
    unknown_url=path+'/'+unknown['id']
    evidence=op.get(unknown_url).json()
    assert not evidence['can_accept']
    assert op.post(unknown_url+'/review',json=dict(accept=True,reason='测试核验',sha256=evidence['sha256'])).status_code==409
    items=op.get(path+'?kind=park&status=pending&q=arise-gh-tiip').json()['items']
    row=next(x for x in items if x['field_name']=='area_ha')
    url=path+'/'+row['id']
    detail=op.get(url).json()
    assert detail['sources'] and detail['reviews'][0]['result']=='pending' and 'payload' not in detail
    body=dict(accept=True,reason='测试核验',sha256=detail['sha256'])
    for role in ['client','analyst']:
        c=client(role)
        assert c.get(path).status_code==403 and c.get(url).status_code==403
        assert c.post(url+'/review',json=body).status_code==403
    assert op.post(url+'/review',json=body|{'sha256':'a'*64}).status_code==409
    assert op.post(url+'/review',json=body).status_code==200
    assert op.post(url+'/review',json=body).status_code==409
    assert len(op.get(url).json()['reviews'])==2
    data=json.loads((DATA/'parks_public.json').read_text())
    park=next(p for p in data['records'] if p['id']=='arise-gh-tiip')
    park['observations'][0]['value']=99
    migrate(conn,data)
    conflict=op.get(path+'?status=conflict&q=arise-gh-tiip').json()['items'][0]
    assert conflict['business_code']==row['business_code']
    url2=path+'/'+conflict['id']
    body.update(sha256=op.get(url2).json()['sha256'])
    assert op.post(url2+'/review',json=body).status_code==409
    assert op.post(url2+'/review',json=body|{'accept':False}).status_code==200
    assert op.get(url).json()['verified']==83.5


def test_worker_preserves_procurement_versions_and_excludes_private_sources(conn,session):
    from qianshao.models import Article, Source
    s=Source(name='Test',kind='worldbank',url='https://search.worldbank.org/api/v2/procnotices',public_listing=False)
    session.add(s)
    session.flush()
    a=Article(source_id=s.id,title='test',relevant=True,url_hash='x'*40,
              url='https://projects.worldbank.org/en/projects-operations/procurement-detail/OP1',
              labels={'preset':{'primary_country':'GHA','source_ref':'wb:OP/01 A','opp_stage':'announced'}})
    session.add(a)
    session.commit()
    sync_worker(db.engine)
    assert 'procurement' not in migrate(conn)['domains']
    s.public_listing=True
    session.commit()
    sync_worker(db.engine)
    a.labels={'preset':dict(a.labels['preset'],opp_stage='tendering')}
    session.commit()
    sync_worker(db.engine)
    sync_worker(db.engine)
    assert conn.execute('select count(*) from de_procurements').fetchone()[0]==1
    assert conn.execute('select count(*) from de_notice_versions').fetchone()[0]==2

    other=Article(source_id=s.id,title='test other country',relevant=True,url_hash='y'*40,
                  url='https://projects.worldbank.org/en/projects-operations/procurement-detail/OP2',
                  labels={'preset':dict(a.labels['preset'],primary_country='KEN')})
    session.add(other)
    session.commit()
    sync_worker(db.engine)
    assert conn.execute('select count(*) from de_procurements').fetchone()[0]==2
