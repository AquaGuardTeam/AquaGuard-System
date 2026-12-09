import re

from aquaguard import create_app
from aquaguard.extensions import db
from aquaguard.models import User
from aquaguard.services import AccountManagementService


class DashboardTestConfig:
    SECRET_KEY = 'test-secret'
    DATABASE_URL = 'sqlite:///:memory:'

    @classmethod
    def validate(cls):
        pass


def test_dashboard_refresh_returns_data_without_reloading_page():
    app = create_app(DashboardTestConfig)
    with app.app_context():
        account = AccountManagementService(db.session, User).create_account(
            'dashboard-test', 'long-enough-password', 'admin',
        )
        account_id = account.id

    client = app.test_client()
    with client.session_transaction() as session:
        session['_user_id'] = str(account_id)
        session['_fresh'] = True

    response = client.get('/api/dashboard')

    assert response.status_code == 200
    data = response.get_json()
    assert data['device_status'] == 'offline'
    assert data['condition'] == 'Unknown'
    assert data['reading'] is None
    assert data['history'] == []
    assert data['alerts'] == []


def test_valve_command_returns_commanded_state_and_refreshable_timestamp():
    from aquaguard.models import Device
    from werkzeug.security import generate_password_hash

    app = create_app(DashboardTestConfig)
    with app.app_context():
        account = AccountManagementService(db.session, User).create_account(
            'valve-command-test', 'long-enough-password', 'admin',
        )
        account_id = account.id
        device = Device(
            name='Fountain Station',
            location='Test Hall',
            api_token_hash=generate_password_hash('device-test-token'),
        )
        db.session.add(device)
        db.session.commit()
        device_id = device.id

    client = app.test_client()
    with client.session_transaction() as session:
        session['_user_id'] = str(account_id)
        session['_fresh'] = True
    page = client.get('/')
    csrf_token = re.search(rb'<meta name="csrf-token" content="([^"]+)"', page.data)
    assert csrf_token

    command = client.post(
        '/api/control/valve',
        json={'command': 'open', 'device_id': device_id},
        headers={'X-CSRFToken': csrf_token.group(1).decode()},
    )

    assert command.status_code == 200
    payload = command.get_json()
    assert payload['command'] == 'open'
    assert payload['reported_state'] == 'queued'
    assert payload['feedback_available'] is False
    assert payload['requested_at']

    device_headers = {'Authorization': 'Bearer device-test-token'}
    assert client.get(
        '/api/device/valve-command',
        headers={'Authorization': 'Bearer wrong-token'},
    ).status_code == 401
    delivery = client.get('/api/device/valve-command', headers=device_headers)
    assert delivery.status_code == 200
    assert delivery.get_json()['id'] == payload['id']
    assert delivery.get_json()['command'] == 'open'

    acknowledged = client.post(
        f"/api/device/valve-command/{payload['id']}/acknowledge",
        headers=device_headers,
        json={'result': 'applied'},
    )
    assert acknowledged.status_code == 200
    assert acknowledged.get_json()['reported_state'] == 'applied'
    closed = client.post(
        f"/api/device/valve-command/{payload['id']}/acknowledge",
        headers=device_headers,
        json={'result': 'auto_closed'},
    )
    assert closed.status_code == 200
    assert closed.get_json()['reported_state'] == 'auto_closed'
    valve = client.get('/api/dashboard').get_json()['valve']
    assert valve['command'] == 'open'
    assert valve['requested_at'] == payload['requested_at']
    assert valve['feedback_available'] is False
    assert valve['status'] == 'auto_closed'
    assert client.get('/api/control/status').get_json()['status'] == 'auto_closed'


