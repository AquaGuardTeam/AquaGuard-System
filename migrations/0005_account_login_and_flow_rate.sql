-- Extend login and calibration data without rebuilding existing tables.
ALTER TABLE users ADD COLUMN last_login_at TEXT;
ALTER TABLE devices ADD COLUMN flow_rate_ml_per_second REAL NOT NULL DEFAULT 0;