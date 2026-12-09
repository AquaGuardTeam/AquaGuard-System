from aquaguard import create_app


def test_compiled_frontend_assets_are_served():
    client = create_app().test_client()

    for asset in (
        '/static/css/app.css',
        '/static/css/dashboard.css',
        '/static/css/maintenance.css',
        '/static/css/admin_users.css',
        '/static/js/dashboard.js',
        '/static/js/readings.js',
        '/static/js/maintenance.js',
        '/static/js/admin_users.js',
        '/static/js/navigation.js',
        '/static/js/flash.js',
    ):
        response = client.get(asset)
        assert response.status_code == 200, asset


# Static assets must remain readable without exposing authenticated user state.
def test_static_assets_do_not_load_authenticated_user(monkeypatch):
    app = create_app()

    def fail_if_user_loads(_user_id):
        raise AssertionError('Static asset requests must not load the current user.')

    monkeypatch.setattr(app.login_manager, '_user_callback', fail_if_user_loads)
    client = app.test_client()
    with client.session_transaction() as session:
        session['_user_id'] = '1'
        session['_fresh'] = True

    response = client.get('/static/js/admin_users.js')

    assert response.status_code == 200


def test_kiosk_is_not_served_by_flask():
    client = create_app().test_client()

    assert client.get('/kiosk').status_code == 404
    assert client.get('/static/css/kiosk.css').status_code == 404
    assert client.get('/static/js/kiosk.js').status_code == 404


def test_analytics_page_owns_charts_and_overview_stays_compact():
    from aquaguard.extensions import db
    from aquaguard.models import User
    from aquaguard.services import AccountManagementService

    class AnalyticsConfig:
        SECRET_KEY = 'analytics-layout-test-secret'
        DATABASE_URL = 'sqlite:///:memory:'
        PROTOTYPE_MODE = False
        SIMULATE_SENSOR_READINGS = False

        @classmethod
        def validate(cls):
            pass

    app = create_app(AnalyticsConfig)
    with app.app_context():
        account = AccountManagementService(db.session, User).create_account(
            'analytics-layout-admin', 'long-enough-password', 'admin',
        )
        account_id = account.id

    client = app.test_client()
    with client.session_transaction() as session:
        session['_user_id'] = str(account_id)
        session['_fresh'] = True

    overview = client.get('/')
    analytics = client.get('/analytics')
    assert overview.status_code == 200
    assert b'id="hourly-usage-bars"' not in overview.data
    assert b'id="trend-chart"' not in overview.data
    assert b'id="dispense-session-count"' in overview.data
    assert b'id="estimated-volume-served"' in overview.data
    assert b'class="overview-action"' not in overview.data
    assert analytics.status_code == 200
    assert b'id="hourly-usage-bars"' in analytics.data
    assert b'id="trend-chart"' in analytics.data
    assert b'class="overview-action"' not in analytics.data
    assert b'data-analytics-mode="room_temperature"' in analytics.data
    assert b'data-water-condition' in analytics.data
    assert b'Configure flow rate' not in analytics.data
    assert b'id="chart-tooltip"' in analytics.data


def test_readings_page_loads_its_live_refresh_module():
    from aquaguard.extensions import db
    from aquaguard.models import User
    from aquaguard.services import AccountManagementService

    class ReadingsConfig:
        SECRET_KEY = 'readings-test-secret'
        DATABASE_URL = 'sqlite:///:memory:'

        @classmethod
        def validate(cls):
            pass

    app = create_app(ReadingsConfig)
    with app.app_context():
        account = AccountManagementService(db.session, User).create_account(
            'readings-test', 'long-enough-password', 'admin',
        )
        account_id = account.id

    client = app.test_client()
    with client.session_transaction() as session:
        session['_user_id'] = str(account_id)
        session['_fresh'] = True
    response = client.get('/readings')

    assert response.status_code == 200
    assert b'/static/js/readings.js?v=3' in response.data
    assert b'class="reading-filters data-filter-toolbar"' in response.data
    assert b'class="filter-reset dashboard-secondary-button"' in response.data
    assert b'class="dashboard-secondary-button" type="button" id="reading-previous"' in response.data


