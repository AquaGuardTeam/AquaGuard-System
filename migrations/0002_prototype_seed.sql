-- Optional demonstration metadata for kiosk and dashboard prototype screens.
-- Existing installations keep their real records; this seed only runs where each
-- prototype record family is absent.

INSERT INTO devices (name, location, api_token_hash, status, created_at)
SELECT 'SBH-Fountain-01', 'Saint Benedict Hall', 'prototype-device-token-not-for-production', 'online', datetime('now')
WHERE NOT EXISTS (SELECT 1 FROM devices WHERE name = 'SBH-Fountain-01');

INSERT INTO filters (device_id, filter_type, installed_at, replaced_at, status)
SELECT d.id, 'Prototype carbon block filter', datetime('now', '-21 days'), NULL, 'active'
FROM devices d
WHERE d.name = 'SBH-Fountain-01'
  AND NOT EXISTS (
    SELECT 1 FROM filters f WHERE f.device_id = d.id AND f.status = 'active'
  );

INSERT INTO sensor_readings (device_id, timestamp, ph, tds_ppm, turbidity_ntu, validity_status)
SELECT d.id, datetime('now', '-23 hours'), 7.28, 38.0, 1.20, 'valid'
FROM devices d WHERE d.name = 'SBH-Fountain-01'
  AND NOT EXISTS (SELECT 1 FROM sensor_readings WHERE device_id = d.id);

INSERT INTO sensor_readings (device_id, timestamp, ph, tds_ppm, turbidity_ntu, validity_status)
SELECT d.id, datetime('now', '-20 hours'), 7.26, 39.0, 1.24, 'valid'
FROM devices d WHERE d.name = 'SBH-Fountain-01'
  AND NOT EXISTS (SELECT 1 FROM sensor_readings sr WHERE sr.device_id = d.id AND sr.timestamp = datetime('now', '-20 hours'));

INSERT INTO sensor_readings (device_id, timestamp, ph, tds_ppm, turbidity_ntu, validity_status)
SELECT d.id, datetime('now', '-17 hours'), 7.25, 40.0, 1.29, 'valid'
FROM devices d WHERE d.name = 'SBH-Fountain-01'
  AND NOT EXISTS (SELECT 1 FROM sensor_readings sr WHERE sr.device_id = d.id AND sr.timestamp = datetime('now', '-17 hours'));

INSERT INTO sensor_readings (device_id, timestamp, ph, tds_ppm, turbidity_ntu, validity_status)
SELECT d.id, datetime('now', '-14 hours'), 7.22, 41.0, 1.34, 'valid'
FROM devices d WHERE d.name = 'SBH-Fountain-01'
  AND NOT EXISTS (SELECT 1 FROM sensor_readings sr WHERE sr.device_id = d.id AND sr.timestamp = datetime('now', '-14 hours'));

INSERT INTO sensor_readings (device_id, timestamp, ph, tds_ppm, turbidity_ntu, validity_status)
SELECT d.id, datetime('now', '-11 hours'), 7.21, 42.0, 1.39, 'valid'
FROM devices d WHERE d.name = 'SBH-Fountain-01'
  AND NOT EXISTS (SELECT 1 FROM sensor_readings sr WHERE sr.device_id = d.id AND sr.timestamp = datetime('now', '-11 hours'));

INSERT INTO sensor_readings (device_id, timestamp, ph, tds_ppm, turbidity_ntu, validity_status)
SELECT d.id, datetime('now', '-8 hours'), 7.24, 41.5, 1.44, 'valid'
FROM devices d WHERE d.name = 'SBH-Fountain-01'
  AND NOT EXISTS (SELECT 1 FROM sensor_readings sr WHERE sr.device_id = d.id AND sr.timestamp = datetime('now', '-8 hours'));

INSERT INTO sensor_readings (device_id, timestamp, ph, tds_ppm, turbidity_ntu, validity_status)
SELECT d.id, datetime('now', '-5 hours'), 7.23, 42.0, 1.48, 'valid'
FROM devices d WHERE d.name = 'SBH-Fountain-01'
  AND NOT EXISTS (SELECT 1 FROM sensor_readings sr WHERE sr.device_id = d.id AND sr.timestamp = datetime('now', '-5 hours'));

INSERT INTO sensor_readings (device_id, timestamp, ph, tds_ppm, turbidity_ntu, validity_status)
SELECT d.id, datetime('now', '-2 minutes'), 7.24, 42.0, 1.52, 'valid'
FROM devices d WHERE d.name = 'SBH-Fountain-01'
  AND NOT EXISTS (SELECT 1 FROM sensor_readings sr WHERE sr.device_id = d.id AND sr.timestamp = datetime('now', '-2 minutes'));

INSERT INTO filter_assessments (filter_id, timestamp, condition, trend_summary, rule_version)
SELECT f.id, datetime('now'), 'Normal', 'Prototype data: TDS and turbidity are within normal ranges.', 'AG-PROTOTYPE-1.0'
FROM filters f
JOIN devices d ON d.id = f.device_id
WHERE d.name = 'SBH-Fountain-01' AND f.status = 'active'
  AND NOT EXISTS (
    SELECT 1 FROM filter_assessments fa WHERE fa.filter_id = f.id
  );

INSERT INTO valve_events (device_id, user_id, command, requested_at, reported_state, feedback_available)
SELECT d.id, NULL, 'open', datetime('now'), 'open', 1
FROM devices d
WHERE d.name = 'SBH-Fountain-01'
  AND NOT EXISTS (SELECT 1 FROM valve_events WHERE device_id = d.id);
