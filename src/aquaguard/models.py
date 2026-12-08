from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from aquaguard import login_manager
from aquaguard.extensions import Column, Model, db


def _now():
    # Use timezone-aware UTC timestamps for new records.
    return datetime.now(timezone.utc)


class Device(Model):
    # Store kiosk device identity and dispensing configuration.
    __table__ = 'devices'
    __columns__ = ('id', 'name', 'location', 'api_token_hash', 'status', 'created_at', 'kiosk_maintenance_mode', 'flow_rate_ml_per_second')
    __datetime_fields__ = ('created_at',)
    __boolean_fields__ = ('kiosk_maintenance_mode',)
    __defaults__ = {'status': lambda: 'online', 'created_at': _now, 'kiosk_maintenance_mode': lambda: False, 'flow_rate_ml_per_second': lambda: 0.0}

    id = Column('id')
    name = Column('name')
    location = Column('location')
    api_token_hash = Column('api_token_hash')
    status = Column('status')
    created_at = Column('created_at')
    kiosk_maintenance_mode = Column('kiosk_maintenance_mode')
    flow_rate_ml_per_second = Column('flow_rate_ml_per_second')


class SensorReading(Model):
    # Store a sensor sample and whether it is eligible for condition analysis.
    __table__ = 'sensor_readings'
    __columns__ = ('id', 'device_id', 'timestamp', 'ph', 'tds_ppm', 'turbidity_ntu', 'validity_status', 'source_id')
    __datetime_fields__ = ('timestamp',)
    __defaults__ = {'timestamp': _now, 'validity_status': lambda: 'valid'}

    id = Column('id')
    device_id = Column('device_id')
    timestamp = Column('timestamp')
    ph = Column('ph')
    tds_ppm = Column('tds_ppm')
    turbidity_ntu = Column('turbidity_ntu')
    validity_status = Column('validity_status')
    source_id = Column('source_id')


class Filter(Model):
    # Represent the lifecycle of an installed filter.
    __table__ = 'filters'
    __columns__ = ('id', 'device_id', 'filter_type', 'installed_at', 'replaced_at', 'status')
    __datetime_fields__ = ('installed_at', 'replaced_at')
    __defaults__ = {'replaced_at': lambda: None, 'status': lambda: 'active'}

    id = Column('id')
    device_id = Column('device_id')
    filter_type = Column('filter_type')
    installed_at = Column('installed_at')
    replaced_at = Column('replaced_at')
    status = Column('status')


class MaintenanceRecord(Model):
    # Record filter service history and who performed it.
    __table__ = 'maintenance_records'
    __columns__ = ('id', 'filter_id', 'event_date', 'action', 'notes', 'recorded_by')
    __datetime_fields__ = ('event_date',)
    __defaults__ = {'notes': lambda: None, 'recorded_by': lambda: None}

    id = Column('id')
    filter_id = Column('filter_id')
    event_date = Column('event_date')
    action = Column('action')
    notes = Column('notes')
    recorded_by = Column('recorded_by')


class FilterAssessment(Model):
    # Store a filter-condition assessment and its rule version.
    __table__ = 'filter_assessments'
    __columns__ = ('id', 'filter_id', 'timestamp', 'condition', 'trend_summary', 'rule_version')
    __datetime_fields__ = ('timestamp',)
    __defaults__ = {'timestamp': _now}

    id = Column('id')
    filter_id = Column('filter_id')
    timestamp = Column('timestamp')
    condition = Column('condition')
    trend_summary = Column('trend_summary')
    rule_version = Column('rule_version')


