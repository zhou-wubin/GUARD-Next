# GUARD Data Engine V1.0 — approved V3.4 baseline

## Boundaries
Retain existing sources, articles, events, knowledge documents, decisions and audit logs. Do not drop or rewrite production tables. Public investment opportunities are distinct from private customer projects. Public records require explicit publication approval; tenant records require organization-scoped authorization on every query.

## Data domains
countries (ISO alpha-3), organizations (legal identity and aliases), industries (versioned taxonomy), industrial_parks (stable ID, country, operator, coordinates and accuracy, lifecycle), infrastructure (type, coordinates, operator), investment_projects (sponsor, stage, capital requirements), procurements (buyer, external reference, jurisdiction), regulations (effective dates and versions), risk_events (existing events with entity links), service_providers (organization, coverage, qualifications), academy_events (sessions and registration), economic_indicators (series, observation period, unit, source).
Park children: park_industries, park_tenants, park_costs (currency, unit, effective date), park_incentives, park_infrastructure. Procurement children: lots, notices, notice_versions, awards. Do not conflate procurement notices with investment projects or customer projects.
Use stable identifiers, foreign keys, uniqueness constraints, nullable unknown values, UTC timestamps, explicit currency and units. Coordinates WGS84, validated ranges; distinguish approximate location from surveyed coordinates. Straight-line distance is not travel distance.

## Evidence and governance
Every material published fact should have source, original value, normalized value, document locator, observation/effective date, extraction time, review status and revision history. Conflicting claims remain visible to reviewers. AI suggestions never silently overwrite verified facts. Separate internal provenance from public attribution according to source rights; do not misrepresent provenance. No fabricated missing values.
Pipeline: ingest -> immutable source snapshot -> schema-validated extraction -> normalization -> entity resolution -> review -> publish -> change detection. Idempotent imports and retryable jobs; log model and prompt version.

## Implementation sequence
1. Inspect deployed schema and backup/restore; introduce versioned migrations and data dictionary.
2. Add country, organization, industry, park and infrastructure entities; import verified pilot data for Ghana, then expand Africa.
3. Add investment and procurement lifecycle tables; preserve links to legacy articles/events.
4. Implement evidence review and field revision workflow in Console.
5. Add organization membership, tenant-scoped private projects and subscriptions; migrate existing private records only after ownership review.
6. Expose read APIs and connect public portal, Atlas, Radar, Projects, Workspace and Ask.
7. Rehearse PostgreSQL migration on a copy; enable PostGIS and optional vector search only after resource and compatibility checks. Keep SQLite compatibility for initial additive work where feasible.
8. Run integrity, authorization, migration, API and browser tests; deploy only after backup and rollback rehearsal.

## Acceptance
No orphan foreign keys, no cross-tenant access, no unapproved public data, repeat import creates no duplicate entities, all published material facts traceable, unknowns remain unknown, coordinate and unit validation, procurement revisions preserve history, existing endpoints remain compatible until explicit cutover.
See [catalog migration V1](CATALOG-MIGRATION-V1.md) for the implemented subset, source boundaries and recovery procedure.
