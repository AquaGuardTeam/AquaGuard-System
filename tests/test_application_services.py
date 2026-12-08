from datetime import datetime, timezone
from pathlib import Path

import pytest

from aquaguard import create_app
from aquaguard.extensions import db
from aquaguard.models import (
    Alert, Device, DispensingEvent, Filter, FilterAssessment, MaintenanceRecord,
    SensorReading, User, ValveEvent,
)
from aquaguard.services import AccountManagementService, MaintenanceService


class TestConfig:
    SECRET_KEY = 'test-secret'
    DATABASE_URL = 'sqlite:///:memory:'

    @classmethod
    def validate(cls):
        pass


@pytest.fixture
def app_context():
    app = create_app(TestConfig)
    with app.app_context():
        yield
        db.session.remove()
        db.drop_all()


def test_account_service_creates_accounts_and_rejects_duplicate_username(app_context):
    service = AccountManagementService(db.session, User)

    account = service.create_account('test-admin', 'long-enough-password', 'admin')

    assert account.username == 'test-admin'
    assert service.list_accounts() == [account]
    with pytest.raises(ValueError, match='already exists'):
        service.create_account('test-admin', 'another-long-password', 'admin')


def test_account_service_deletes_unreferenced_account_and_protects_self(app_context):
    service = AccountManagementService(db.session, User)
    administrator = service.create_account('test-admin', 'long-enough-password', 'admin')
    staff = service.create_account('test-staff', 'long-enough-password', 'maintenance')

    deleted = service.delete_account(staff.id, administrator.id)

    assert deleted.username == 'test-staff'
    assert User.query.get(staff.id) is None
    with pytest.raises(ValueError, match='own account'):
        service.delete_account(administrator.id, administrator.id)


def test_account_service_preserves_accounts_referenced_by_audit_history(app_context):
    service = AccountManagementService(db.session, User)
    administrator = service.create_account('test-admin', 'long-enough-password', 'admin')
    staff = service.create_account('test-staff', 'long-enough-password', 'maintenance')
    device = Device(name='test', location='test', api_token_hash='unused')
    db.session.add(device)
    db.session.flush()
    filter_record = MaintenanceService(db.session).register_filter(
        device.id, 'Test cartridge', datetime.now(timezone.utc),
    )
    MaintenanceService(db.session).record_service(
        filter_record.id, 'Inspection', datetime.now(timezone.utc),
        'Tested', recorded_by=staff.id,
    )

    with pytest.raises(ValueError, match='audit history'):
        service.delete_account(staff.id, administrator.id)
    assert User.query.get(staff.id) is not None


def test_account_service_cannot_delete_the_last_super_administrator(app_context):
    service = AccountManagementService(db.session, User)
    super_admin = User(username='only-root', role='super_admin')
    super_admin.set_password('long-enough-password')
    administrator = service.create_account('test-admin', 'long-enough-password', 'admin')
    db.session.add(super_admin)
    db.session.commit()

    with pytest.raises(ValueError, match='last super administrator'):
        service.delete_account(super_admin.id, administrator.id)
    assert User.query.get(super_admin.id) is not None


def test_account_service_updates_role_status_and_requires_temporary_password_change(app_context):
    service = AccountManagementService(db.session, User)
    administrator = service.create_account('test-admin', 'long-enough-password', 'admin')
    staff = service.create_account(
        'test-staff', 'temporary-password', 'maintenance', must_change_password=True,
    )

    updated = service.update_role(staff.id, 'admin', administrator.id)
    assert updated.role == 'admin'
    assert updated.must_change_password is True

    updated = service.set_account_active(staff.id, False, administrator.id)
    assert updated.is_active is False
    with pytest.raises(ValueError, match='own account'):
        service.set_account_active(administrator.id, False, administrator.id)

    service.set_account_active(staff.id, True, administrator.id)
    service.reset_password(staff.id, 'another-temporary-password', administrator.id)
    assert User.query.get(staff.id).must_change_password is True
    service.change_password(staff.id, 'a-new-permanent-password', 'a-new-permanent-password')
    assert User.query.get(staff.id).must_change_password is False


# Apply the migration against an existing schema to catch upgrade-only failures.
def test_local_sqlite_applies_account_access_migration_to_existing_schema(tmp_path):
    import sqlite3

    database_path = tmp_path / 'existing-aquaguard.db'
    connection = sqlite3.connect(database_path)
    migration = Path(__file__).resolve().parents[1] / 'migrations' / '0001_initial.sql'
    connection.executescript(migration.read_text(encoding='utf-8'))
    connection.close()

    class ExistingDatabaseConfig:
        SECRET_KEY = 'existing-database-test-secret'
        DATABASE_URL = f'sqlite:///{database_path.as_posix()}'
        PROTOTYPE_MODE = False

        @classmethod
        def validate(cls):
            pass

    app = create_app(ExistingDatabaseConfig)
    with app.app_context():
        account = User(username='existing-user', role='admin')
        account.set_password('long-enough-password')
        db.session.add(account)
        db.session.commit()
        persisted = User.query.get(account.id)

    assert persisted.is_active is True
    assert persisted.must_change_password is False


def test_maintenance_service_replaces_previous_active_filter(app_context):
    device = Device(name='test', location='test', api_token_hash='unused')
    db.session.add(device)
    db.session.flush()
    first = MaintenanceService(db.session).register_filter(
        device.id, 'First cartridge', datetime.now(timezone.utc),
    )

    second = MaintenanceService(db.session).register_filter(
        device.id, 'Replacement cartridge', datetime.now(timezone.utc),
    )

    assert Filter.query.get(first.id).status == 'replaced'
    assert Filter.query.get(second.id).status == 'active'


