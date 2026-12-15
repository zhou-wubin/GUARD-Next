# GUARD V3.4 visual refinement — development preview

Status: development branch; not deployed and not visually accepted.

The V3.3 release connected working functions but did not achieve the supplied
visual references. This iteration changes page composition, navigation scale,
typography, density, spacing and evidence reading rather than treating the
references as six labels for the same generic dashboard.

## Surfaces

- Shared application shell: narrow graphite module rail, quiet secondary
  navigation, compact breadcrumb header, light working canvas and restrained
  green actions. Existing light/dark preference remains available.
- Radar: small scoped metrics, tabbed database views, two-level filter toolbar,
  dense results and a persistent evidence inspector on large screens; smaller
  screens retain the modal evidence drawer. Evidence requests ignore stale
  responses. Opportunity conversion pre-fills an analyst's new project form.
- Projects: violet-gray workspace, white records and clearly separated status
  columns. Private customer projects retain their existing six detail panels.
- Workspace: calmer metrics, focused task and impact columns, and a deadline
  column populated by the existing authenticated Radar deadline endpoint.
- Atlas: dark research surface and a 54-country matrix using the existing API's
  risk/ opportunity counts and heat classes. It is a matrix, not a geographic map
  or investment rating. Missing coverage is not represented as safety.
- Ask: document-oriented conversation, visible citations and separate source
  reading panel; the shared application navigation remains available.
- Console: light operational surface, pipeline entry points and a collection
  output chart based on recorded task counts, with its numeric source table.

## Preview and checks

`scripts/build_design_preview.py` creates self-contained offline previews from
the actual ES modules and styles. All fixture records are synthetic and visibly
marked. No production endpoint, credentials or production data are used. Writes
are rejected in the preview; a synthetic Ask response demonstrates citations.

`node --experimental-vm-modules scripts/check_design_render.mjs` exercises the
six actual view renderers with those fixtures, including inline evidence, HTML
escaping of an untrusted title, all 54 matrix entries, Ask evidence and the
Console chart. Module syntax checks and Python compilation passed.

These checks do not establish rendered visual quality. Local HTTP binding was
blocked by the environment; browser control also rejected local file URLs.
Desktop, mobile, keyboard, scroll, contrast and real browser interaction review
remain pending. The prior production-origin navigation denial remains in force.
Do not label this work visually accepted or deploy it as such without that review.

No changes to billing, organization isolation, source credentials or account
entitlements are included.
