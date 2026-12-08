-- Record kiosk maintenance state and the full alert resolution audit trail.
ALTER TABLE devices ADD COLUMN kiosk_maintenance_mode INTEGER NOT NULL DEFAULT 0;

ALTER TABLE alerts ADD COLUMN acknowledged_at TEXT;
ALTER TABLE alerts ADD COLUMN acknowledged_by INTEGER REFERENCES users(id);
ALTER TABLE alerts ADD COLUMN resolved_at TEXT;
ALTER TABLE alerts ADD COLUMN resolved_by INTEGER REFERENCES users(id);
ALTER TABLE alerts ADD COLUMN resolution_notes TEXT;

ALTER TABLE dispensing_events ADD COLUMN started_at TEXT;
ALTER TABLE dispensing_events ADD COLUMN completed_at TEXT;
ALTER TABLE dispensing_events ADD COLUMN duration_seconds REAL;
ALTER TABLE dispensing_events ADD COLUMN volume_liters REAL;
ALTER TABLE dispensing_events ADD COLUMN source_id TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS ix_dispensing_events_device_source
  ON dispensing_events(device_id, source_id)
  WHERE source_id IS NOT NULL;