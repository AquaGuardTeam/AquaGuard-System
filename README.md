# AquaGuard

AquaGuard is an IoT-based post-filtration water-monitoring, dispensing, and filter-maintenance application for a campus fountain.

## Stack

- ESP32 firmware: C/C++ using the Arduino framework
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
- `firmware/esp32/` contains the ESP32 sketch and its hardware configuration.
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

The public kiosk is available at `http://127.0.0.1:5000/kiosk`. For local interface demonstrations, set `PROTOTYPE_MODE=true` and `SIMULATE_SENSOR_READINGS=true` in `.env` to add sample device metadata and an automatically changing pH/TDS/turbidity stream to the dashboard, readings page, and kiosk. The changing stream is generated in memory and is never written to sensor, alert, or maintenance records. Initial sample records may be seeded into an empty local database when prototype mode starts. Set `SIMULATE_SENSOR_READINGS=false` to stop the changing overlay, or set `PROTOTYPE_MODE=false` to disable both prototype seeding and simulated readings. The Cloudflare Worker explicitly sets both flags to `false`; deployed containers use actual stored readings only.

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

4. Set production secrets without putting credentials in source control:

   ```powershell
   npx wrangler secret put SECRET_KEY
   npx wrangler secret put DEVICE_API_TOKEN
   npx wrangler secret put SUPER_ADMIN_USERNAME
   npx wrangler secret put SUPER_ADMIN_PASSWORD
   ```

   Use newly generated values. `SESSION_COOKIE_SECURE=true` is set by the Worker for the Container.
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

## Tests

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
- Valve events distinguish issued commands, ESP32-reported states, and physical feedback.
- The solenoid valve requires a separate regulated 12 V supply through a compatible relay or driver. It must not be powered from an ESP32 GPIO.
- Confirm datasheets for the cooling unit, touchscreen, pump, valve, and relay before fabrication.