def test_readings_page_shows_records_older_than_24_hours():
    from datetime import datetime, timedelta, timezone
    from aquaguard.extensions import db
    from aquaguard.models import Device, SensorReading, User
    from aquaguard.services import AccountManagementService

    class HistoricalReadingsConfig:
        SECRET_KEY = 'historical-readings-test-secret'
        DATABASE_URL = 'sqlite:///:memory:'

        @classmethod
        def validate(cls):
            pass

    app = create_app(HistoricalReadingsConfig)
    with app.app_context():
        account = AccountManagementService(db.session, User).create_account(
            'historical-readings-test', 'long-enough-password', 'admin',
        )
        device = Device(name='test-fountain', location='Test Hall', api_token_hash='unused')
        db.session.add(device)
        db.session.flush()
        db.session.add(SensorReading(
            device_id=device.id,
            timestamp=datetime.now(timezone.utc) - timedelta(days=3),
            ph=7.25,
            tds_ppm=42,
            turbidity_ntu=1.2,
            validity_status='valid',
        ))
        db.session.commit()
        account_id = account.id

    client = app.test_client()
    with client.session_transaction() as session:
        session['_user_id'] = str(account_id)
        session['_fresh'] = True

    response = client.get('/readings')
    history_response = client.get('/api/readings/history?hours=0')

    assert response.status_code == 200
    assert b'<td><strong>7.25</strong></td>' in response.data
    assert b'id="reading-empty" hidden' in response.data
    assert history_response.status_code == 200
    assert len(history_response.get_json()) == 1
    assert history_response.get_json()[0]['ph'] == 7.25


# This checks rendered filter state and work-log data, not just HTML presence.
def test_maintenance_page_shows_work_log_and_filter_state():
    from aquaguard.extensions import db
    from aquaguard.models import FilterAssessment, User
    from aquaguard.services import AccountManagementService, MaintenanceService
    from datetime import datetime, timezone

    class MaintenanceConfig:
        SECRET_KEY = 'maintenance-test-secret'
        DATABASE_URL = 'sqlite:///:memory:'
        WTF_CSRF_ENABLED = False

        @classmethod
        def validate(cls):
            pass

    app = create_app(MaintenanceConfig)
    with app.app_context():
        account = AccountManagementService(db.session, User).create_account(
            'maintenance-test', 'long-enough-password', 'admin',
        )
        account_id = account.id
        from aquaguard.models import Device
        device = Device(name='test-fountain', location='Test Hall', api_token_hash='unused')
        db.session.add(device)
        db.session.flush()
        filter_record = MaintenanceService(db.session).register_filter(
            device.id, 'Carbon filter', datetime.now(timezone.utc),
        )
        MaintenanceService(db.session).record_service(
            filter_record.id, 'Inspection', datetime.now(timezone.utc), 'Cartridge secure',
            recorded_by=account_id,
        )
        db.session.add(FilterAssessment(
            filter_id=filter_record.id,
            timestamp=datetime.now(timezone.utc),
            condition='Warning',
            trend_summary='Turbidity trend needs review.',
            rule_version='test',
        ))
        db.session.commit()

    client = app.test_client()
    with client.session_transaction() as session:
        session['_user_id'] = str(account_id)
        session['_fresh'] = True
    response = client.get('/maintenance')

    assert response.status_code == 200
    assert b'/static/css/maintenance.css?v=21' in response.data
    assert b'id="flash-layer"' in response.data
    assert b'data-flash-message' not in response.data
    assert b'Active filters' in response.data
    assert b'Record service' in response.data
    assert b'id="service-dialog"' in response.data
    assert b'data-open-service' in response.data
    assert b'id="register-filter-dialog"' in response.data
    assert b'data-open-register-filter' in response.data
    assert b'class="equipment-configuration-card"' in response.data
    assert b'class="register-filter-details"' not in response.data
    assert b'data-open-kiosk-maintenance' in response.data
    assert b'id="kiosk-maintenance-dialog"' in response.data
    assert b'class="inspection-progress ' in response.data
    assert b'role="progressbar" aria-label="Inspection interval elapsed"' in response.data
    assert b'data-submit-label>Register filter' in response.data
    assert b'Review advised' in response.data
    assert b'30 days left' in response.data
    assert b'Work performed' in response.data
    assert b'Carbon filter' in response.data
    assert b'maintenance-test' in response.data
    assert b'data-filter-details-url="/api/maintenance/filters/' in response.data

    details = client.get(f'/api/maintenance/filters/{filter_record.id}')
    assert details.status_code == 200
    details_data = details.get_json()
    assert details_data['filter_type'] == 'Carbon filter'
    assert details_data['days_active'] == 0
    assert details_data['summary'] == 'Turbidity trend needs review.'
    assert details_data['service_logs'][0]['action'] == 'Inspection'
    assert details_data['service_logs'][0]['recorded_by'] == 'maintenance-test'

    response = client.post('/maintenance', data={'form_action': 'service'})
    assert response.status_code == 200
    assert b'data-reopen="true"' in response.data
    assert b'Complete the filter, action, and date fields.' in response.data


