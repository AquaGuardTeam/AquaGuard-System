from pathlib import Path
from datetime import datetime, timedelta, timezone
import math
import secrets

from flask import Flask, jsonify, redirect, request, url_for
from flask_login import LoginManager, current_user
from flask_wtf import CSRFProtect
import click
from dotenv import load_dotenv

load_dotenv()

from aquaguard.config import Config
from aquaguard.extensions import db

csrf = CSRFProtect()

login_manager = LoginManager()
login_manager.login_view = 'web.login'

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _seed_prototype_data(app):
    # Fill only missing demonstration records so prototype runs stay usable.
    """Fill missing demonstration data in the isolated prototype database."""
    if not app.config.get('PROTOTYPE_MODE', False):
        return

    from aquaguard.models import (
        Alert, Device, DispensingEvent, Filter, FilterAssessment,
        MaintenanceRecord, SensorReading, User, ValveEvent,
    )
    from werkzeug.security import generate_password_hash

    now = datetime.now(timezone.utc)
    device = Device.query.first()
    if not device:
        token = app.config.get('DEVICE_API_TOKEN') or 'prototype-local-device-token'
        device = Device(
            id=1,
            name='SBH-Fountain-01',
            location='Saint Benedict Hall',
            api_token_hash=generate_password_hash(token),
            status='online',
        )
        db.session.add(device)
        db.session.flush()
    if not device.flow_rate_ml_per_second:
        device.flow_rate_ml_per_second = 11.0
        device.kiosk_maintenance_mode = False
        db.session.add(device)

    demo_maintenance_user = User.query.filter_by(username='maintenance.demo').first()
    if not demo_maintenance_user:
        demo_maintenance_user = User(
            username='maintenance.demo',
            role='maintenance',
            created_at=now - timedelta(days=120),
            last_login_at=now - timedelta(hours=7),
            must_change_password=True,
        )
        demo_maintenance_user.set_password(secrets.token_urlsafe(32))
        db.session.add(demo_maintenance_user)
        db.session.flush()

    filters = Filter.query.filter_by(device_id=device.id).all()
    active_filter = Filter.query.filter_by(device_id=device.id, status='active').first()
    if len(filters) < 3:
        historical_filters = (
            ('Sediment pre-filter', 92, 47),
            ('Carbon block cartridge', 47, 21),
        )
        needed_history_count = max(0, 3 - len(filters) - (0 if active_filter else 1))
        for filter_type, installed_days_ago, replaced_days_ago in historical_filters:
            if needed_history_count <= 0:
                break
            db.session.add(Filter(
                device_id=device.id,
                filter_type=filter_type,
                installed_at=now - timedelta(days=installed_days_ago),
                replaced_at=now - timedelta(days=replaced_days_ago),
                status='replaced',
            ))
            needed_history_count -= 1

    if not active_filter:
        active_filter = Filter(
            id=1,
            device_id=device.id,
            filter_type='Carbon block cartridge',
            installed_at=now - timedelta(days=21),
            status='active',
        )
        db.session.add(active_filter)
    db.session.flush()

    readings = SensorReading.query.filter_by(device_id=device.id).all()
    reading_offsets = (
        (250, 6.32, 43.8, 1.72, 'valid'),
        (180, 7.18, 56.4, 2.08, 'valid'),
        (96, 7.29, 43.1, 5.62, 'valid'),
        (320, 9.18, 61.2, 6.4, 'invalid'),
    )
    if len(readings) < 500:
        for hours_ago in range(720, -1, -1):
            timestamp = now - timedelta(hours=hours_ago)
            nearby_reading = False
            for reading in readings:
                reading_timestamp = reading.timestamp
                if reading_timestamp.tzinfo is None:
                    reading_timestamp = reading_timestamp.replace(tzinfo=timezone.utc)
                else:
                    reading_timestamp = reading_timestamp.astimezone(timezone.utc)
                if abs((reading_timestamp - timestamp).total_seconds()) < 900:
                    nearby_reading = True
                    break
            if nearby_reading:
                continue
            anomaly = next((sample for sample in reading_offsets if sample[0] == hours_ago), None)
            if anomaly:
                _, ph, tds, turbidity, validity = anomaly
            else:
                ph = round(7.24 + 0.10 * math.sin(hours_ago / 19) + 0.035 * math.cos(hours_ago / 7), 2)
                tds = round(40.2 + 3.5 * math.sin(hours_ago / 27) + 1.1 * math.cos(hours_ago / 6), 1)
                turbidity = round(1.38 + 0.28 * math.sin(hours_ago / 23) + 0.10 * math.cos(hours_ago / 5), 2)
                validity = 'valid'
            db.session.add(SensorReading(
                device_id=device.id,
                timestamp=timestamp,
                ph=ph,
                tds_ppm=tds,
                turbidity_ntu=turbidity,
                validity_status=validity,
            ))
    db.session.flush()
    readings = SensorReading.query.filter_by(device_id=device.id).all()

    assessments = FilterAssessment.query.filter_by(filter_id=active_filter.id).all()
    existing_summaries = {item.trend_summary for item in assessments}
    assessment_count = len(assessments)
    for days_ago, condition, summary in (
        (18, 'Warning', 'TDS briefly exceeded the operating reference; follow-up readings returned to range.'),
        (7, 'Normal', 'pH, TDS, and turbidity were within normal operating limits.'),
        (0, 'Normal', 'Latest post-filtration readings are within normal operating limits.'),
    ):
        if summary in existing_summaries:
            continue
        if assessment_count >= 3:
            break
        assessment_count += 1
        existing_summaries.add(summary)
        db.session.add(FilterAssessment(
            filter_id=active_filter.id,
            timestamp=now - timedelta(days=days_ago),
            condition=condition,
            trend_summary=summary,
            rule_version='AG-PROTOTYPE-1.0',
        ))

    filters = Filter.query.filter_by(device_id=device.id).order_by(Filter.installed_at.asc()).all()
    maintenance_records = [
        record for filter_record in filters
        for record in MaintenanceRecord.query.filter_by(filter_id=filter_record.id).all()
    ]
    maintenance_record_count = len(maintenance_records)
    prior_filters = [item for item in filters if item.id != active_filter.id]
    maintenance_specs = (
        (prior_filters[0] if prior_filters else active_filter, 'Installed', 92,
         'Sediment pre-filter installed during scheduled service.'),
        (prior_filters[-1] if prior_filters else active_filter, 'Installed', 47,
         'Carbon block cartridge installed after scheduled replacement.'),
        (prior_filters[-1] if prior_filters else active_filter, 'Replaced', 21,
         'Cartridge replaced during routine service; flow and seal checked.'),
        (active_filter, 'Inspection', 4,
         'Housing seal and outlet flow checked; no leakage observed.'),
    )
    existing_notes = {record.notes for record in maintenance_records}
    for filter_record, action, age_days, notes in maintenance_specs:
        if notes in existing_notes or maintenance_record_count >= 4:
            continue
        maintenance_record_count += 1
        existing_notes.add(notes)
        db.session.add(MaintenanceRecord(
            filter_id=filter_record.id,
            event_date=now - timedelta(days=age_days),
            action=action,
            notes=notes,
            recorded_by=demo_maintenance_user.id,
        ))

    alert_specs = (
        ('ph', 'warning', 'pH reading was below the normal operating range.', 'resolved', 'pH returned to range on follow-up readings.'),
        ('tds', 'warning', 'TDS reached 56.4 ppm, above the 50 ppm operating threshold.', 'resolved', 'Retest confirmed TDS below the operating threshold.'),
        ('turbidity', 'critical', 'Turbidity reached 5.62 NTU; dispensing was paused for inspection.', 'acknowledged', 'Filter housing inspected; follow-up sample requested.'),
        ('invalid', 'warning', 'Sensor sample was marked invalid and excluded from condition assessment.', 'open', None),
    )
    existing_alerts = Alert.query.filter_by(device_id=device.id).all()
    existing_messages = {item.message for item in existing_alerts}
    alert_count = len(existing_alerts)
    for kind, severity, message, status, notes in alert_specs:
        if message in existing_messages or alert_count >= 4:
            continue
        matched = next((
            reading for reading in readings
            if (kind == 'ph' and reading.ph < 6.5)
            or (kind == 'tds' and reading.tds_ppm >= 50)
            or (kind == 'turbidity' and reading.turbidity_ntu >= 5)
            or (kind == 'invalid' and reading.validity_status == 'invalid')
        ), None)
        created_at = matched.timestamp if matched else now - timedelta(days=1)
        acknowledged_at = created_at + timedelta(minutes=18) if status in ('acknowledged', 'resolved') else None
        resolved_at = created_at + timedelta(hours=1) if status == 'resolved' else None
        alert_count += 1
        existing_messages.add(message)
        db.session.add(Alert(
            device_id=device.id,
            reading_id=matched.id if matched else None,
            alert_type='invalid_reading' if kind == 'invalid' else f'{kind}_threshold',
            severity=severity,
            message=message,
            created_at=created_at,
            status=status,
            acknowledged_at=acknowledged_at,
            acknowledged_by=demo_maintenance_user.id if acknowledged_at else None,
            resolved_at=resolved_at,
            resolved_by=demo_maintenance_user.id if resolved_at else None,
            resolution_notes=notes,
        ))

    dispensing_events = DispensingEvent.query.filter_by(device_id=device.id).all()
    existing_sources = {event.source_id for event in dispensing_events}
    for index in range(42):
        source_id = f'prototype-session-{index + 1:03d}'
        if source_id in existing_sources:
            continue
        requested_at = now - timedelta(hours=(41 - index) * 7, minutes=(index * 13) % 60)
        stopped = index in (6, 17, 29, 38)
        duration_seconds = round(7.5 + (index % 8) * 1.35, 1)
        status = 'stopped' if stopped else 'completed'
        db.session.add(DispensingEvent(
            device_id=device.id,
            mode='cold' if index % 3 else 'room_temperature',
            requested_at=requested_at,
            started_at=requested_at + timedelta(seconds=1),
            completed_at=None if stopped else requested_at + timedelta(seconds=duration_seconds),
            duration_seconds=duration_seconds,
            volume_liters=None if stopped else round(duration_seconds * device.flow_rate_ml_per_second / 1000, 3),
            source_id=source_id,
            reported_state=status,
            feedback_available=True,
        ))

    valve_events = ValveEvent.query.filter_by(device_id=device.id).all()
    valve_specs = (
        ('open', 'open'), ('close', 'closed'), ('open', 'open'),
        ('close', 'closed'), ('open', 'open'),
    )
    for index, (command, state) in enumerate(valve_specs[len(valve_events):], start=len(valve_events)):
        db.session.add(ValveEvent(
            device_id=device.id,
            user_id=demo_maintenance_user.id if index == 1 else None,
            command=command,
            requested_at=now - timedelta(days=5 - index, hours=index * 2),
            reported_state=state,
            feedback_available=False,
        ))
    db.session.commit()


