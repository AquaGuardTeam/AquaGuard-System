from flask import Blueprint, render_template, redirect, url_for, request, flash, session
from flask_login import login_user, logout_user, login_required, current_user

from aquaguard.extensions import db
from aquaguard.models import User, Device, SensorReading, FilterAssessment, Alert, ValveEvent, Filter, MaintenanceRecord
from aquaguard.services.simulated_readings import display_condition, readings_for_display
from aquaguard.services import AccountManagementService, MaintenanceService
from datetime import datetime, timedelta, timezone

_login_failures = {}

web = Blueprint('web', __name__)


@web.route('/')
@login_required
def dashboard():
    if current_user.role == 'maintenance':
        return redirect(url_for('web.maintenance_page'))
    device = Device.query.first()
    reading = SensorReading.query.order_by(SensorReading.timestamp.desc()).first()
    assessment = FilterAssessment.query.order_by(FilterAssessment.timestamp.desc()).first()
    alerts = Alert.query.order_by(Alert.created_at.desc()).limit(5).all()
    valve_event = ValveEvent.query.order_by(ValveEvent.requested_at.desc()).first()
    active_filter = Filter.query.filter_by(status='active').first()
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    history = (SensorReading.query.filter(SensorReading.timestamp >= cutoff)
               .filter_by(validity_status='valid').order_by(SensorReading.timestamp.asc()).all())
    history = readings_for_display(history, device_id=device.id if device else None)
    reading = history[-1] if history else reading
    history_data = [{'timestamp': row.timestamp.isoformat(), 'tds_ppm': row.tds_ppm,
                     'turbidity_ntu': row.turbidity_ntu} for row in history]

    device_status = 'online'
    if not reading:
        device_status = 'offline'
    elif reading.timestamp.tzinfo is None:
        device_status = 'stale' if (datetime.now(timezone.utc).replace(tzinfo=None) - reading.timestamp).total_seconds() > 300 else 'online'
    elif (datetime.now(timezone.utc) - reading.timestamp).total_seconds() > 300:
        device_status = 'stale'

    test_data_enabled = False
    return render_template('dashboard.html', device=device, reading=reading,
                           assessment=assessment, alerts=alerts, history_data=history_data,
                           device_status=device_status, test_data_enabled=test_data_enabled,
                           condition_label=display_condition(assessment),
                           valve_event=valve_event, active_filter=active_filter)


@web.route('/login', methods=['GET', 'POST'])
def login():
    if not User.query.first():
        flash('No account is provisioned. Contact the system super administrator.', 'danger')
    if current_user.is_authenticated:
        return redirect(url_for('web.dashboard'))
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        now = datetime.now(timezone.utc)
        failures = _login_failures.get(username, [])
        failures = [attempt for attempt in failures if now - attempt < timedelta(minutes=10)]
        if len(failures) >= 5:
            flash('Too many sign-in attempts. Wait 10 minutes before trying again.', 'danger')
            return render_template('login.html')

        user = User.query.filter_by(username=username).first()
        if user and user.check_password(request.form.get('password', '')):
            if not user.is_active:
                flash('This account is inactive. Contact a system administrator.', 'danger')
                return render_template('login.html')
            _login_failures.pop(username, None)
            login_user(user)
            return redirect(url_for('web.dashboard'))
        failures.append(now)
        _login_failures[username] = failures
        flash('Incorrect username or password.', 'danger')
    return render_template('login.html')


@web.route('/readings')
@login_required
def readings_page():
    if current_user.role not in ('super_admin', 'admin'):
        return redirect(url_for('web.maintenance_page'))
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    readings = (SensorReading.query.filter(SensorReading.timestamp >= cutoff)
                .filter_by(validity_status='valid').order_by(SensorReading.timestamp.desc()).limit(200).all())
    device = Device.query.first()
    readings = readings_for_display(
        readings,
        limit=200,
        newest_first=True,
        device_id=device.id if device else None,
    )
    return render_template('readings.html', readings=readings, device=device)


@web.route('/alerts')
@login_required
def alerts_page():
    if current_user.role not in ('super_admin', 'admin'):
        return redirect(url_for('web.maintenance_page'))
    alerts = Alert.query.order_by(Alert.created_at.desc()).limit(100).all()
    return render_template('alerts.html', alerts=alerts)


@web.route('/kiosk')
def kiosk():
    session['kiosk'] = True
    device = Device.query.first()
    reading = SensorReading.query.filter_by(validity_status='valid').order_by(SensorReading.timestamp.desc()).first()
    readings = readings_for_display(
        [reading] if reading else [],
        hours=0,
        newest_first=True,
        limit=1,
        device_id=device.id if device else (reading.device_id if reading else None),
    )
    reading = readings[0] if readings else None
    assessment = FilterAssessment.query.order_by(FilterAssessment.timestamp.desc()).first()
    return render_template('kiosk.html', device=device, reading=reading, assessment=assessment)