def test_valve_command_queue_supersedes_old_requests_and_expires_offline_commands():
    from datetime import datetime, timedelta, timezone
    from aquaguard.models import Device, ValveEvent
    from werkzeug.security import generate_password_hash

    app = create_app(DashboardTestConfig)
    with app.app_context():
        account = AccountManagementService(db.session, User).create_account(
            'valve-queue-test', 'long-enough-password', 'admin',
        )
        account_id = account.id
        device = Device(
            name='Fountain Station',
            location='Test Hall',
            api_token_hash=generate_password_hash('queue-device-token'),
        )
        db.session.add(device)
        db.session.commit()
        device_id = device.id

    client = app.test_client()
    with client.session_transaction() as session:
        session['_user_id'] = str(account_id)
        session['_fresh'] = True
    page = client.get('/')
    csrf_token = re.search(rb'<meta name="csrf-token" content="([^"]+)"', page.data)
    assert csrf_token
    headers = {'X-CSRFToken': csrf_token.group(1).decode()}

    with app.app_context():
        device = Device.query.get(device_id)
        device.kiosk_maintenance_mode = True
        db.session.add(device)
        db.session.commit()
    blocked_open = client.post('/api/control/valve', json={
        'command': 'open', 'device_id': device_id,
    }, headers=headers)
    assert blocked_open.status_code == 409

    with app.app_context():
        device = Device.query.get(device_id)
        device.kiosk_maintenance_mode = False
        db.session.add(device)
        db.session.commit()

    first = client.post('/api/control/valve', json={
        'command': 'open', 'device_id': device_id,
    }, headers=headers).get_json()
    latest = client.post('/api/control/valve', json={
        'command': 'close', 'device_id': device_id,
    }, headers=headers).get_json()
    with app.app_context():
        assert ValveEvent.query.filter_by(id=first['id']).one().reported_state == 'superseded'

    device_headers = {'Authorization': 'Bearer queue-device-token'}
    delivered = client.get('/api/device/valve-command', headers=device_headers).get_json()
    assert delivered['id'] == latest['id']
    assert delivered['command'] == 'close'
    assert client.post(
        f"/api/device/valve-command/{latest['id']}/acknowledge",
        headers=device_headers,
        json={'result': 'applied'},
    ).status_code == 200

    with app.app_context():
        old_open_event = ValveEvent.query.filter_by(id=first['id']).one()
        old_open_event.requested_at = datetime.now(timezone.utc) - timedelta(seconds=30)
        db.session.add(old_open_event)
        close_event = ValveEvent.query.filter_by(id=latest['id']).one()
        close_event.requested_at = datetime.now(timezone.utc) - timedelta(seconds=20)
        db.session.add(close_event)
        db.session.commit()
        stale = ValveEvent(
            device_id=device_id,
            command='open',
            requested_at=datetime.now(timezone.utc) - timedelta(seconds=11),
            reported_state='queued',
            feedback_available=False,
        )
        db.session.add(stale)
        db.session.commit()
        stale_id = stale.id

    assert client.get('/api/control/status').get_json()['status'] == 'expired'
    assert client.get('/api/device/valve-command', headers=device_headers).get_json()['command'] is None
    with app.app_context():
        assert ValveEvent.query.filter_by(id=stale_id).one().reported_state == 'expired'


# Exercise the device payload through the real API-to-dashboard data path.
def test_esp32_reading_payload_flows_through_to_dashboard():
    from datetime import datetime, timedelta, timezone

    from aquaguard.models import Device, Filter

    class FirmwareIntegrationConfig:
        SECRET_KEY = 'firmware-integration-test-secret'
        DATABASE_URL = 'sqlite:///:memory:'
        DEVICE_API_TOKEN = 'firmware-integration-test-token'
        PROTOTYPE_MODE = False
        SIMULATE_SENSOR_READINGS = False
        WTF_CSRF_ENABLED = False

        @classmethod
        def validate(cls):
            pass

    app = create_app(FirmwareIntegrationConfig)
    with app.app_context():
        device = Device.query.one()
        db.session.add(Filter(
            device_id=device.id,
            filter_type='Test filter',
            installed_at=datetime.now(timezone.utc) - timedelta(days=1),
            status='active',
        ))
        account = AccountManagementService(db.session, User).create_account(
            'firmware-dashboard-test', 'long-enough-password', 'admin',
        )
        account_id = account.id
        db.session.commit()

    client = app.test_client()
    reading_response = client.post(
        '/api/readings',
        headers={'Authorization': 'Bearer firmware-integration-test-token'},
        json={
            'timestamp': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
            'ph': 7.24,
            'tds_ppm': 42.0,
            'turbidity_ntu': 1.52,
        },
    )
    assert reading_response.status_code == 201
    assert reading_response.get_json()['condition'] == 'Normal'

    with client.session_transaction() as session:
        session['_user_id'] = str(account_id)
        session['_fresh'] = True

    dashboard = client.get('/api/dashboard')
    assert dashboard.status_code == 200
    data = dashboard.get_json()
    assert data['device_status'] == 'online'
    assert data['condition'] == 'Normal'
    assert data['reading']['ph'] == 7.24
    assert data['reading']['tds_ppm'] == 42.0
    assert data['reading']['turbidity_ntu'] == 1.52


