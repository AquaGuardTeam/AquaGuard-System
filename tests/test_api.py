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


def test_kiosk_dispensing_and_stop_workflow():
    app = create_app()
    client = app.test_client()
    client.get('/kiosk')
    dispense = client.post('/api/control/dispensing', json={'mode': 'cold'})
    assert dispense.status_code == 201
    stop = client.post('/api/control/dispensing/stop')
    assert stop.status_code == 200


def test_kiosk_stop_endpoint_is_session_bound():
    app = create_app()
    client = app.test_client()
    response = client.post('/api/control/dispensing/stop')
    assert response.status_code == 403


def test_room_and_cold_modes_are_only_accepted_modes():
    app = create_app()
    client = app.test_client()
    client.get('/kiosk')

    cold = client.post('/api/control/dispensing', json={'mode': 'cold'})
    assert cold.status_code == 201

    invalid = client.post('/api/control/dispensing', json={'mode': 'hot'})
    assert invalid.status_code == 400