def test_maintenance_filter_registration_preserves_errors_and_redirects_after_save():
    from datetime import datetime, timezone

    from aquaguard.extensions import db
    from aquaguard.models import Device, Filter, User
    from aquaguard.services import AccountManagementService

    class MaintenanceConfig:
        SECRET_KEY = 'maintenance-registration-test-secret'
        DATABASE_URL = 'sqlite:///:memory:'
        WTF_CSRF_ENABLED = False

        @classmethod
        def validate(cls):
            pass

    app = create_app(MaintenanceConfig)
    with app.app_context():
        account = AccountManagementService(db.session, User).create_account(
            'registration-admin', 'long-enough-password', 'admin',
        )
        account_id = account.id
        db.session.add(Device(name='registration-fountain', location='Test Hall', api_token_hash='unused'))
        db.session.commit()

    client = app.test_client()
    with client.session_transaction() as session:
        session['_user_id'] = str(account_id)
        session['_fresh'] = True

    response = client.post('/maintenance', data={
        'form_action': 'register_filter',
        'filter_type': 'Carbon block cartridge',
        'installed_at': 'invalid-date',
    })
    assert response.status_code == 200
    assert b'id="register-filter-dialog"' in response.data
    assert b'data-reopen="true"' in response.data
    assert b'value="Carbon block cartridge"' in response.data
    assert b'Enter a valid installation date.' in response.data

    response = client.post('/maintenance', data={
        'form_action': 'register_filter',
        'filter_type': 'Carbon block cartridge',
        'installed_at': datetime.now(timezone.utc).date().isoformat(),
    })
    assert response.status_code == 302
    assert response.headers['Location'] == '/maintenance'
    response = client.get(response.headers['Location'])
    assert response.status_code == 200
    assert b'Filter registration saved.' in response.data
    assert b'data-flash-message' in response.data
    with app.app_context():
        assert len(Filter.query.all()) == 1


def test_accounts_page_confirms_and_deletes_staff_account():
    from aquaguard.extensions import db
    from aquaguard.models import User
    from aquaguard.services import AccountManagementService

    class AccountsConfig:
        SECRET_KEY = 'accounts-test-secret'
        DATABASE_URL = 'sqlite:///:memory:'
        WTF_CSRF_ENABLED = False

        @classmethod
        def validate(cls):
            pass

    app = create_app(AccountsConfig)
    with app.app_context():
        super_admin = AccountManagementService(db.session, User).create_account(
            'accounts-root', 'long-enough-password', 'super_admin',
        )
        staff = AccountManagementService(db.session, User).create_account(
            'accounts-staff', 'long-enough-password', 'maintenance',
        )
        super_admin_id = super_admin.id
        staff_id = staff.id

    client = app.test_client()
    with client.session_transaction() as session:
        session['_user_id'] = str(super_admin_id)
        session['_fresh'] = True

    response = client.get('/admin/users')
    assert response.status_code == 200
    assert b'Account directory' in response.data
    assert b'Administrators' in response.data
    assert b'Maintenance staff' in response.data
    assert b'delete-account-dialog' in response.data
    assert b'accounts-staff' in response.data
    assert b'class="account-menu-trigger"' in response.data
    assert b'class="password-status ' in response.data

    response = client.post('/admin/users', data={
        'form_action': 'delete_user',
        'user_id': str(staff_id),
    }, follow_redirects=False)
    assert response.status_code == 302
    assert response.headers['Location'] == '/admin/users'
    response = client.get(response.headers['Location'])
    assert response.status_code == 200
    assert b'accounts-staff was deleted.' in response.data
    with app.app_context():
        assert User.query.get(staff_id) is None