def create_app(config_object=Config):
    # Build the Flask app and register database, security, blueprints, and startup hooks.
    from aquaguard.services import AccountManagementService

    app = Flask(
        __name__,
        static_folder=str(PROJECT_ROOT / 'public' / 'static'),
        static_url_path='/static',
        instance_path=str(PROJECT_ROOT / 'instance'),
    )
    app.config.from_object(config_object)
    if app.config.get('PROTOTYPE_MODE', False):
        prototype_database_url = app.config.get('PROTOTYPE_DATABASE_URL')
        if not prototype_database_url:
            configured_database_url = app.config.get('DATABASE_URL', '')
            prototype_database_url = (
                configured_database_url
                if configured_database_url == 'sqlite:///:memory:'
                else 'sqlite:///aquaguard-prototype.db'
            )
        app.config['D1_GATEWAY_URL'] = None
        app.config['DATABASE_URL'] = prototype_database_url
    config_object.validate()

    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)

    from aquaguard.models import User
    from aquaguard.api import api
    from aquaguard.web import web

    app.register_blueprint(api, url_prefix='/api')
    app.register_blueprint(web)

    @app.before_request
    def require_password_change():
        # Keep staff with temporary passwords out of the rest of the application.
        if request.endpoint == 'static':
            return None
        if not current_user.is_authenticated or not current_user.must_change_password:
            return None
        if request.endpoint in ('web.change_password', 'web.logout'):
            return None
        if request.path.startswith('/api/'):
            return jsonify(error='Password change required'), 403
        return redirect(url_for('web.change_password'))

    with app.app_context():
        db.create_all()
        from aquaguard.models import User, Device
        from werkzeug.security import generate_password_hash

        known_admin = User.query.filter_by(username='admin').first()
        if known_admin and known_admin.check_password('aquaguard'):
            db.session.delete(known_admin)
            db.session.commit()

        if not User.query.first():
            username = app.config.get('SUPER_ADMIN_USERNAME')
            password = app.config.get('SUPER_ADMIN_PASSWORD')
            if username and password and len(username) >= 3 and len(password) >= 12:
                AccountManagementService(db.session, User).create_account(
                    username, password, 'super_admin',
                )

        if app.config.get('DEVICE_API_TOKEN'):
            device = Device.query.first()
            if not device:
                device = Device(name='SBH-Fountain-01', location='Saint Benedict Hall',
                                api_token_hash=generate_password_hash(app.config['DEVICE_API_TOKEN']))
                db.session.add(device)
            else:
                device.api_token_hash = generate_password_hash(app.config['DEVICE_API_TOKEN'])
                db.session.add(device)
            db.session.commit()

        _seed_prototype_data(app)

    @app.cli.command('create-user')
    @click.option('--username', prompt=True)
    @click.option('--password', prompt=True, hide_input=True, confirmation_prompt=True)
    @click.option('--role', type=click.Choice(['super_admin', 'admin', 'maintenance']), prompt=True)
    def create_user_command(username, password, role):
        # Provision a user through the trusted server terminal.
        """Provision a user through the trusted server terminal."""
        from aquaguard.models import User
        try:
            account = AccountManagementService(db.session, User).create_account(
                username, password, role,
            )
        except ValueError as error:
            raise click.ClickException(str(error)) from error
        click.echo(f'Created {role} account: {account.username}')

    @app.cli.command('list-users')
    def list_users_command():
        # List provisioned accounts without exposing password data.
        """List provisioned accounts without password information."""
        from aquaguard.models import User
        for account in AccountManagementService(db.session, User).list_accounts():
            click.echo(f'{account.id}\t{account.username}\t{account.role}')

    @app.after_request
    def prevent_html_caching(response):
        # Prevent browser back-navigation from showing stale account pages.
        if response.mimetype == 'text/html':
            response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
            response.headers['Pragma'] = 'no-cache'
        return response

    @app.context_processor
    def utility_processor():
        # Expose the small set of global status values used by templates.
        from aquaguard.models import Alert, Device, SensorReading
        latest_reading = (SensorReading.query.filter_by(validity_status='valid')
                          .order_by(SensorReading.timestamp.desc()).first())
        heartbeat_timeout = max(15, app.config.get('DEVICE_HEARTBEAT_TIMEOUT_SECONDS', 45))
        heartbeat_age = None
        if latest_reading:
            timestamp = latest_reading.timestamp
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=timezone.utc)
            heartbeat_age = max(0, (datetime.now(timezone.utc) - timestamp).total_seconds())
        prototype_simulation = (
            app.config.get('PROTOTYPE_MODE', False)
            and app.config.get('SIMULATE_SENSOR_READINGS', False)
        )
        device_status = 'online' if prototype_simulation else (
            'offline' if heartbeat_age is None or heartbeat_age > heartbeat_timeout else 'online'
        )
        unresolved_alert_count = len(
            Alert.query.filter(Alert.status != 'resolved').all()
        )
        device = Device.query.first()
        return {
            'app_name': 'AquaGuard',
            'unresolved_alert_count': unresolved_alert_count,
            'kiosk_maintenance_mode': device.kiosk_maintenance_mode if device else False,
            'global_device_status': device_status,
        }

    @app.get('/health')
    def health():
        # Return a lightweight process-health response.
        return {'status': 'ok'}

    return app
