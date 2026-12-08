import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from flask import current_app


@dataclass(frozen=True)
class SimulatedReading:
    # Represent a synthetic sample without implying that it came from the kiosk.
    id: Optional[int]
    device_id: Optional[int]
    timestamp: datetime
    ph: float
    tds_ppm: float
    turbidity_ntu: float
    validity_status: str = 'valid'


def simulation_enabled():
    # Check whether the prototype should synthesize display readings.
    return (
        current_app.config.get('PROTOTYPE_MODE', False)
        and current_app.config.get('SIMULATE_SENSOR_READINGS', False)
    )


def display_condition(assessment):
    # Prefer a real assessment, then choose a prototype or unknown label.
    if assessment:
        return assessment.condition
    return 'Normal' if simulation_enabled() else 'Unknown'


def _reading_at(timestamp, device_id=None):
    # Generate a deterministic-looking synthetic sample for a timestamp.
    seconds = timestamp.timestamp()
    return SimulatedReading(
        id=None,
        device_id=device_id,
        timestamp=timestamp,
        ph=round(7.24 + 0.11 * math.sin(seconds / 180) + 0.03 * math.sin(seconds / 53), 2),
        tds_ppm=round(42 + 3.8 * math.sin(seconds / 420) + 1.2 * math.sin(seconds / 95), 1),
        turbidity_ntu=round(
            1.35 + 0.24 * math.sin(seconds / 330) + 0.08 * math.sin(seconds / 71),
            2,
        ),
    )


def simulated_readings(now=None, hours=24, interval_minutes=30, device_id=None):
    # Build evenly spaced prototype samples across the requested window.
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    else:
        now = now.astimezone(timezone.utc)

    interval = timedelta(minutes=interval_minutes)
    cutoff = now - timedelta(hours=hours)
    first_timestamp = cutoff.replace(second=0, microsecond=0)
    first_timestamp -= timedelta(
        minutes=first_timestamp.minute % interval_minutes,
    )

    samples = []
    timestamp = first_timestamp
    while timestamp < now:
        if timestamp >= cutoff:
            samples.append(_reading_at(timestamp, device_id))
        timestamp += interval
    samples.append(_reading_at(now, device_id))
    return samples


def readings_for_display(readings, now=None, hours=24, limit=None, newest_first=False,
                         device_id=None):
    # Merge real records with prototype samples and apply display ordering.
    result = list(readings)
    if simulation_enabled():
        result.extend(simulated_readings(now, hours, device_id=device_id))

    def timestamp_key(reading):
        timestamp = reading.timestamp
        if timestamp.tzinfo is None:
            return timestamp.replace(tzinfo=timezone.utc)
        return timestamp.astimezone(timezone.utc)

    result.sort(key=timestamp_key, reverse=newest_first)
    if limit is not None:
        result = result[:limit]
    return result
