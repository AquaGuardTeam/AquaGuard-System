-- Base schema: station identity, accounts, readings, maintenance, alerts, and controls.
CREATE TABLE IF NOT EXISTS devices (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  location TEXT NOT NULL,
  api_token_hash TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'online',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'viewer',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sensor_readings (
  id INTEGER PRIMARY KEY,
  device_id INTEGER NOT NULL REFERENCES devices(id),
  timestamp TEXT NOT NULL,
  ph REAL,
  tds_ppm REAL,
  turbidity_ntu REAL,
  validity_status TEXT NOT NULL DEFAULT 'valid'
);
CREATE INDEX IF NOT EXISTS ix_sensor_readings_device_time
  ON sensor_readings(device_id, timestamp);

CREATE TABLE IF NOT EXISTS filters (
  id INTEGER PRIMARY KEY,
  device_id INTEGER NOT NULL REFERENCES devices(id),
  filter_type TEXT NOT NULL,
  installed_at TEXT NOT NULL,
  replaced_at TEXT,
  status TEXT NOT NULL DEFAULT 'active'
);

CREATE TABLE IF NOT EXISTS maintenance_records (
  id INTEGER PRIMARY KEY,
  filter_id INTEGER NOT NULL REFERENCES filters(id),
  event_date TEXT NOT NULL,
  action TEXT NOT NULL,
  notes TEXT,
  recorded_by INTEGER REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS filter_assessments (
  id INTEGER PRIMARY KEY,
  filter_id INTEGER NOT NULL REFERENCES filters(id),
  timestamp TEXT NOT NULL,
  condition TEXT NOT NULL,
  trend_summary TEXT NOT NULL,
  rule_version TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alerts (
  id INTEGER PRIMARY KEY,
  device_id INTEGER NOT NULL REFERENCES devices(id),
  reading_id INTEGER REFERENCES sensor_readings(id),
  alert_type TEXT NOT NULL,
  severity TEXT NOT NULL,
  message TEXT NOT NULL,
  created_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open'
);

CREATE TABLE IF NOT EXISTS dispensing_events (
  id INTEGER PRIMARY KEY,
  device_id INTEGER NOT NULL REFERENCES devices(id),
  mode TEXT NOT NULL,
  requested_at TEXT NOT NULL,
  reported_state TEXT NOT NULL DEFAULT 'requested',
  feedback_available INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS valve_events (
  id INTEGER PRIMARY KEY,
  device_id INTEGER NOT NULL REFERENCES devices(id),
  user_id INTEGER REFERENCES users(id),
  command TEXT NOT NULL,
  requested_at TEXT NOT NULL,
  reported_state TEXT NOT NULL,
  feedback_available INTEGER NOT NULL DEFAULT 0
);