def test_queued_esp32_readings_accept_old_samples_idempotently():
    from datetime import datetime, timedelta, timezone

    from aquaguard.models import Device, Filter, SensorReading

    class QueuedReadingConfig:
        SECRET_KEY = 'queued-reading-test-secret'
        DATABASE_URL = 'sqlite:///:memory:'
        DEVICE_API_TOKEN = 'queued-reading-test-token'
        PROTOTYPE_MODE = False
        SIMULATE_SENSOR_READINGS = False
        WTF_CSRF_ENABLED = False

        @classmethod
        def validate(cls):
            pass

    app = create_app(QueuedReadingConfig)
    with app.app_context():
        device = Device.query.one()
        db.session.add(Filter(
            device_id=device.id,
            filter_type='Test filter',
            installed_at=datetime.now(timezone.utc) - timedelta(days=1),
            status='active',
        ))
        account = AccountManagementService(db.session, User).create_account(
            'queued-reading-test', 'long-enough-password', 'admin',
        )
        account_id = account.id
        db.session.commit()

    queued_reading = {
        'source_id': 'aabbccddeeff-queued-1',
        'timestamp': (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(),
        'ph': 7.24,
        'tds_ppm': 42.0,
        'turbidity_ntu': 1.52,
    }
    client = app.test_client()
    headers = {'Authorization': 'Bearer queued-reading-test-token'}
    first_response = client.post(
        '/api/readings/batch', headers=headers, json={'readings': [queued_reading]},
    )
    retry_response = client.post(
        '/api/readings/batch', headers=headers, json={'readings': [queued_reading]},
    )

    assert first_response.status_code == 200
    assert first_response.get_json()['results'][0]['duplicate'] is False
    assert retry_response.status_code == 200
    assert retry_response.get_json()['results'][0]['duplicate'] is True
    with app.app_context():
        assert len(SensorReading.query.filter_by(source_id=queued_reading['source_id']).all()) == 1

    with client.session_transaction() as session:
        session['_user_id'] = str(account_id)
        session['_fresh'] = True
    dashboard = client.get('/api/dashboard')
    assert dashboard.status_code == 200
    data = dashboard.get_json()
    assert data['device_status'] == 'offline'
    assert data['reading']['tds_ppm'] == 42.0
    assert data['history'][0]['turbidity_ntu'] == 1.52


def test_kiosk_status_is_read_only_and_limited():
    app = create_app()
    client = app.test_client()
    response = client.get('/api/kiosk/status')
    assert response.status_code == 200
    data = response.get_json()
    assert set(data) == {'condition', 'timestamp', 'ph', 'tds_ppm', 'turbidity_ntu', 'dispensing_modes', 'potability_notice'}


def test_public_setup_page_does_not_exist():
    app = create_app()
    response = app.test_client().get('/setup')
    assert response.status_code == 404


def test_readings_and_alerts_routes_require_login():
    app = create_app()
    client = app.test_client()
    assert client.get('/readings').status_code == 302
    assert client.get('/alerts').status_code == 302


def test_maintenance_staff_is_limited_to_maintenance_permissions():
    class RoleConfig:
        SECRET_KEY = 'role-test-secret'
        DATABASE_URL = 'sqlite:///:memory:'
        WTF_CSRF_ENABLED = False

        @classmethod
        def validate(cls):
            pass

    app = create_app(RoleConfig)
    with app.app_context():
        staff = AccountManagementService(db.session, User).create_account(
            'maintenance-role', 'long-enough-password', 'maintenance',
        )
        staff_id = staff.id

    client = app.test_client()
    with client.session_transaction() as session:
        session['_user_id'] = str(staff_id)
        session['_fresh'] = True

    assert client.get('/').location.endswith('/maintenance')
    assert client.get('/readings').location.endswith('/maintenance')
    assert client.get('/alerts').location.endswith('/maintenance')
    assert client.get('/api/dashboard').status_code == 403
    assert client.get('/api/maintenance').status_code == 200


# A forced password change must block dashboard and API access, not only the login page.
def test_temporary_password_forces_change_before_dashboard_or_api():
    class RoleConfig:
        SECRET_KEY = 'temporary-password-test-secret'
        DATABASE_URL = 'sqlite:///:memory:'
        WTF_CSRF_ENABLED = False

        @classmethod
        def validate(cls):
            pass

    app = create_app(RoleConfig)
    with app.app_context():
        account = AccountManagementService(db.session, User).create_account(
            'temporary-admin', 'temporary-password', 'admin', must_change_password=True,
        )
        account_id = account.id

    client = app.test_client()
    response = client.post('/login', data={
        'username': 'temporary-admin',
        'password': 'temporary-password',
    })
    assert response.status_code == 302
    assert response.location.endswith('/')
    assert client.get('/').location.endswith('/change-password')
    assert client.get('/api/dashboard').status_code == 403

    response = client.post('/change-password', data={
        'password': 'new-permanent-password',
        'password_confirmation': 'new-permanent-password',
    })
    assert response.status_code == 302
    with app.app_context():
        changed_account = User.query.get(account_id)
        assert changed_account.must_change_password is False
        assert changed_account.check_password('new-permanent-password')
    assert client.get('/api/dashboard').status_code == 200


def test_inactive_account_cannot_use_an_existing_session():
    class RoleConfig:
        SECRET_KEY = 'inactive-user-test-secret'
        DATABASE_URL = 'sqlite:///:memory:'

        @classmethod
        def validate(cls):
            pass

    app = create_app(RoleConfig)
    with app.app_context():
        account = AccountManagementService(db.session, User).create_account(
            'inactive-user', 'long-enough-password', 'admin',
        )
        account.is_active = False
        db.session.add(account)
        db.session.commit()
        account_id = account.id

    client = app.test_client()
    with client.session_transaction() as session:
        session['_user_id'] = str(account_id)
        session['_fresh'] = True
    assert client.get('/api/dashboard').status_code == 302
    assert client.get('/admin/users').status_code == 302


def test_flask_no_longer_owns_kiosk_dispensing_controls():
    app = create_app()
    client = app.test_client()
    assert client.post('/api/control/dispensing', json={'mode': 'cold'}).status_code == 404
    assert client.post('/api/control/dispensing/stop').status_code == 404
    assert client.get('/api/control/dispensing/latest').status_code == 404


def test_esp32_dispensing_events_require_device_authentication():
    class DeviceConfig:
        SECRET_KEY = 'device-event-test-secret'
        DATABASE_URL = 'sqlite:///:memory:'
        DEVICE_API_TOKEN = 'test-device-token'
        DISPENSE_FLOW_RATE_LPM = 1.2

        @classmethod
        def validate(cls):
            pass

    from aquaguard.models import DispensingEvent

    app = create_app(DeviceConfig)
    client = app.test_client()
    event_response = client.post(
        '/api/device/dispensing-events',
        headers={'Authorization': 'Bearer test-device-token'},
        json={
            'mode': 'cold',
            'duration_seconds': 5,
            'started_at': '2026-12-08T10:00:00Z',
            'source_id': 'kiosk-session-test-1',
        },
    )
    assert event_response.status_code == 201
    assert event_response.get_json()['reported_state'] == 'completed'
    assert client.post('/api/device/dispensing-events', json={'mode': 'stop'}).status_code == 401
    duplicate = client.post(
        '/api/device/dispensing-events',
        headers={'Authorization': 'Bearer test-device-token'},
        json={
            'mode': 'cold',
            'duration_seconds': 5,
            'started_at': '2026-12-08T10:00:00Z',
            'source_id': 'kiosk-session-test-1',
        },
    )
    assert duplicate.status_code == 200
    assert duplicate.get_json()['duplicate'] is True

    with app.app_context():
        event = DispensingEvent.query.one()
        assert event.mode == 'cold'
        assert event.duration_seconds == 5
        assert event.volume_liters == 0.1
        assert event.feedback_available is False


# Verify reporting, kiosk state, and exports together for dispense sessions.
def test_dispensing_analytics_kiosk_state_and_exports():
    from datetime import datetime, timedelta, timezone

    from aquaguard.models import Device, Filter

    class OperationsConfig:
        SECRET_KEY = 'operations-test-secret'
        DATABASE_URL = 'sqlite:///:memory:'
        DEVICE_API_TOKEN = 'operations-device-token'
        DISPENSE_FLOW_RATE_LPM = 1.2
        FILTER_SERVICE_INTERVAL_DAYS = 30
        DEVICE_HEARTBEAT_TIMEOUT_SECONDS = 45
        PROTOTYPE_MODE = False
        SIMULATE_SENSOR_READINGS = False
        WTF_CSRF_ENABLED = False

        @classmethod
        def validate(cls):
            pass

    app = create_app(OperationsConfig)
    with app.app_context():
        device = Device.query.one()
        active_filter = Filter(
            device_id=device.id,
            filter_type='Test filter',
            installed_at=datetime.now(timezone.utc) - timedelta(days=4),
            status='active',
        )
        db.session.add(active_filter)
        admin = AccountManagementService(db.session, User).create_account(
            'operations-admin', 'long-enough-password', 'admin',
        )
        admin_id = admin.id
        db.session.commit()

    client = app.test_client()
    device_headers = {'Authorization': 'Bearer operations-device-token'}
    started_at = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    for mode, source_id, duration in (
        ('cold', 'ops-session-cold', 5),
        ('room_temperature', 'ops-session-room', 10),
    ):
        response = client.post(
            '/api/device/dispensing-events',
            headers=device_headers,
            json={
                'mode': mode,
                'source_id': source_id,
                'started_at': started_at,
                'duration_seconds': duration,
            },
        )
        assert response.status_code == 201

    with client.session_transaction() as session:
        session['_user_id'] = str(admin_id)
        session['_fresh'] = True

    dashboard_page = client.get('/')
    assert dashboard_page.status_code == 200
    assert b'Completed servings' in dashboard_page.data

    dashboard = client.get('/api/dashboard').get_json()
    assert dashboard['dispensing']['session_count'] == 2
    assert dashboard['dispensing']['estimated_volume_liters'] == 0.3
    assert dashboard['dispensing']['bottle_equivalents'] == 0.6
    assert dashboard['dispensing']['cold_count'] == 1
    assert dashboard['dispensing']['room_temperature_count'] == 1
    assert sum(hour['count'] for hour in dashboard['dispensing']['hourly']) == 2
    manila_time = datetime.fromisoformat(started_at).astimezone(timezone(timedelta(hours=8)))
    assert dashboard['dispensing']['hourly'][manila_time.hour]['count'] == 2
    assert next(day for day in dashboard['dispensing']['daily'] if day['date'] == manila_time.date().isoformat())['count'] == 2
    assert dashboard['active_filter']['days_active'] == 4
    assert dashboard['active_filter']['days_until_service'] == 26
    assert b'days active' in dashboard_page.data
    assert client.get('/dispensing').status_code == 200
    assert client.get('/exports/dispensing.csv').mimetype == 'text/csv'
    assert client.get('/exports/dispensing.pdf').mimetype == 'application/pdf'

    kiosk_state = client.get('/api/device/kiosk-state', headers=device_headers)
    assert kiosk_state.status_code == 200
    assert kiosk_state.get_json()['session_count'] == 2
    assert kiosk_state.get_json()['last_filter_service']

    toggle = client.post('/kiosk/maintenance', data={'maintenance_mode': 'true'})
    assert toggle.status_code == 302
    assert toggle.location.endswith('/maintenance')
    assert client.get('/api/device/kiosk-state', headers=device_headers).get_json()['maintenance_mode'] is True
    safety_close = client.get('/api/device/valve-command', headers=device_headers).get_json()
    assert safety_close['command'] == 'close'
    assert client.post(
        f"/api/device/valve-command/{safety_close['id']}/acknowledge",
        headers=device_headers,
        json={'result': 'applied'},
    ).status_code == 200
    async_toggle = client.post(
        '/kiosk/maintenance',
        json={'maintenance_mode': False},
        headers={'X-CSRFToken': 'test-token'},
    )
    assert async_toggle.status_code == 200
    assert async_toggle.get_json()['maintenance_mode'] is False


def test_analytics_filters_and_excel_compatible_csv_report():
    from datetime import datetime, timezone
    from aquaguard.models import Device, SensorReading

    class AnalyticsExportConfig:
        SECRET_KEY = 'analytics-export-test-secret'
        DATABASE_URL = 'sqlite:///:memory:'
        DISPENSE_FLOW_RATE_LPM = 0.66
        WTF_CSRF_ENABLED = False

        @classmethod
        def validate(cls):
            pass

    app = create_app(AnalyticsExportConfig)
    with app.app_context():
        account = AccountManagementService(db.session, User).create_account(
            'analytics-export-admin', 'long-enough-password', 'admin',
        )
        account_id = account.id
        device = Device(name='Fountain Station', location='Saint Benedict Hall', api_token_hash='unused')
        db.session.add(device)
        db.session.flush()
        db.session.add(SensorReading(
            device_id=device.id,
            timestamp=datetime(2026, 12, 8, 5, 38, tzinfo=timezone.utc),
            ph=7.2,
            tds_ppm=42.0,
            turbidity_ntu=1.5,
            validity_status='valid',
        ))
        db.session.commit()

    client = app.test_client()
    with client.session_transaction() as session:
        session['_user_id'] = str(account_id)
        session['_fresh'] = True

    analytics_data = client.get('/api/dashboard?hours=168&mode=cold')
    assert analytics_data.status_code == 200
    assert analytics_data.get_json()['dispensing']['session_count'] == 0
    assert analytics_data.get_json()['dispensing']['estimated_volume_liters'] == 0.0
    assert analytics_data.get_json()['dispensing']['bottle_equivalents'] == 0.0
    assert analytics_data.get_json()['flow_rate_ml_per_second'] == 11.0
    readings_page = client.get('/readings')
    assert readings_page.status_code == 200
    assert b'7.20</strong>' in readings_page.data
    assert b'Latest reading' in readings_page.data
    assert b'08 Dec 2026' in readings_page.data

    csv_response = client.get('/exports/readings.csv')
    assert csv_response.status_code == 200
    assert csv_response.data.startswith(b'\xef\xbb\xbf')
    csv_text = csv_response.data.decode('utf-8-sig')
    assert 'Timestamp,Station,pH,TDS (ppm),Turbidity (NTU),Status,Condition' in csv_text
    assert '"Dec 08, 2026 01:38 PM",Fountain Station' in csv_text
    assert ',Valid,Normal' in csv_text

    pdf_response = client.get('/exports/readings.pdf')
    assert pdf_response.status_code == 200
    assert pdf_response.data.startswith(b'%PDF')


def test_alerts_can_be_acknowledged_and_resolved_with_corrective_notes():
    from aquaguard.models import Alert, Device

    class AlertWorkflowConfig:
        SECRET_KEY = 'alert-workflow-test-secret'
        DATABASE_URL = 'sqlite:///:memory:'
        WTF_CSRF_ENABLED = False

        @classmethod
        def validate(cls):
            pass

    app = create_app(AlertWorkflowConfig)
    with app.app_context():
        device = Device(name='test', location='Test Hall', api_token_hash='unused')
        db.session.add(device)
        db.session.flush()
        alert = Alert(
            device_id=device.id,
            alert_type='critical_condition',
            severity='critical',
            message='Critical reading',
            resolution_notes='Previous note from the initial review.',
        )
        db.session.add(alert)
        admin = AccountManagementService(db.session, User).create_account(
            'alert-workflow-admin', 'long-enough-password', 'admin',
        )
        alert_id = alert.id
        admin_id = admin.id
        db.session.commit()

    client = app.test_client()
    with client.session_transaction() as session:
        session['_user_id'] = str(admin_id)
        session['_fresh'] = True

    alerts_page = client.get('/alerts')
    assert alerts_page.status_code == 200
    assert b'Corrective action taken' in alerts_page.data
    assert b'class="kpi-grid"' in alerts_page.data
    assert b'class="kpi-card"' in alerts_page.data
    assert b'class="dashboard-secondary-button" type="submit">Filter' in alerts_page.data
    assert b'data-alert-row-meta' in alerts_page.data
    assert b'data-alert-severity="critical"' in alerts_page.data
    assert b'data-alert-notes="Previous note from the initial review."' in alerts_page.data
    assert b'class="alert-existing-notes" data-alert-existing-notes hidden' in alerts_page.data
    assert b'class="alert-entry-actions"' in alerts_page.data
    assert b'class="alert-resolution-notes"' not in alerts_page.data

    acknowledged = client.post(
        f'/alerts/{alert_id}/update',
        data={'status': 'acknowledged', 'resolution_notes': 'Closed valve and inspected filter.'},
    )
    assert acknowledged.status_code == 302
    with app.app_context():
        saved = Alert.query.get(alert_id)
        assert saved.status == 'acknowledged'
        assert saved.acknowledged_by == admin_id
        assert saved.resolution_notes == 'Closed valve and inspected filter.'

    alert_page_after_update = client.get('/alerts')
    assert b'id="flash-layer"' in alert_page_after_update.data
    assert b'Alert updated.' in alert_page_after_update.data

    resolved = client.post(
        f'/alerts/{alert_id}/update',
        data={'status': 'resolved', 'resolution_notes': 'Replaced cartridge and verified readings.'},
    )
    assert resolved.status_code == 302
    with app.app_context():
        saved = Alert.query.get(alert_id)
        assert saved.status == 'resolved'
        assert saved.resolved_by == admin_id
        assert saved.resolved_at is not None
