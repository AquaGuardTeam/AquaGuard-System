# AquaGuard Technical Documentation

This guide covers the application stack, local development, prototype data, deployment, staff accounts, and checks for contributors working on AquaGuard.

## Stack

- ESP32 kiosk firmware: maintained separately in the sibling AquaGuard Kiosk project
- Backend: Python Flask REST API, served with Gunicorn in a Cloudflare Container
- Hosting and routing: Cloudflare Workers, configured with Wrangler
- Production database: Cloudflare D1
- Local development database: SQLite
- Frontend: HTML, CSS, Bootstrap, and TypeScript

## Project layout

- `src/aquaguard/` contains the Flask application, HTTP adapters, domain logic, persistence adapter, and service classes.
- `src/frontend/` contains the TypeScript browser application and page controllers.
- `src/worker/` contains the Wrangler Worker and D1 gateway.
- `public/static/` contains assets served by Flask, including compiled frontend JavaScript.
- `migrations/` contains the SQL migrations shared by local SQLite and D1.
- `scripts/` contains command-line utilities, including staff-account management.
- `tests/` contains the Python tests.

## Local Flask development

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python run.py
```

Set a unique `SECRET_KEY` and provision the initial super administrator with `SUPER_ADMIN_USERNAME` and `SUPER_ADMIN_PASSWORD` in the private local `.env` file. Do not commit `.env`. The local app uses SQLite and applies numbered SQL migrations from `migrations/` on startup.

### Prototype mode

The kiosk is hosted by the ESP32 at `http://<esp32-ip>/kiosk/` on the same Wi-Fi network. Its firmware and LittleFS upload guide are maintained in the separate sibling AquaGuard Kiosk project, outside this dashboard repository.

For local interface demonstrations, set `PROTOTYPE_MODE=true` and `SIMULATE_SENSOR_READINGS=true` in `.env`. Prototype mode uses `PROTOTYPE_DATABASE_URL` (default `sqlite:///aquaguard-prototype.db`, stored under `instance/`) instead of `DATABASE_URL`, and seeds realistic sensor history, alerts, maintenance, dispensing, and valve records only in that isolated database. `PROTOTYPE_MODE` defaults to `false`; set it explicitly to `true` to enable demo records. Set `PROTOTYPE_MODE=false` to use the real database configured by `DATABASE_URL`; set `SIMULATE_SENSOR_READINGS=false` to stop the generated overlay. The Cloudflare Worker explicitly sets both flags to `false`; deployed containers use actual stored readings only.

### Frontend

Install the JavaScript dependencies and check/build the browser application with:

```powershell
npm ci
npm run typecheck
npm run build
```

## Cloudflare deployment

The deployed path is **Cloudflare Worker → Flask Container → D1 gateway → D1**. The Worker routes app requests to the Container; an outbound HTTP intercept lets Flask issue SQL through the Worker's D1 binding. Do not configure production `DATABASE_URL` or use a SQLite file for deployed persistence.

Prerequisites: a Cloudflare account with Workers Paid plan access for Containers, Node.js/npm, Wrangler, and Docker available to build the Container image.

1. Install dependencies and create a D1 database:

   ```powershell
   npm ci
   npx wrangler d1 create aquaguard
   ```

2. Copy the `database_id` from Wrangler's output into `wrangler.jsonc`, replacing `REPLACE_WITH_WRANGLER_D1_CREATE_ID`.
3. Apply the schema to the remote D1 database:

   ```powershell
   npx wrangler d1 migrations apply aquaguard --remote
   ```

   For an existing deployment, rerun this command to apply pending migrations before deploying code that depends on them. Offline ESP32 queue uploads require `0003_sensor_reading_source_id.sql`; dispensing analytics, kiosk maintenance mode, and alert resolution require `0004_operations_and_dispensing.sql`.

4. Set production secrets without putting credentials in source control:

   ```powershell
   npx wrangler secret put SECRET_KEY
   npx wrangler secret put DEVICE_API_TOKEN
   npx wrangler secret put SUPER_ADMIN_USERNAME
   npx wrangler secret put SUPER_ADMIN_PASSWORD
   ```

   Use newly generated values. `SESSION_COOKIE_SECURE=true` is set by the Worker for the Container. Set the non-secret `DISPENSE_FLOW_RATE_LPM` Wrangler variable to the pump's measured liters-per-minute value before showing volume or bottle-equivalent estimates; leave it at `0` until calibrated. `FILTER_SERVICE_INTERVAL_DAYS` defaults to 30 and `DEVICE_HEARTBEAT_TIMEOUT_SECONDS` defaults to 45.
5. Deploy:

   ```powershell
   npm run cf:deploy
   ```

Use `npm run cf:dev` for local Worker development. Create `.dev.vars` from `.dev.vars.example` and fill it with local-only secret values. Never commit `.dev.vars`. Local Worker D1 state is separate from the local Flask `.env` SQLite database.

Before production cutover, import and verify any existing records; this repository does not include a MySQL-to-D1 data import. Configure Cloudflare Access for staff-facing pages and verify the kiosk and ESP32 API remain reachable as intended. The app's device token and user authentication remain required; Access is not a replacement for them. Exercise login, staff roles, reading ingestion, critical-condition handling, and rollback against a deployed preview before serving production traffic.

## Staff accounts

There is no public registration page. After the super administrator signs in to **Staff accounts**, they can create administrator and maintenance accounts. Change temporary staff passwords after first sign-in.

For private terminal account management:

```powershell
python scripts/manage_users.py add --username test-admin --role admin
python scripts/manage_users.py add --username test-maintenance --role maintenance
python scripts/manage_users.py list
```

The command prompts for a temporary password and stores its hash. Roles:

- `super_admin`: user-account management and protected administration
- `admin`: protected operations and maintenance functions
- `maintenance`: filter and maintenance records

Students and faculty do not need login accounts; they use the kiosk and dashboard view according to the application's user roles.

## Tests and checks

```powershell
python -m pytest -q
npm run typecheck
npm run build
npm run cf:typecheck
```

## Safety and scope

- pH, TDS, and turbidity are post-filtration indicators.
- pH is displayed but is not used by the current rule classifier.
- Cold and Room Temperature are the only dispensing modes.
- A Critical TDS/turbidity assessment takes priority and must close or stop water flow.
- Staff valve commands are queued for the matching ESP32, expire after 10 seconds if undelivered, and record whether the kiosk applied or rejected them. A remote Open is limited to 10 seconds locally and closes on stale/critical readings or maintenance; the dashboard shows the command result, not a sensor-confirmed valve position.
- The solenoid valve requires a separate regulated 12 V supply through a compatible relay or driver. It must not be powered from an ESP32 GPIO.
- Confirm datasheets for the cooling unit, touchscreen, pump, valve, and relay before fabrication.
