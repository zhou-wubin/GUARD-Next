CREATE TABLE de_entities (
	id VARCHAR(36) NOT NULL,
	kind VARCHAR(24) NOT NULL,
	business_code VARCHAR(64) NOT NULL,
	name VARCHAR(300) NOT NULL,
	published BOOLEAN DEFAULT 0 NOT NULL,
	created_at DATETIME NOT NULL,
	updated_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	CHECK (kind IN ('country','organization','industry','park','infrastructure','investment','procurement','regulation','risk','provider','academy','indicator')),
	UNIQUE (business_code)
);
CREATE TABLE de_migrations (
	version INTEGER NOT NULL,
	digest VARCHAR(64) NOT NULL,
	applied_at DATETIME NOT NULL,
	PRIMARY KEY (version)
);
CREATE TABLE de_source_snapshots (
	id VARCHAR(36) NOT NULL,
	source_url TEXT NOT NULL,
	sha256 VARCHAR(64) NOT NULL,
	storage_uri TEXT NOT NULL,
	rights_status VARCHAR(24) NOT NULL,
	fetched_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (source_url, sha256)
);
CREATE TABLE de_aliases (
	id VARCHAR(36) NOT NULL,
	entity_id VARCHAR(36) NOT NULL,
	name VARCHAR(300) NOT NULL,
	language VARCHAR(12) NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (entity_id, name, language),
	FOREIGN KEY(entity_id) REFERENCES de_entities (id)
);
CREATE INDEX ix_de_aliases_entity_id ON de_aliases (entity_id);
CREATE TABLE de_countries (
	id VARCHAR(36) NOT NULL,
	iso3 VARCHAR(3) NOT NULL,
	capital VARCHAR(150),
	currency VARCHAR(3),
	PRIMARY KEY (id),
	CHECK (length(iso3) = 3),
	FOREIGN KEY(id) REFERENCES de_entities (id),
	UNIQUE (iso3)
);
CREATE TABLE de_field_claims (
	id VARCHAR(36) NOT NULL,
	entity_id VARCHAR(36) NOT NULL,
	snapshot_id VARCHAR(36) NOT NULL,
	field_name VARCHAR(100) NOT NULL,
	original_value TEXT NOT NULL,
	normalized_value JSON,
	locator TEXT,
	effective_from DATE,
	effective_to DATE,
	observed_at DATETIME NOT NULL,
	review_status VARCHAR(20) NOT NULL,
	reviewer VARCHAR(100),
	reviewed_at DATETIME,
	PRIMARY KEY (id),
	CHECK (review_status IN ('pending','accepted','rejected','conflict')),
	CHECK (effective_to IS NULL OR effective_from IS NULL OR effective_to >= effective_from),
	FOREIGN KEY(entity_id) REFERENCES de_entities (id),
	FOREIGN KEY(snapshot_id) REFERENCES de_source_snapshots (id)
);
CREATE INDEX ix_de_claim_entity_field ON de_field_claims (entity_id, field_name);
CREATE INDEX ix_de_claim_queue ON de_field_claims (review_status, observed_at);
CREATE INDEX ix_de_field_claims_entity_id ON de_field_claims (entity_id);
CREATE INDEX ix_de_field_claims_snapshot_id ON de_field_claims (snapshot_id);
CREATE UNIQUE INDEX uq_de_claim_observation ON de_field_claims (entity_id, snapshot_id, field_name);
CREATE UNIQUE INDEX uq_de_fact_current ON de_field_claims (entity_id, field_name) WHERE review_status = 'accepted';
CREATE TABLE de_industries (
	id VARCHAR(36) NOT NULL,
	parent_id VARCHAR(36),
	taxonomy VARCHAR(40) NOT NULL,
	taxonomy_version VARCHAR(40) NOT NULL,
	code VARCHAR(50) NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (taxonomy, taxonomy_version, code),
	FOREIGN KEY(id) REFERENCES de_entities (id),
	FOREIGN KEY(parent_id) REFERENCES de_industries (id)
);
CREATE INDEX ix_de_industries_parent_id ON de_industries (parent_id);
CREATE TABLE de_snapshot_payloads (
	snapshot_id VARCHAR(36) NOT NULL,
	payload TEXT NOT NULL,
	PRIMARY KEY (snapshot_id),
	FOREIGN KEY(snapshot_id) REFERENCES de_source_snapshots (id)
);
CREATE TABLE de_academy_events (
	id VARCHAR(36) NOT NULL,
	country_id VARCHAR(36),
	starts_on DATE,
	ends_on DATE,
	organizer VARCHAR(200),
	PRIMARY KEY (id),
	CHECK (ends_on IS NULL OR (starts_on IS NOT NULL AND starts_on<=ends_on)),
	FOREIGN KEY(id) REFERENCES de_entities (id),
	FOREIGN KEY(country_id) REFERENCES de_countries (id)
);
CREATE INDEX ix_de_academy_events_country_id ON de_academy_events (country_id);
CREATE TABLE de_economic_indicators (
	id VARCHAR(36) NOT NULL,
	country_id VARCHAR(36) NOT NULL,
	series VARCHAR(100) NOT NULL,
	period VARCHAR(32) NOT NULL,
	unit VARCHAR(60) NOT NULL,
	value NUMERIC(30, 8),
	PRIMARY KEY (id),
	UNIQUE (country_id, series, period, unit),
	FOREIGN KEY(id) REFERENCES de_entities (id),
	FOREIGN KEY(country_id) REFERENCES de_countries (id)
);
CREATE INDEX ix_de_economic_indicators_country_id ON de_economic_indicators (country_id);
CREATE TABLE de_organizations (
	id VARCHAR(36) NOT NULL,
	country_id VARCHAR(36),
	registration_number VARCHAR(100),
	website TEXT,
	organization_type VARCHAR(40),
	PRIMARY KEY (id),
	UNIQUE (country_id, registration_number),
	FOREIGN KEY(id) REFERENCES de_entities (id),
	FOREIGN KEY(country_id) REFERENCES de_countries (id)
);
CREATE INDEX ix_de_organizations_country_id ON de_organizations (country_id);
CREATE TABLE de_regulations (
	id VARCHAR(36) NOT NULL,
	country_id VARCHAR(36) NOT NULL,
	document_code VARCHAR(160),
	version VARCHAR(80),
	effective_from DATE,
	effective_to DATE,
	PRIMARY KEY (id),
	CHECK (effective_to IS NULL OR effective_from IS NULL OR effective_from<=effective_to),
	FOREIGN KEY(id) REFERENCES de_entities (id),
	FOREIGN KEY(country_id) REFERENCES de_countries (id)
);
CREATE INDEX ix_de_regulations_country_id ON de_regulations (country_id);
CREATE TABLE de_review_log (
	id VARCHAR(36) NOT NULL,
	claim_id VARCHAR(36) NOT NULL,
	actor VARCHAR(150) NOT NULL,
	result VARCHAR(20) NOT NULL,
	reason TEXT NOT NULL,
	reviewed_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(claim_id) REFERENCES de_field_claims (id)
);
CREATE INDEX ix_de_review_log_claim_id ON de_review_log (claim_id);
CREATE TABLE de_risk_events (
	id VARCHAR(36) NOT NULL,
	country_id VARCHAR(36),
	legacy_event_id INTEGER,
	occurred_on DATE,
	category VARCHAR(80),
	PRIMARY KEY (id),
	FOREIGN KEY(id) REFERENCES de_entities (id),
	FOREIGN KEY(country_id) REFERENCES de_countries (id),
	UNIQUE (legacy_event_id)
);
CREATE INDEX ix_de_risk_events_country_id ON de_risk_events (country_id);
CREATE TABLE de_industrial_parks (
	id VARCHAR(36) NOT NULL,
	country_id VARCHAR(36) NOT NULL,
	operator_id VARCHAR(36),
	park_type VARCHAR(40),
	status VARCHAR(30),
	area_ha NUMERIC(18, 4),
	latitude NUMERIC(9, 6),
	longitude NUMERIC(9, 6),
	coordinate_accuracy VARCHAR(30),
	PRIMARY KEY (id),
	CHECK ((latitude IS NULL AND longitude IS NULL) OR (latitude IS NOT NULL AND longitude IS NOT NULL AND latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180)),
	CHECK (area_ha IS NULL OR area_ha >= 0),
	FOREIGN KEY(id) REFERENCES de_entities (id),
	FOREIGN KEY(country_id) REFERENCES de_countries (id),
	FOREIGN KEY(operator_id) REFERENCES de_organizations (id)
);
CREATE INDEX ix_de_industrial_parks_country_id ON de_industrial_parks (country_id);
CREATE INDEX ix_de_industrial_parks_operator_id ON de_industrial_parks (operator_id);
CREATE TABLE de_infrastructure (
	id VARCHAR(36) NOT NULL,
	country_id VARCHAR(36) NOT NULL,
	operator_id VARCHAR(36),
	facility_type VARCHAR(40) NOT NULL,
	latitude NUMERIC(9, 6),
	longitude NUMERIC(9, 6),
	coordinate_accuracy VARCHAR(30),
	PRIMARY KEY (id),
	CHECK ((latitude IS NULL AND longitude IS NULL) OR (latitude IS NOT NULL AND longitude IS NOT NULL AND latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180)),
	FOREIGN KEY(id) REFERENCES de_entities (id),
	FOREIGN KEY(country_id) REFERENCES de_countries (id),
	FOREIGN KEY(operator_id) REFERENCES de_organizations (id)
);
CREATE INDEX ix_de_infrastructure_country_id ON de_infrastructure (country_id);
CREATE INDEX ix_de_infrastructure_operator_id ON de_infrastructure (operator_id);
CREATE TABLE de_investment_projects (
	id VARCHAR(36) NOT NULL,
	country_id VARCHAR(36) NOT NULL,
	sponsor_id VARCHAR(36),
	stage VARCHAR(60),
	capital NUMERIC(24, 4),
	currency VARCHAR(3),
	PRIMARY KEY (id),
	CHECK (capital IS NULL OR (capital >= 0 AND currency IS NOT NULL AND length(currency)=3)),
	FOREIGN KEY(id) REFERENCES de_entities (id),
	FOREIGN KEY(country_id) REFERENCES de_countries (id),
	FOREIGN KEY(sponsor_id) REFERENCES de_organizations (id)
);
CREATE INDEX ix_de_investment_projects_country_id ON de_investment_projects (country_id);
CREATE INDEX ix_de_investment_projects_sponsor_id ON de_investment_projects (sponsor_id);
CREATE TABLE de_procurements (
	id VARCHAR(36) NOT NULL,
	country_id VARCHAR(36) NOT NULL,
	buyer_id VARCHAR(36),
	source_system VARCHAR(40) NOT NULL,
	reference VARCHAR(240) NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (source_system, reference),
	FOREIGN KEY(id) REFERENCES de_entities (id),
	FOREIGN KEY(country_id) REFERENCES de_countries (id),
	FOREIGN KEY(buyer_id) REFERENCES de_organizations (id)
);
CREATE INDEX ix_de_procurements_buyer_id ON de_procurements (buyer_id);
CREATE INDEX ix_de_procurements_country_id ON de_procurements (country_id);
CREATE TABLE de_service_providers (
	id VARCHAR(36) NOT NULL,
	organization_id VARCHAR(36) NOT NULL,
	country_id VARCHAR(36),
	specialty VARCHAR(120) NOT NULL,
	qualifications JSON,
	PRIMARY KEY (id),
	FOREIGN KEY(id) REFERENCES de_entities (id),
	FOREIGN KEY(organization_id) REFERENCES de_organizations (id),
	FOREIGN KEY(country_id) REFERENCES de_countries (id)
);
CREATE INDEX ix_de_service_providers_country_id ON de_service_providers (country_id);
CREATE INDEX ix_de_service_providers_organization_id ON de_service_providers (organization_id);
CREATE TABLE de_notice_versions (
	id VARCHAR(36) NOT NULL,
	procurement_id VARCHAR(36) NOT NULL,
	snapshot_id VARCHAR(36) NOT NULL,
	article_id INTEGER,
	stage VARCHAR(32),
	deadline DATE,
	recorded_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (procurement_id, snapshot_id),
	FOREIGN KEY(procurement_id) REFERENCES de_procurements (id),
	FOREIGN KEY(snapshot_id) REFERENCES de_source_snapshots (id)
);
CREATE INDEX ix_de_notice_versions_procurement_id ON de_notice_versions (procurement_id);
CREATE INDEX ix_de_notice_versions_snapshot_id ON de_notice_versions (snapshot_id);
CREATE TABLE de_park_industries (
	park_id VARCHAR(36) NOT NULL,
	industry_id VARCHAR(36) NOT NULL,
	PRIMARY KEY (park_id, industry_id),
	FOREIGN KEY(park_id) REFERENCES de_industrial_parks (id),
	FOREIGN KEY(industry_id) REFERENCES de_industries (id)
);
CREATE TABLE de_park_infrastructure (
	park_id VARCHAR(36) NOT NULL,
	facility_id VARCHAR(36) NOT NULL,
	straight_line_km NUMERIC(12, 3),
	PRIMARY KEY (park_id, facility_id),
	CHECK (straight_line_km IS NULL OR straight_line_km >= 0),
	FOREIGN KEY(park_id) REFERENCES de_industrial_parks (id),
	FOREIGN KEY(facility_id) REFERENCES de_infrastructure (id)
);
CREATE TRIGGER de_source_snapshots_no_update BEFORE UPDATE ON de_source_snapshots BEGIN SELECT RAISE(ABORT,'immutable evidence'); END;
CREATE TRIGGER de_source_snapshots_no_delete BEFORE DELETE ON de_source_snapshots BEGIN SELECT RAISE(ABORT,'immutable evidence'); END;
CREATE TRIGGER de_snapshot_payloads_no_update BEFORE UPDATE ON de_snapshot_payloads BEGIN SELECT RAISE(ABORT,'immutable evidence'); END;
CREATE TRIGGER de_snapshot_payloads_no_delete BEFORE DELETE ON de_snapshot_payloads BEGIN SELECT RAISE(ABORT,'immutable evidence'); END;
CREATE TRIGGER de_review_log_no_update BEFORE UPDATE ON de_review_log BEGIN SELECT RAISE(ABORT,'immutable evidence'); END;
CREATE TRIGGER de_review_log_no_delete BEFORE DELETE ON de_review_log BEGIN SELECT RAISE(ABORT,'immutable evidence'); END;
CREATE TRIGGER de_notice_versions_no_update BEFORE UPDATE ON de_notice_versions BEGIN SELECT RAISE(ABORT,'immutable evidence'); END;
CREATE TRIGGER de_notice_versions_no_delete BEFORE DELETE ON de_notice_versions BEGIN SELECT RAISE(ABORT,'immutable evidence'); END;
CREATE TRIGGER de_migrations_no_update BEFORE UPDATE ON de_migrations BEGIN SELECT RAISE(ABORT,'immutable evidence'); END;
CREATE TRIGGER de_migrations_no_delete BEFORE DELETE ON de_migrations BEGIN SELECT RAISE(ABORT,'immutable evidence'); END;

