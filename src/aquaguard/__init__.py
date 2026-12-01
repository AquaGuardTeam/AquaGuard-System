from pathlib import Path

from flask import Flask
from flask_login import LoginManager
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
