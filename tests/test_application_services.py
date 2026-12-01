from datetime import datetime, timezone

import pytest

from aquaguard import create_app
from aquaguard.extensions import db
from aquaguard.models import Device, Filter, MaintenanceRecord, User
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