class Alert(Model):
    # Track an unresolved or resolved monitoring alert.
    __table__ = 'alerts'
    __columns__ = ('id', 'device_id', 'reading_id', 'alert_type', 'severity', 'message', 'created_at', 'status', 'acknowledged_at', 'acknowledged_by', 'resolved_at', 'resolved_by', 'resolution_notes')
    __datetime_fields__ = ('created_at', 'acknowledged_at', 'resolved_at')
    __defaults__ = {'reading_id': lambda: None, 'created_at': _now, 'status': lambda: 'open'}

    id = Column('id')
    device_id = Column('device_id')
    reading_id = Column('reading_id')
    alert_type = Column('alert_type')
    severity = Column('severity')
    message = Column('message')
    created_at = Column('created_at')
    status = Column('status')
    acknowledged_at = Column('acknowledged_at')
    acknowledged_by = Column('acknowledged_by')
    resolved_at = Column('resolved_at')
    resolved_by = Column('resolved_by')
    resolution_notes = Column('resolution_notes')


class ValveEvent(Model):
    # Record valve commands and optional device feedback.
    __table__ = 'valve_events'
    __columns__ = (
        'id', 'device_id', 'user_id', 'command', 'requested_at',
        'reported_state', 'feedback_available',
    )
    __datetime_fields__ = ('requested_at',)
    __boolean_fields__ = ('feedback_available',)
    __defaults__ = {
        'user_id': lambda: None,
        'requested_at': _now,
        'feedback_available': lambda: False,
    }

    id = Column('id')
    device_id = Column('device_id')
    user_id = Column('user_id')
    command = Column('command')
    requested_at = Column('requested_at')
    reported_state = Column('reported_state')
    feedback_available = Column('feedback_available')


class DispensingEvent(Model):
    # Record completed or requested water-dispensing sessions.
    __table__ = 'dispensing_events'
    __columns__ = (
        'id', 'device_id', 'mode', 'requested_at', 'started_at', 'completed_at',
        'duration_seconds', 'volume_liters', 'source_id', 'reported_state', 'feedback_available',
    )
    __datetime_fields__ = ('requested_at', 'started_at', 'completed_at')
    __boolean_fields__ = ('feedback_available',)
    __defaults__ = {
        'requested_at': _now,
        'reported_state': lambda: 'requested',
        'feedback_available': lambda: False,
    }

    id = Column('id')
    device_id = Column('device_id')
    mode = Column('mode')
    requested_at = Column('requested_at')
    started_at = Column('started_at')
    completed_at = Column('completed_at')
    duration_seconds = Column('duration_seconds')
    volume_liters = Column('volume_liters')
    source_id = Column('source_id')
    reported_state = Column('reported_state')
    feedback_available = Column('feedback_available')


class User(Model, UserMixin):
    # Store staff authentication and role information.
    __table__ = 'users'
    __columns__ = (
        'id', 'username', 'password_hash', 'role', 'created_at',
        'is_active', 'must_change_password', 'last_login_at',
    )
    __datetime_fields__ = ('created_at', 'last_login_at')
    __boolean_fields__ = ('is_active', 'must_change_password')
    __defaults__ = {
        'role': lambda: 'viewer',
        'created_at': _now,
        'is_active': lambda: True,
        'must_change_password': lambda: False,
    }

    id = Column('id')
    username = Column('username')
    password_hash = Column('password_hash')
    role = Column('role')
    created_at = Column('created_at')
    is_active = Column('is_active')
    must_change_password = Column('must_change_password')
    last_login_at = Column('last_login_at')

    def set_password(self, password):
        # Hash passwords before they are saved.
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        # Check a supplied password against the stored hash.
        return check_password_hash(self.password_hash, password)

    @property
    def is_administrator(self):
        # Only active staff roles can access administrator features.
        return self.is_active and self.role in ('super_admin', 'admin', 'maintenance')

    @property
    def is_super_admin(self):
        # Separate super-admin-only account management from ordinary staff.
        return self.is_active and self.role == 'super_admin'

    @property
    def is_authenticated(self):
        # Inactive accounts no longer count as authenticated.
        return self.is_active


@login_manager.user_loader
def load_user(user_id):
    # Resolve Flask-Login sessions back to an active user record.
    return db.session.get(User, int(user_id))
