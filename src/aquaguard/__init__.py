from pathlib import Path
from datetime import datetime, timedelta, timezone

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
    """Add demonstration records only when prototype mode starts with no telemetry."""
    if not app.config.get('PROTOTYPE_MODE', False):
        return

    from aquaguard.models import Device, Filter, FilterAssessment, SensorReading, ValveEvent
    from werkzeug.security import generate_password_hash

    if SensorReading.query.first():
        return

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

    active_filter = Filter.query.filter_by(device_id=device.id, status='active').first()
    if not active_filter:
        active_filter = Filter(
            id=1,
            device_id=device.id,
            filter_type='Carbon block cartridge',
            installed_at=datetime.now(timezone.utc) - timedelta(days=21),
            status='active',
        )
        db.session.add(active_filter)
        db.session.flush()

    now = datetime.now(timezone.utc)
    samples = (
        (23, 7.28, 38.0, 1.20),
        (20, 7.26, 39.0, 1.24),
        (17, 7.25, 40.0, 1.29),
        (14, 7.22, 41.0, 1.34),
        (11, 7.21, 42.0, 1.39),
        (8, 7.24, 41.5, 1.44),
        (5, 7.23, 42.0, 1.48),
        (0.033, 7.24, 42.0, 1.52),
    )
    for hours_ago, ph, tds, turbidity in samples:
        db.session.add(SensorReading(
            device_id=device.id,
            timestamp=now - timedelta(hours=hours_ago),
            ph=ph,
            tds_ppm=tds,
            turbidity_ntu=turbidity,
            validity_status='valid',
        ))

    db.session.add(FilterAssessment(
        filter_id=active_filter.id,
        timestamp=now,
        condition='Normal',
        trend_summary='TDS and turbidity are within normal ranges.',
        rule_version='AG-RULE-1.0',
    ))
    db.session.add(ValveEvent(
        device_id=device.id,
        command='open',
        requested_at=now,
        reported_state='open',
        feedback_available=True,
    ))
    db.session.commit()


def create_app(config_object=Config):
    from aquaguard.services import AccountManagementService

    app = Flask(
        __name__,
        static_folder=str(PROJECT_ROOT / 'public' / 'static'),
        static_url_path='/static',
        instance_path=str(PROJECT_ROOT / 'instance'),
    )
    app.config.from_object(config_object)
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
        """List provisioned accounts without password information."""
        from aquaguard.models import User
        for account in AccountManagementService(db.session, User).list_accounts():
            click.echo(f'{account.id}\t{account.username}\t{account.role}')

    @app.after_request
    def prevent_html_caching(response):
        if response.mimetype == 'text/html':
            response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
            response.headers['Pragma'] = 'no-cache'
        return response

    @app.context_processor
    def utility_processor():
        return {'app_name': 'AquaGuard'}

    @app.get('/health')
    def health():
        return {'status': 'ok'}

    return app
