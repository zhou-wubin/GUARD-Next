# GUARD V3.3 release

Released: 2026-12-13 20:01 Asia/Shanghai.
Application commit: 89a21b5bfc2d506e53a433412b6456fbc9c9a1ca.
Deployment runner: scripts/deploy_v33.py (added in 7cc6e7d612773095c1a48ff38999f09ad515ec75).

## Delivered

- Radar: literal, case-insensitive server search; compact table, card alternative, evidence drawer, filters and pagination. Customer procurement table preserves private follow-ups and the existing V3.2 routes.
- Projects: private customer projects have a stage board and six detail panels; staff projects have a status board and list alternative. Existing permissions and editing endpoints remain in use.
- Workspace: customer overview includes only the current account's incomplete actions, ordered by planned date; staff home opens the task workspace with three working columns.
- Atlas: country research directory alongside the existing country detail.
- Ask: separate evidence pane alongside the conversation, retaining original citations and source links.
- Console: measured collection status, quality review, publication and audit entry points.
- Shared theme control and responsive layouts. Existing four customer navigation groups and personal tools are preserved.

## Validation

- Server regression suite: 214 passed, 2 skipped, 1 warning (87.48 seconds).
- All changed JavaScript modules passed Node syntax checks; changed Python files compiled.
- 180 source files in the isolated candidate matched the pinned application commit.
- Consistent SQLite backup and restored-copy integrity checks passed; original source backup retained.
- 19 runtime files updated. No database migration, account entitlement change, firewall change or Nginx change.
- Application health passed. /about, /member, v33.css and v33-theme.js returned 200. Anonymous requests to customer overview, Radar and admin overview returned 401.
- guard-web, guard-worker and nginx were active after deployment.

## Remaining verification

Browser navigation to the production origin was denied by the browser authorization gate. Browser visual, keyboard and responsive interaction checks are therefore not recorded as passed. Automatic tests and local server smoke checks do not substitute for that visual review.

This release improves existing working surfaces. It does not introduce payment processing, multi-organization sharing, new collection-source guarantees, or a new trained model. Existing product entitlements, private ownership boundaries and evidence limitations still apply.

## Future upgrades

Use the deployed release as the baseline. Do not deploy the earlier product/radar-search-v33 branch as a complete package; it descends from the old main branch and omits the customer/entitlement/park functionality. The guarded upgrade scripts apply to a release copy and deliberately reject unexpected anchors. They are not idempotent and should not be rerun on an already upgraded tree.
