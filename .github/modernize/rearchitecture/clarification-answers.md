---
schema: clarification-answers/v1
status: submitted
generated_at: "2026-11-30T11:48:17.248Z"
scope: [frontend, backend, generic]
questions_file: clarification-questions.json
---

# Rearchitecture Clarification Answers

## 🖥️ Frontend

- **F1** Which frontend approach should the TypeScript conversion use?
  - answer: Jinja templates + TypeScript modules (no SPA framework)
  - source: user
- **F2** Which component library or styling approach should the frontend use?
  - answer: Bootstrap 5.3.8
  - source: user
- **F3** Please provide screenshots, a screen recording, or a staging URL for the dashboard, kiosk, login, and maintenance views you want improved. If none are available, say so and describe any important visual details to retain.
  - answer: _none_
  - source: skipped (required, no default — blocking gap)
- **F4** What should guide the refreshed visual design?
  - answer: Keep AquaGuard branding and improve the layout/visual hierarchy
  - source: user
- **F5** Which accessibility standard should the refreshed frontend target?
  - answer: WCAG 2.1 AA
  - source: user
- **F6** Which browsers should the frontend support?
  - answer: Modern evergreen browsers (latest two versions)
  - source: user
- **F7** How should the dashboard, admin, and kiosk layouts adapt across screen sizes?
  - answer: Support kiosk display and mobile/tablet/desktop admin layouts
  - source: user
- **F8** Which interface languages are in scope?
  - answer: English only
  - source: user
- **F9** What client-side state approach do you prefer?
  - answer: Keep state local and lightweight; no state library unless needed
  - source: user
- **F10** Should page navigation continue to use Flask/Jinja routes, or should the frontend add client-side routing?
  - answer: Keep Flask/Jinja server-side routes
  - source: user

## ⚙️ Backend

- **B1** Which Python backend runtime should remain in the target architecture? Cloudflare hosting must be confirmed against the chosen runtime's actual Flask and dependency compatibility before deployment.
  - answer: Keep Python + Flask 3.1.2; assess Cloudflare Containers compatibility
  - source: user
- **B2** How should existing API routes, payloads, response codes, device authentication, and kiosk/admin access behave during the migration?
  - answer: must preserve
  - source: user
- **B3** Which Cloudflare database and migration approach should be investigated for the existing MySQL/SQLite data? Cloudflare D1 is SQLite-compatible; schema/ORM compatibility and a tested export/import/rollback plan need to be verified before moving production data.
  - answer: TBD / assess in research phase
  - source: user
- **B4** How should existing staff login, role permissions, and device-token authentication be handled?
  - answer: Preserve Flask-Login sessions, roles, and device-token authentication
  - source: user
- **B5** Are there latency, availability, throughput, or recovery targets the deployment must meet?
  - answer: match current production baseline; no regression
  - source: default applied

## 📋 General

- **G1** What outcome will count as success for this modernization?
  - answer: All current user-facing, staff, kiosk, and ESP32/API workflows remain usable after deployment; the app, database, and frontend run in the agreed target architecture without losing existing data or access.
  - source: user
- **G2** Which areas should be left unchanged? Select all that apply, or add another boundary.
  - answer: ESP32 firmware and hardware behavior; no explicit exclusions; agent will infer from project structure
  - source: user
- **G3** How should the existing pytest suite be treated during the migration?
  - answer: must pass
  - source: user
- **G5** Add any other requirements, deployment constraints, exclusions, or details not covered above.
  - answer: None beyond the decisions listed in this specification.
  - source: user