CREATE TRIGGER de_identity_lock BEFORE UPDATE OF id,kind,business_code ON de_entities BEGIN SELECT RAISE(ABORT,'immutable identity'); END;
CREATE TRIGGER de_claim_lock BEFORE UPDATE ON de_field_claims
WHEN OLD.review_status IN ('accepted','rejected') OR NEW.review_status NOT IN ('accepted','rejected')
OR NEW.id IS NOT OLD.id OR NEW.original_value IS NOT OLD.original_value OR NEW.normalized_value IS NOT OLD.normalized_value
OR NEW.snapshot_id IS NOT OLD.snapshot_id OR NEW.entity_id IS NOT OLD.entity_id OR NEW.field_name IS NOT OLD.field_name
OR NEW.locator IS NOT OLD.locator OR NEW.observed_at IS NOT OLD.observed_at OR NEW.effective_from IS NOT OLD.effective_from OR NEW.effective_to IS NOT OLD.effective_to
BEGIN SELECT RAISE(ABORT,'immutable evidence'); END;
CREATE TRIGGER de_reject_unknown BEFORE UPDATE OF review_status ON de_field_claims
WHEN NEW.review_status='accepted' AND (NEW.normalized_value IS NULL OR
(NEW.field_name='status' AND NEW.normalized_value IN ('"conflicting"','"unverified"')))
BEGIN SELECT RAISE(ABORT,'unresolved value'); END;
CREATE TRIGGER de_claim_keep BEFORE DELETE ON de_field_claims BEGIN SELECT RAISE(ABORT,'immutable evidence'); END;
CREATE VIEW de_verified_facts AS
SELECT e.business_code,e.kind,e.name,c.entity_id,c.field_name,c.normalized_value,c.locator,c.reviewed_at,c.reviewer,s.sha256,s.id AS snapshot_id
FROM de_field_claims c JOIN de_entities e ON e.id=c.entity_id JOIN de_source_snapshots s ON s.id=c.snapshot_id
WHERE c.review_status='accepted';
CREATE VIEW de_domain_summary AS
SELECT e.kind,count(distinct e.id) AS entities,count(c.id) AS claims,
sum(CASE WHEN c.review_status='accepted' THEN 1 ELSE 0 END) AS accepted,
sum(CASE WHEN c.review_status IN ('pending','conflict') THEN 1 ELSE 0 END) AS outstanding
FROM de_entities e LEFT JOIN de_field_claims c ON e.id=c.entity_id GROUP BY e.kind;
