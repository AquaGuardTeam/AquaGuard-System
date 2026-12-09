from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from aquaguard.domain import Condition, ConditionClassifier
from aquaguard.models import (
    Alert,
    Device,
    Filter,
    FilterAssessment,
    SensorReading,
    ValveEvent,
)


@dataclass(frozen=True)
class ReadingIngestionResult:
    # Return what the ingestion endpoint should report to the caller.
    reading_id: int
    accepted: bool
    condition: Optional[str] = None
    trend_summary: Optional[str] = None
    duplicate: bool = False


class ReadingIngestionService:
    # Validate readings, persist assessments, and issue critical alerts.
    def __init__(self, session, classifier=None, clock=None):
        self._session = session
        self._classifier = classifier or ConditionClassifier()
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def ingest(self, device: Device, ph: float, tds_ppm: float,
               turbidity_ntu: float, timestamp: datetime, source_id=None,
               allow_historical=False) -> ReadingIngestionResult:
        # Deduplicate source IDs, reject stale or invalid samples, and assess valid readings.
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)

        if source_id:
            existing = (self._session.query(SensorReading)
                        .filter_by(device_id=device.id, source_id=source_id).first())
            if existing:
                return ReadingIngestionResult(
                    reading_id=existing.id,
                    accepted=True,
                    duplicate=True,
                )

        age_seconds = (self._clock() - timestamp).total_seconds()
        timestamp_valid = age_seconds >= -timedelta(minutes=5).total_seconds()
        if not allow_historical:
            timestamp_valid = timestamp_valid and age_seconds <= timedelta(minutes=5).total_seconds()
        valid = (
            0 <= ph <= 14
            and 0 <= tds_ppm <= 1000
            and 0 <= turbidity_ntu <= 100
            and timestamp_valid
        )

        reading = SensorReading(
            device_id=device.id,
            timestamp=timestamp,
            ph=ph,
            tds_ppm=tds_ppm,
            turbidity_ntu=turbidity_ntu,
            validity_status='valid' if valid else 'invalid',
            source_id=source_id,
        )
        self._session.add(reading)

        if not valid:
            self._session.add(Alert(
                device_id=device.id,
                reading_id=reading.id,
                alert_type='invalid_reading',
                severity='warning',
                message='Invalid or stale reading excluded from condition analysis.',
            ))
            self._session.commit()
            return ReadingIngestionResult(reading_id=reading.id, accepted=False)

        recent = (
            self._session.query(SensorReading)
            .filter_by(device_id=device.id, validity_status='valid')
            .order_by(SensorReading.timestamp.desc())
            .limit(5)
            .all()
        )
        recent_samples = sorted(
            [
                (item.timestamp, item.tds_ppm, item.turbidity_ntu)
                for item in recent
            ] + [(timestamp, tds_ppm, turbidity_ntu)],
            key=lambda sample: sample[0],
        )[-5:]
        assessment = self._classifier.classify(
            [sample[1] for sample in recent_samples],
            [sample[2] for sample in recent_samples],
        )

        active_filter = (
            self._session.query(Filter)
            .filter_by(device_id=device.id, status='active')
            .first()
        )
        if active_filter:
            self._session.add(FilterAssessment(
                filter_id=active_filter.id,
                condition=assessment.condition.value,
                trend_summary=assessment.trend_summary,
                rule_version=assessment.rule_version,
            ))

        if assessment.condition == Condition.CRITICAL:
            for pending in self._session.query(ValveEvent).filter_by(
                device_id=device.id, reported_state='queued',
            ).all():
                pending.reported_state = 'superseded'
                self._session.add(pending)
            self._session.add(Alert(
                device_id=device.id,
                reading_id=reading.id,
                alert_type='critical_condition',
                severity='critical',
                message='Critical TDS/turbidity trend. Flow shut-off is required.',
            ))
            self._session.add(ValveEvent(
                device_id=device.id,
                command='close',
                reported_state='queued',
                feedback_available=False,
            ))

        self._session.commit()
        return ReadingIngestionResult(
            reading_id=reading.id,
            accepted=True,
            condition=assessment.condition.value,
            trend_summary=assessment.trend_summary,
        )
