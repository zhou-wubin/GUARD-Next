"""V3.4 additive catalog schema. No automatic production migration."""
from uuid import uuid4
from datetime import datetime, timezone
from sqlalchemy import (
    MetaData, Table, Column, String, Text, Integer, Numeric, Boolean,
    DateTime, Date, JSON, ForeignKey, UniqueConstraint, CheckConstraint,
    Index, false,
)

metadata = MetaData()
def uid():
    return str(uuid4())
def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)
def pk():
    return Column("id", String(36), primary_key=True, default=uid)
def ref(name, target, nullable=False):
    return Column(name, String(36), ForeignKey(target), nullable=nullable, index=True)

entities = Table("de_entities", metadata, pk(),
    Column("kind", String(24), nullable=False),
    Column("business_code", String(64), nullable=False, unique=True),
    Column("name", String(300), nullable=False),
    Column("published", Boolean, nullable=False, server_default=false()),
    Column("created_at", DateTime, nullable=False, default=now),
    Column("updated_at", DateTime, nullable=False, default=now, onupdate=now),
    CheckConstraint("kind IN ('country','organization','industry','park','infrastructure')"))
def entity_pk():
    return Column("id", String(36), ForeignKey("de_entities.id"), primary_key=True)

countries = Table("de_countries", metadata, entity_pk(),
    Column("iso3", String(3), nullable=False, unique=True),
    Column("capital", String(150)), Column("currency", String(3)),
    CheckConstraint("length(iso3) = 3"))
organizations = Table("de_organizations", metadata, entity_pk(),
    ref("country_id", "de_countries.id", True),
    Column("registration_number", String(100)), Column("website", Text),
    Column("organization_type", String(40)),
    UniqueConstraint("country_id", "registration_number"))
aliases = Table("de_aliases", metadata, pk(),
    ref("entity_id", "de_entities.id"), Column("name", String(300), nullable=False),
    Column("language", String(12), nullable=False, default="und"),
    UniqueConstraint("entity_id", "name", "language"))
industries = Table("de_industries", metadata, entity_pk(),
    ref("parent_id", "de_industries.id", True),
    Column("taxonomy", String(40), nullable=False),
    Column("taxonomy_version", String(40), nullable=False),
    Column("code", String(50), nullable=False),
    UniqueConstraint("taxonomy", "taxonomy_version", "code"))
def coordinates():
    return [
        Column("latitude", Numeric(9,6)), Column("longitude", Numeric(9,6)),
        Column("coordinate_accuracy", String(30)),
        CheckConstraint("(latitude IS NULL AND longitude IS NULL) OR "
                        "(latitude IS NOT NULL AND longitude IS NOT NULL AND "
                        "latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180)")
    ]
parks = Table("de_industrial_parks", metadata, entity_pk(),
    ref("country_id", "de_countries.id"),
    ref("operator_id", "de_organizations.id", True),
    Column("park_type", String(40)), Column("status", String(30)),
    Column("area_ha", Numeric(18,4)), *coordinates(),
    CheckConstraint("area_ha IS NULL OR area_ha >= 0"))
infrastructure = Table("de_infrastructure", metadata, entity_pk(),
    ref("country_id", "de_countries.id"),
    ref("operator_id", "de_organizations.id", True),
    Column("facility_type", String(40), nullable=False), *coordinates())
park_industries = Table("de_park_industries", metadata,
    Column("park_id", String(36), ForeignKey("de_industrial_parks.id"), primary_key=True),
    Column("industry_id", String(36), ForeignKey("de_industries.id"), primary_key=True))
park_facilities = Table("de_park_infrastructure", metadata,
    Column("park_id", String(36), ForeignKey("de_industrial_parks.id"), primary_key=True),
    Column("facility_id", String(36), ForeignKey("de_infrastructure.id"), primary_key=True),
    Column("straight_line_km", Numeric(12,3)),
    CheckConstraint("straight_line_km IS NULL OR straight_line_km >= 0"))
snapshots = Table("de_source_snapshots", metadata, pk(),
    Column("source_url", Text, nullable=False),
    Column("sha256", String(64), nullable=False),
    Column("storage_uri", Text, nullable=False),
    Column("rights_status", String(24), nullable=False, default="unknown"),
    Column("fetched_at", DateTime, nullable=False, default=now),
    UniqueConstraint("source_url", "sha256"))
claims = Table("de_field_claims", metadata, pk(),
    ref("entity_id", "de_entities.id"), ref("snapshot_id", "de_source_snapshots.id"),
    Column("field_name", String(100), nullable=False),
    Column("original_value", Text, nullable=False),
    Column("normalized_value", JSON),
    Column("locator", Text), Column("effective_from", Date), Column("effective_to", Date),
    Column("observed_at", DateTime, nullable=False, default=now),
    Column("review_status", String(20), nullable=False, default="pending"),
    Column("reviewer", String(100)), Column("reviewed_at", DateTime),
    CheckConstraint("review_status IN ('pending','accepted','rejected','conflict')"),
    CheckConstraint("effective_to IS NULL OR effective_from IS NULL OR effective_to >= effective_from"))
Index("ix_de_claim_entity_field", claims.c.entity_id, claims.c.field_name)

def create_catalog(engine):
    """Explicit additive bootstrap for disposable/staging databases; not a versioned migration."""
    metadata.create_all(engine)
