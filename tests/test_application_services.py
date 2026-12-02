from datetime import datetime, timezone

import pytest

from aquaguard import create_app
from aquaguard.extensions import db
from aquaguard.models import Device, Filter, FilterAssessment, MaintenanceRecord, SensorReading, User, ValveEvent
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


def test_prototype_mode_seeds_dashboard_and_kiosk_records():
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
        assert len(SensorReading.query.all()) == 8
        assert len(Filter.query.all()) == 1
        assert len(FilterAssessment.query.all()) == 1
        assert len(ValveEvent.query.all()) == 1
        latest = SensorReading.query.order_by(SensorReading.timestamp.desc()).first()
        assert latest.ph == 7.24
        assert latest.tds_ppm == 42.0
        assert latest.turbidity_ntu == 1.52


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
