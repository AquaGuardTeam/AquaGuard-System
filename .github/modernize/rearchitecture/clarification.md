---
schema: clarification/v1
generated_at: "2026-11-30T11:48:53Z"
scope:
  - frontend
  - backend
  - generic
clarity_score: 0.96
rounds: 1
gaps:
  - id: visual.screenshots
    resolution: blocking
    note: "No screenshots, recording, or staging URL were provided."
  - id: nfr.sla
    resolution: default
    default_used: "match current production baseline; no regression"
blocking_gaps:
  - id: visual.screenshots
    note: "No visual references were supplied; preserve recognizable AquaGuard branding and use existing templates and styles as the baseline."
---

# Scenario Clarification

## Frontend

- **Target framework**: Jinja templates with TypeScript modules; no SPA framework
- **Component library**: Bootstrap 5.3.8
- **Screenshots**: None supplied (blocking gap)
- **Design system**: Keep AquaGuard branding and improve layout and visual hierarchy
- **Accessibility**: WCAG 2.1 AA
- **Browser targets**: Modern evergreen browsers, latest two major versions
- **Responsive strategy**: Support the kiosk display and mobile, tablet, and desktop admin layouts
- **i18n locales**: English only
- **State management**: Keep state local and lightweight; add no library unless needed
- **Routing**: Keep Flask/Jinja server-side routes

## Backend

- **Target framework**: Keep Python and Flask 3.1.2; assess Cloudflare Containers compatibility
- **API contract preservation**: Must preserve
- **Data migration strategy**: Assess Cloudflare D1 compatibility and migration/rollback options before committing to a database strategy
- **Auth framework**: Preserve Flask-Login sessions, roles, and device-token authentication
- **SLA targets**: Match current production baseline; no regression (default)

## Generic

- **Success definition**: All current user-facing, staff, kiosk, and ESP32/API workflows remain usable after deployment; the app, database, and frontend run in the agreed target architecture without losing existing data or access.
- **Out of scope**: Keep ESP32 firmware and hardware behavior unchanged; infer other exclusions from the project structure.
- **Existing test posture**: Existing tests must pass.
- **Additional constraints**: None beyond the decisions listed in this specification.

## Gaps & Defaults Applied

- `visual.screenshots`: blocking; no screenshots, recording, or staging URL were supplied.
- `nfr.sla`: defaulted to matching the current production baseline with no regression.

## Downstream Usage Notes

- Preserve the existing API, authentication, user roles, kiosk, and ESP32 workflows.
- Keep Python and Flask; validate Cloudflare hosting and database compatibility before production migration.
- Use existing screens and CSS as the visual baseline; do not claim screenshot-based parity without references.
- No historical data migration or database cutover strategy has been selected yet.
