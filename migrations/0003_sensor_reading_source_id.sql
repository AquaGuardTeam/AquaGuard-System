-- Preserve the source event ID so repeated sensor submissions stay idempotent.
ALTER TABLE sensor_readings ADD COLUMN source_id TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS ix_sensor_readings_device_source
  ON sensor_readings(device_id, source_id)
  WHERE source_id IS NOT NULL;