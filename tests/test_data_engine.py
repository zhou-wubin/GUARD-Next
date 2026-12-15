from sqlalchemy import create_engine, event, insert, select, inspect
from sqlalchemy.exc import IntegrityError
import pytest
from qianshao import data_engine as de

@pytest.fixture
def engine():
    e = create_engine("sqlite:///:memory:")
    @event.listens_for(e, "connect")
    def fk(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")
    de.create_catalog(e)
    yield e
    e.dispose()

def entity(conn, kind, code):
    return conn.execute(insert(de.entities).values(kind=kind, business_code=code, name=code)).inserted_primary_key[0]

def test_bootstrap_is_additive_and_idempotent(engine):
    with engine.begin() as c:
        c.exec_driver_sql("CREATE TABLE legacy_example (id INTEGER PRIMARY KEY)")
        c.exec_driver_sql("INSERT INTO legacy_example VALUES (1)")
    de.create_catalog(engine)
    assert set(de.metadata.tables) <= set(inspect(engine).get_table_names())
    with engine.connect() as c:
        assert c.exec_driver_sql("SELECT id FROM legacy_example").scalar_one() == 1

def test_catalog_and_evidence(engine):
    with engine.begin() as c:
        country = entity(c, "country", "GHA")
        c.execute(insert(de.countries).values(id=country, iso3="GHA"))
        park = entity(c, "park", "TEST-PARK")
        c.execute(insert(de.parks).values(id=park, country_id=country, latitude=5, longitude=0))
        snap = c.execute(insert(de.snapshots).values(source_url="https://example.invalid", sha256="a"*64, storage_uri="test://snapshot")).inserted_primary_key[0]
        c.execute(insert(de.claims).values(entity_id=park, snapshot_id=snap, field_name="area_ha", original_value="unknown"))
        assert c.execute(select(de.entities.c.published).where(de.entities.c.id==park)).scalar_one() is False
        assert c.execute(select(de.claims.c.review_status)).scalar_one() == "pending"

@pytest.mark.parametrize("lat,lon", [(91,0),(None,0),(0,181)])
def test_invalid_coordinates(engine, lat, lon):
    with pytest.raises(IntegrityError), engine.begin() as c:
        country = entity(c, "country", "GHA")
        c.execute(insert(de.countries).values(id=country, iso3="GHA"))
        park = entity(c, "park", "TEST-PARK")
        c.execute(insert(de.parks).values(id=park, country_id=country, latitude=lat, longitude=lon))

def test_orphan_rejected(engine):
    with pytest.raises(IntegrityError), engine.begin() as c:
        park = entity(c, "park", "TEST-PARK")
        c.execute(insert(de.parks).values(id=park, country_id="missing"))

def test_duplicate_business_code_rejected(engine):
    with pytest.raises(IntegrityError), engine.begin() as c:
        entity(c, "country", "GHA")
        entity(c, "country", "GHA")
