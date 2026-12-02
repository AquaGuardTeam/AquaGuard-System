# Cloudflare deployment

## Architecture

The production request and storage path is:

```text
Browser / ESP32 → Wrangler Worker → Flask Container → D1 gateway → D1
```

The Worker routes requests to the Flask Container. Flask uses the `D1_GATEWAY_URL` HTTP client in `src/aquaguard/extensions.py`; the Container's outbound HTTP intercept directs that virtual host to the Worker's `D1Gateway` entrypoint. The gateway uses the `AQUAGUARD_DB` binding. The same persistence API uses SQLite for local Flask development.

The Container filesystem is not the application database. Do not mount or configure a local SQLite database for production, and do not point Flask at a D1 binding as if it were a database URL. The Worker explicitly disables `PROTOTYPE_MODE` and `SIMULATE_SENSOR_READINGS` in the Container environment, so prototype seed data and generated sensor streams are not used in deployed requests.

## Initial setup

1. Install Node.js/npm and Docker, then install the project dependencies:

   ```powershell
   npm ci
   ```

2. Create the D1 database and set its ID:

   ```powershell
   npx wrangler d1 create aquaguard
   ```

   Replace `REPLACE_WITH_WRANGLER_D1_CREATE_ID` in `wrangler.jsonc` with the ID Wrangler returns. Do not commit access tokens or account credentials.

3. Apply the migration:

   ```powershell
   npx wrangler d1 migrations apply aquaguard --remote
   ```

4. Configure production secrets:

   ```powershell
   npx wrangler secret put SECRET_KEY
   npx wrangler secret put DEVICE_API_TOKEN
   npx wrangler secret put SUPER_ADMIN_USERNAME
   npx wrangler secret put SUPER_ADMIN_PASSWORD
   ```

   Supply fresh, strong values through Wrangler's prompt. `SESSION_COOKIE_SECURE=true` is set by the Worker when starting the Container. The D1 binding and gateway URL are configured by the Worker; production must not use `DATABASE_URL`.

5. Type-check and deploy:

   ```powershell
   npm run cf:typecheck
   npm run cf:deploy
   ```

   Wrangler builds the Container from `Dockerfile`. Container deployments require Workers Paid plan access. Run `npm run cf:dev` for local Worker testing. To provide local Worker secrets, copy `.dev.vars.example` to `.dev.vars`, fill in local values, and keep that file untracked.

## Database and data cutover

Numbered SQL files in `migrations/` are used for local SQLite initialization and Wrangler D1 migrations. Apply new account access-control fields with `npm run cf:migrate:remote` before deploying code that reads them. The old MySQL schema has been removed. No MySQL-to-D1 import utility or production data cutover is included; export, transform, import, and verify any existing records separately before moving production traffic. Retain a verified backup and rollback plan.

## Access and verification

Configure Cloudflare Access for staff-facing routes and verify public kiosk and device API access separately. Cloudflare Access does not replace application user authentication, role checks, or the ESP32 `DEVICE_API_TOKEN`.

Before cutover, validate against a deployed preview:

- D1 schema migration and read/write behavior, including batched reading writes
- Super-admin bootstrap, login, sessions, and staff role enforcement
- Authenticated ESP32 reading ingestion and kiosk/dashboard behavior
- Critical-condition alerts and valve shutoff behavior
- Container health checks, restart behavior, and error visibility
- Access policy behavior and rollback to the previous service

Passing local tests and Wrangler type checks does not prove that the Cloudflare account, Container build, secrets, live D1 binding, Access policy, or production hardware integration are correctly configured. Verify these in the target Cloudflare environment before production use.
