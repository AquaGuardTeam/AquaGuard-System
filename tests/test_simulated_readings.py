from datetime import datetime, timedelta, timezone

from aquaguard import create_app
from aquaguard.extensions import db
from aquaguard.models import SensorReading, User
from aquaguard.services import AccountManagementService
from aquaguard.services.simulated_readings import simulated_readings


def test_simulated_readings_change_over_time_and_stay_in_expected_ranges():
    first_time = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
    first = simulated_readings(first_time, hours=0)[0]
    later = simulated_readings(first_time + timedelta(minutes=3), hours=0)[0]

    assert first.timestamp < later.timestamp
    assert first.tds_ppm != later.tds_ppm
    assert 7.0 <= later.ph <= 7.5
    assert 35 <= later.tds_ppm <= 50
    assert 1.0 <= later.turbidity_ntu <= 1.8


def test_prototype_stream_updates_api_without_persisting_simulated_readings():
    class SimulationConfig:
        SECRET_KEY = 'simulation-test-secret'
        DATABASE_URL = 'sqlite:///:memory:'
        PROTOTYPE_MODE = True
        SIMULATE_SENSOR_READINGS = True

        @classmethod
        def validate(cls):
            pass

    app = create_app(SimulationConfig)
    with app.app_context():
        account = AccountManagementService(db.session, User).create_account(
            'simulation-test', 'long-enough-password', 'admin',
        )
        account_id = account.id
        stored_count = len(SensorReading.query.all())

    client = app.test_client()
    with client.session_transaction() as session:
        session['_user_id'] = str(account_id)
        session['_fresh'] = True

    dashboard = client.get('/api/dashboard')
    kiosk = client.get('/api/kiosk/status')

    assert dashboard.status_code == 200
    assert kiosk.status_code == 200
    assert dashboard.get_json()['reading']['timestamp']
    assert 60 <= len(dashboard.get_json()['history']) <= 80
    assert kiosk.get_json()['timestamp']
    with app.app_context():
        assert len(SensorReading.query.all()) == stored_count


# Demonstration streams must be disabled when prototype mode is off.
def test_simulation_is_off_when_prototype_mode_is_disabled():
    class LiveConfig:
        SECRET_KEY = 'live-mode-test-secret'
        DATABASE_URL = 'sqlite:///:memory:'
        PROTOTYPE_MODE = False
        SIMULATE_SENSOR_READINGS = True

        @classmethod
        def validate(cls):
            pass

    app = create_app(LiveConfig)
    client = app.test_client()

    assert client.get('/api/kiosk/status').get_json()['timestamp'] is None