# Prototype data must work independently from real production records.
def test_prototype_mode_seeds_dashboard_and_kiosk_records():
    from aquaguard import _seed_prototype_data

    class PrototypeConfig:
        SECRET_KEY = 'prototype-test-secret'
        DATABASE_URL = 'sqlite:///:memory:'
        PROTOTYPE_MODE = True
        DEVICE_API_TOKEN = None
        SUPER_ADMIN_USERNAME = None
        SUPER_ADMIN_PASSWORD = None

        @classmethod
        def validate(cls):
            pass

    app = create_app(PrototypeConfig)
    with app.app_context():
        assert len(Device.query.all()) == 1
        assert len(SensorReading.query.all()) >= 700
        assert any(row.validity_status == 'invalid' for row in SensorReading.query.all())
        assert len(Filter.query.all()) == 3
        assert len(FilterAssessment.query.all()) == 3
        assert len(MaintenanceRecord.query.all()) == 4
        assert len(Alert.query.all()) == 4
        assert len(DispensingEvent.query.all()) == 42
        assert len(ValveEvent.query.all()) == 5
        assert len(User.query.all()) == 1
        latest = SensorReading.query.order_by(SensorReading.timestamp.desc()).first()
        assert 6.5 <= latest.ph <= 8.5
        assert latest.tds_ppm < 50
        assert latest.turbidity_ntu < 5
        assert Device.query.first().flow_rate_ml_per_second == 11.0
        record_counts = (
            len(SensorReading.query.all()),
            len(Filter.query.all()),
            len(FilterAssessment.query.all()),
            len(MaintenanceRecord.query.all()),
            len(Alert.query.all()),
            len(DispensingEvent.query.all()),
            len(ValveEvent.query.all()),
            len(User.query.all()),
        )
        _seed_prototype_data(app)
        assert record_counts == (
            len(SensorReading.query.all()),
            len(Filter.query.all()),
            len(FilterAssessment.query.all()),
            len(MaintenanceRecord.query.all()),
            len(Alert.query.all()),
            len(DispensingEvent.query.all()),
            len(ValveEvent.query.all()),
            len(User.query.all()),
        )


def test_non_prototype_mode_does_not_seed_demonstration_data():
    class LiveConfig:
        SECRET_KEY = 'prototype-test-secret'
        DATABASE_URL = 'sqlite:///:memory:'
        PROTOTYPE_MODE = False
        DEVICE_API_TOKEN = None
        SUPER_ADMIN_USERNAME = None
        SUPER_ADMIN_PASSWORD = None

        @classmethod
        def validate(cls):
            pass

    app = create_app(LiveConfig)
    with app.app_context():
        assert Device.query.all() == []
        assert SensorReading.query.all() == []
        assert User.query.all() == []


# The isolated prototype database prevents demo rows from reaching live storage.
def test_prototype_mode_uses_a_separate_database_from_real_records(tmp_path):
    live_database = tmp_path / 'aquaguard-live.db'
    prototype_database = tmp_path / 'aquaguard-prototype.db'

    class LiveConfig:
        SECRET_KEY = 'prototype-isolation-test-secret'
        DATABASE_URL = f'sqlite:///{live_database.as_posix()}'
        PROTOTYPE_MODE = False
        SIMULATE_SENSOR_READINGS = False

        @classmethod
        def validate(cls):
            pass

    class PrototypeConfig:
        SECRET_KEY = 'prototype-isolation-test-secret'
        DATABASE_URL = f'sqlite:///{live_database.as_posix()}'
        PROTOTYPE_DATABASE_URL = f'sqlite:///{prototype_database.as_posix()}'
        PROTOTYPE_MODE = True
        SIMULATE_SENSOR_READINGS = True

        @classmethod
        def validate(cls):
            pass

    live_app = create_app(LiveConfig)
    with live_app.app_context():
        live_device = Device(
            name='real-fountain', location='Real Hall', api_token_hash='real-token-hash',
        )
        db.session.add(live_device)
        db.session.flush()
        db.session.add(SensorReading(
            device_id=live_device.id,
            timestamp=datetime.now(timezone.utc),
            ph=7.1,
            tds_ppm=30.0,
            turbidity_ntu=1.0,
            validity_status='valid',
        ))
        db.session.commit()

    prototype_app = create_app(PrototypeConfig)
    with prototype_app.app_context():
        assert len(Device.query.all()) == 1
        assert Device.query.first().name == 'SBH-Fountain-01'
        assert len(SensorReading.query.all()) >= 700

    live_app_after_prototype = create_app(LiveConfig)
    with live_app_after_prototype.app_context():
        assert len(Device.query.all()) == 1
        assert Device.query.first().name == 'real-fountain'
        assert len(SensorReading.query.all()) == 1


def test_maintenance_service_marks_replaced_filter_and_records_service(app_context):
    device = Device(name='test', location='test', api_token_hash='unused')
    db.session.add(device)
    db.session.flush()
    filter_record = MaintenanceService(db.session).register_filter(
        device.id, 'Test cartridge', datetime.now(timezone.utc),
    )

    service_record = MaintenanceService(db.session).record_service(
        filter_record.id, 'Replaced', datetime.now(timezone.utc), 'Routine replacement',
    )

    assert isinstance(service_record, MaintenanceRecord)
    persisted_filter = Filter.query.get(filter_record.id)
    assert persisted_filter.status == 'replaced'
    assert persisted_filter.replaced_at is not None
