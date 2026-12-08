-- Remove only the legacy prototype device identified by its non-hash sentinel.
-- Runtime prototype data is now seeded in its isolated database behind PROTOTYPE_MODE.
-- Delete child records before the legacy prototype device row.
DELETE FROM alerts
WHERE device_id IN (
  SELECT id FROM devices
  WHERE api_token_hash = 'prototype-device-token-not-for-production'
);

DELETE FROM dispensing_events
WHERE device_id IN (
  SELECT id FROM devices
  WHERE api_token_hash = 'prototype-device-token-not-for-production'
);

DELETE FROM valve_events
WHERE device_id IN (
  SELECT id FROM devices
  WHERE api_token_hash = 'prototype-device-token-not-for-production'
);

DELETE FROM maintenance_records
WHERE filter_id IN (
  SELECT id FROM filters
  WHERE device_id IN (
    SELECT id FROM devices
    WHERE api_token_hash = 'prototype-device-token-not-for-production'
  )
);

DELETE FROM filter_assessments
WHERE filter_id IN (
  SELECT id FROM filters
  WHERE device_id IN (
    SELECT id FROM devices
    WHERE api_token_hash = 'prototype-device-token-not-for-production'
  )
);

DELETE FROM filters
WHERE device_id IN (
  SELECT id FROM devices
  WHERE api_token_hash = 'prototype-device-token-not-for-production'
);

DELETE FROM sensor_readings
WHERE device_id IN (
  SELECT id FROM devices
  WHERE api_token_hash = 'prototype-device-token-not-for-production'
);

DELETE FROM devices
WHERE api_token_hash = 'prototype-device-token-not-for-production';
