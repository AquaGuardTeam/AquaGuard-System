from datetime import datetime, timezone

from aquaguard import create_app
from aquaguard.extensions import db
from aquaguard.models import Alert, Device, SensorReading, ValveEvent
from aquaguard.services import ReadingIngestionService


class TestConfig:
    SECRET_KEY = 'test-secret'
    DATABASE_URL = 'sqlite:///:memory:'

    @classmethod
    def validate(cls):
        pass


def create_test_app():
    return create_app(TestConfig)


# Validate persistence and classification as one service-level transaction.
def test_reading_service_persists_valid_reading_and_assessment():
    app = create_test_app()
    with app.app_context():
        device = Device(name='test', location='test', api_token_hash='unused')
        db.session.add(device)
        db.session.flush()

        result = ReadingIngestionService(db.session).ingest(
            device=device,
            ph=7.0,
            tds_ppm=25.0,
            turbidity_ntu=2.0,
            timestamp=datetime.now(timezone.utc),
        )

        assert result.accepted
        assert result.condition == 'Normal'
        assert db.session.get(SensorReading, result.reading_id).validity_status == 'valid'


def test_reading_service_rejects_out_of_range_data_and_records_alert():
    app = create_test_app()
    with app.app_context():
        device = Device(name='test', location='test', api_token_hash='unused')
        db.session.add(device)
        db.session.flush()

        result = ReadingIngestionService(db.session).ingest(
            device=device,
            ph=7.0,
            tds_ppm=1001.0,
            turbidity_ntu=2.0,
            timestamp=datetime.now(timezone.utc),
        )

        assert not result.accepted
        assert db.session.get(SensorReading, result.reading_id).validity_status == 'invalid'
        alert = Alert.query.filter_by(reading_id=result.reading_id).one()
        assert alert.alert_type == 'invalid_reading'


# Critical readings must trigger the safety valve action immediately.
def test_reading_service_closes_valve_for_critical_condition():
    app = create_test_app()
    with app.app_context():
        device = Device(name='test', location='test', api_token_hash='unused')
        db.session.add(device)
        db.session.flush()

        ReadingIngestionService(db.session).ingest(
            device=device,
            ph=7.0,
            tds_ppm=150.0,
            turbidity_ntu=2.0,
            timestamp=datetime.now(timezone.utc),
        )

        event = ValveEvent.query.one()
        assert event.command == 'close'
        assert event.reported_state == 'queued'
