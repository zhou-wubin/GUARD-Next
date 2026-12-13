# GUARD V3.3 — product and design system

Status: proposed design baseline, not production acceptance. Reconcile with the deployed V3.2 source before integrating.

## Product architecture
Workspace (daily tasks and changes), Radar (discover opportunities), Projects (evaluate and execute), Atlas (country and regulatory knowledge), Ask (evidence-led research), Console (operations, restricted to staff). Public portal is a separate acquisition surface, not the authenticated workspace.

## Design rules
- Desktop: stable left navigation, contextual header, search and account controls; content uses a 12-column grid. Mobile: compact navigation, vertically stacked cards, scrollable tables only where needed.
- Neutral surfaces, restrained teal brand accent, semantic warning and error colors; light and dark themes. Typography hierarchy and tabular numbers; avoid decorative gradients, oversized KPI cards, and chart-heavy homepages.
- Shared components: searchable filter bar, saved views, dense data table, detail drawer, source and evidence links, status labels, empty/loading/error states, confirmation for consequential writes.
- Every metric states its scope and date. Distinguish verified evidence, inferred information, missing fields and demonstration data. Never invent counts or deadlines.
- Keyboard navigation, visible focus, semantic forms and contrast testing are release requirements.

## User journeys
| Module | Primary task | Default surface | Next action |
|---|---|---|---|
| Workspace | Decide what to do today | deadlines, changes, tasks | open opportunity/project |
| Radar | Find relevant business | search table, filters, saved searches | verify source, follow, evaluate |
| Projects | Move opportunity forward | stage-based list and detail | assign next action, record evidence |
| Atlas | Understand a market | country directory and topic guide | inspect current source, ask |
| Ask | Answer a decision question | chat and evidence panel | cite, save to project |
| Console | Maintain quality and reliability | collection jobs, failures, quality queue | retry/review with audit |

## Commercial boundaries
Public content is curated and explicitly published. Authenticated features must not expose private records to anonymous clients. Billing entitlements and organization/project authorization belong on the server; UI hiding is not security. Existing single-organization deployment is not a multi-tenant SaaS. Do not enable shared enterprise signups until isolation tests pass.

## Vertical slice: Ghana construction
Discover a procurement notice, verify original source and deadline, follow the opportunity, detect a revised notice, create a project, record qualification and next action. Measure time to first useful result, successful source verification, repeat visits, and actionable changes. Do not claim existing source coverage or customer traction without measurement.

## Delivery gates
1. Recover and compare deployed V3.2 source and schema.
2. Integrate in a separate branch; preserve existing API and DB semantics.
3. Run automated tests and responsive browser checks; test role boundaries.
4. Back up and verify restore before deployment; obtain health and smoke test results.