@web.route('/admin/users', methods=['GET', 'POST'])
@login_required
def manage_users():
    if not current_user.is_super_admin:
        return redirect(url_for('web.dashboard'))

    if request.method == 'POST':
        form_action = request.form.get('form_action')
        if form_action in ('delete_user', 'update_role', 'set_account_active', 'reset_password'):
            user_id = request.form.get('user_id', type=int)
            if not user_id:
                flash('Select a valid account.', 'danger')
            elif form_action == 'update_role':
                try:
                    account = AccountManagementService(db.session, User).update_role(
                        user_id, request.form.get('role', ''), current_user.id,
                    )
                except ValueError as error:
                    flash(str(error), 'danger')
                else:
                    flash(f'{account.username} role updated.', 'success')
            elif form_action == 'set_account_active':
                active_value = request.form.get('is_active')
                if active_value not in ('true', 'false'):
                    flash('Select a valid account status.', 'danger')
                else:
                    try:
                        account = AccountManagementService(db.session, User).set_account_active(
                            user_id, active_value == 'true', current_user.id,
                        )
                    except ValueError as error:
                        flash(str(error), 'danger')
                    else:
                        status = 'activated' if account.is_active else 'deactivated'
                        flash(f'{account.username} was {status}.', 'success')
            elif form_action == 'reset_password':
                try:
                    account = AccountManagementService(db.session, User).reset_password(
                        user_id, request.form.get('password', ''), current_user.id,
                    )
                except ValueError as error:
                    flash(str(error), 'danger')
                else:
                    flash(f'Temporary password updated for {account.username}. They must change it at next login.', 'success')
            else:
                try:
                    deleted_account = AccountManagementService(db.session, User).delete_account(
                        user_id, current_user.id,
                    )
                except ValueError as error:
                    flash(str(error), 'danger')
                else:
                    flash(f'{deleted_account.username} was deleted.', 'success')
        else:
            username = request.form.get('username', '').strip()
            password = request.form.get('password', '')
            role = request.form.get('role', '')
            allowed_roles = ('admin', 'maintenance')

            if len(username) < 3:
                flash('Username must contain at least 3 characters.', 'danger')
            elif len(password) < 12:
                flash('Password must contain at least 12 characters.', 'danger')
            elif role not in allowed_roles:
                flash('Select a valid staff or user role.', 'danger')
            else:
                try:
                    account = AccountManagementService(db.session, User).create_account(
                        username, password, role, must_change_password=True,
                    )
                except ValueError as error:
                    flash(str(error), 'danger')
                else:
                    flash(f'{account.username} was created with the {role} role.', 'success')

        return redirect(url_for('web.manage_users'))

    users = User.query.order_by(User.created_at.asc()).all()
    return render_template(
        'admin_users.html',
        users=users,
        administrator_count=sum(user.role in ('admin', 'super_admin') for user in users),
        maintenance_count=sum(user.role == 'maintenance' for user in users),
        active_count=sum(user.is_active for user in users),
        inactive_count=sum(not user.is_active for user in users),
    )


@web.route('/change-password', methods=['GET', 'POST'])
@login_required
def change_password():
    if not current_user.must_change_password:
        return redirect(url_for('web.dashboard'))
    if request.method == 'POST':
        try:
            AccountManagementService(db.session, User).change_password(
                current_user.id,
                request.form.get('password', ''),
                request.form.get('password_confirmation', ''),
            )
        except ValueError as error:
            flash(str(error), 'danger')
        else:
            flash('Password updated.', 'success')
            return redirect(url_for('web.dashboard'))
    return render_template('change_password.html')


@web.route('/maintenance', methods=['GET', 'POST'])
@login_required
def maintenance_page():
    if not current_user.is_administrator:
        return redirect(url_for('web.dashboard'))
    maintenance_saved = False
    if request.method == 'POST' and request.form.get('form_action') == 'register_filter':
        filter_type = request.form.get('filter_type', '').strip()
        installed_at = request.form.get('installed_at', '').strip()
        if not filter_type or not installed_at:
            flash('Enter the filter type and installation date.', 'danger')
        else:
            try:
                installed_date = datetime.fromisoformat(installed_at)
            except ValueError:
                flash('Enter a valid installation date.', 'danger')
            else:
                device = Device.query.first()
                if not device:
                    flash('No device is configured for filter registration.', 'danger')
                else:
                    try:
                        MaintenanceService(db.session).register_filter(
                            device.id, filter_type, installed_date,
                        )
                    except ValueError as error:
                        flash(str(error), 'danger')
                    else:
                        flash('Filter registration saved.', 'success')
                        maintenance_saved = True

    if request.method == 'POST' and request.form.get('form_action') != 'register_filter':
        action = request.form.get('action', '').strip()
        notes = request.form.get('notes', '').strip()
        filter_id = request.form.get('filter_id', type=int)
        event_date = request.form.get('event_date', '').strip()
        if not action or not filter_id or not event_date:
            flash('Complete the filter, action, and date fields.', 'danger')
        else:
            try:
                parsed_date = datetime.fromisoformat(event_date)
            except ValueError:
                flash('Enter a valid service date.', 'danger')
            else:
                try:
                    MaintenanceService(db.session).record_service(
                        filter_id, action, parsed_date, notes, current_user.id,
                    )
                except ValueError as error:
                    flash(str(error), 'danger')
                else:
                    flash('Maintenance record saved.', 'success')
                    maintenance_saved = True

    if maintenance_saved:
        return redirect(url_for('web.maintenance_page'))

    filters = Filter.query.order_by(Filter.installed_at.desc()).all()
    filters_by_id = {filter_record.id: filter_record for filter_record in filters}
    records = MaintenanceRecord.query.order_by(MaintenanceRecord.event_date.desc()).all()
    assessments = FilterAssessment.query.order_by(FilterAssessment.timestamp.desc()).all()
    assessments_by_filter = {}
    for assessment in assessments:
        assessments_by_filter.setdefault(assessment.filter_id, assessment)
    users_by_id = {user.id: user for user in User.query.all()}
    return render_template('maintenance.html', filters=filters, filters_by_id=filters_by_id,
                           records=records, assessments_by_filter=assessments_by_filter,
                           users_by_id=users_by_id)


@web.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('web.login'))
