import csv
from datetime import datetime, timedelta, timezone
from io import BytesIO, StringIO
from xml.sax.saxutils import escape

from flask import Blueprint, render_template, redirect, url_for, request, flash, current_app, send_file, abort, jsonify
from flask_login import login_user, logout_user, login_required, current_user

from aquaguard.extensions import db
from aquaguard.models import User, Device, SensorReading, FilterAssessment, Alert, ValveEvent, Filter, MaintenanceRecord, DispensingEvent
from aquaguard.services.simulated_readings import display_condition, readings_for_display
from aquaguard.services import AccountManagementService, MaintenanceService

_login_failures = {}

web = Blueprint('web', __name__)


def queue_valve_close(device, user_id):
    # Make maintenance mode immediately cancel pending or active valve openings.
    for pending in ValveEvent.query.filter_by(device_id=device.id, reported_state='queued').all():
        pending.reported_state = 'superseded'
        db.session.add(pending)
    db.session.add(ValveEvent(
        device_id=device.id,
        user_id=user_id,
        command='close',
        reported_state='queued',
        feedback_available=False,
    ))


@web.route('/')
@login_required
def dashboard():
    # Show the role-specific main dashboard.
    if current_user.role == 'maintenance':
        return redirect(url_for('web.maintenance_page'))
    device = Device.query.first()
    flow_rate = ((device.flow_rate_ml_per_second if device else 0) or 0) or (
        current_app.config.get('DISPENSE_FLOW_RATE_LPM', 0) * 1000 / 60
    )
    completed_servings = len(DispensingEvent.query.filter_by(
        device_id=device.id if device else None,
        reported_state='completed',
    ).all()) if device else 0
    reading = SensorReading.query.order_by(SensorReading.timestamp.desc()).first()
    assessment = FilterAssessment.query.order_by(FilterAssessment.timestamp.desc()).first()
    alerts = Alert.query.order_by(Alert.created_at.desc()).limit(5).all()
    valve_event = (ValveEvent.query.filter_by(device_id=device.id)
                   .order_by(ValveEvent.requested_at.desc()).first()) if device else None
    active_filter = Filter.query.filter_by(status='active').first()
    active_filter_metrics = None
    if active_filter:
        interval_days = max(1, current_app.config.get('FILTER_SERVICE_INTERVAL_DAYS', 30))
        active_filter_metrics = MaintenanceService(db.session).inspection_metrics(active_filter, interval_days)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    history = (SensorReading.query.filter(SensorReading.timestamp >= cutoff)
               .filter_by(validity_status='valid').order_by(SensorReading.timestamp.asc()).all())
    history = readings_for_display(history, device_id=device.id if device else None)
    reading = history[-1] if history else reading
    history_data = [{'timestamp': row.timestamp.isoformat(), 'ph': row.ph, 'tds_ppm': row.tds_ppm,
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
                           valve_event=valve_event, active_filter=active_filter,
                           active_filter_metrics=active_filter_metrics,
                           flow_rate_ml_per_second=flow_rate,
                           completed_servings=completed_servings)


@web.route('/analytics')
@login_required
def analytics_page():
    # Show water-quality trends and current device status.
    if current_user.role not in ('super_admin', 'admin'):
        return redirect(url_for('web.maintenance_page'))
    device = Device.query.first()
    latest_reading = (SensorReading.query.filter_by(validity_status='valid')
                      .order_by(SensorReading.timestamp.desc()).first())
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    history = (SensorReading.query.filter(SensorReading.timestamp >= cutoff)
               .filter_by(validity_status='valid').order_by(SensorReading.timestamp.asc()).all())
    history = readings_for_display(history, device_id=device.id if device else None)
    reading = history[-1] if history else latest_reading
    timeout = max(15, current_app.config.get('DEVICE_HEARTBEAT_TIMEOUT_SECONDS', 45))
    age = None
    if latest_reading:
        timestamp = latest_reading.timestamp
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        age = max(0, (datetime.now(timezone.utc) - timestamp).total_seconds())
    prototype_simulation = (
        current_app.config.get('PROTOTYPE_MODE', False)
        and current_app.config.get('SIMULATE_SENSOR_READINGS', False)
    )
    device_status = 'online' if prototype_simulation else (
        'offline' if age is None or age > timeout else 'online'
    )
    assessment = FilterAssessment.query.order_by(FilterAssessment.timestamp.desc()).first()
    history_data = [{'timestamp': row.timestamp.isoformat(), 'ph': row.ph, 'tds_ppm': row.tds_ppm,
                     'turbidity_ntu': row.turbidity_ntu} for row in history]
    flow_rate = (device.flow_rate_ml_per_second if device else 0) or (
        current_app.config.get('DISPENSE_FLOW_RATE_LPM', 0) * 1000 / 60
    )
    completed_servings = len(DispensingEvent.query.filter_by(
        device_id=device.id if device else None,
        reported_state='completed',
    ).all()) if device else 0
    water_status = {
        'ph': reading is not None and 6.5 <= reading.ph <= 8.5,
        'tds': reading is not None and reading.tds_ppm < 50,
        'turbidity': reading is not None and reading.turbidity_ntu < 5,
    }
    return render_template(
        'analytics.html', device=device, reading=reading, device_status=device_status,
        condition_label=display_condition(assessment), history_data=history_data,
        flow_rate_ml_per_second=flow_rate,
        completed_servings=completed_servings,
        water_status=water_status,
        flow_rate_return_to='analytics',
    )


@web.route('/login', methods=['GET', 'POST'])
def login():
    # Authenticate staff and apply an in-process sign-in retry limit.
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
            user.last_login_at = now
            db.session.add(user)
            db.session.commit()
            login_user(user)
            return redirect(url_for('web.dashboard'))
        failures.append(now)
        _login_failures[username] = failures
        flash('Incorrect username or password.', 'danger')
    return render_template('login.html')


@web.route('/readings')
@login_required
def readings_page():
    # Display recent sensor readings and the allowed time window.
    if current_user.role not in ('super_admin', 'admin'):
        return redirect(url_for('web.maintenance_page'))
    latest_reading = SensorReading.query.order_by(SensorReading.timestamp.desc()).first()
    latest_reading_timestamp = None
    if latest_reading:
        latest_reading_timestamp = latest_reading.timestamp
        if latest_reading_timestamp.tzinfo is None:
            latest_reading_timestamp = latest_reading_timestamp.replace(tzinfo=timezone.utc)
        latest_reading_timestamp = latest_reading_timestamp.astimezone(timezone(timedelta(hours=8)))
    readings = (SensorReading.query
                .filter_by(validity_status='valid')
                .order_by(SensorReading.timestamp.desc())
                .limit(200).all())
    device = Device.query.first()
    readings = readings_for_display(
        readings,
        hours=0,
        limit=200,
        newest_first=True,
        device_id=device.id if device else None,
    )
    return render_template(
        'readings.html', readings=readings, device=device,
        latest_reading=latest_reading, latest_reading_timestamp=latest_reading_timestamp,
    )


@web.route('/alerts')
@login_required
def alerts_page():
    # Filter and summarize monitoring alerts.
    if current_user.role not in ('super_admin', 'admin'):
        return redirect(url_for('web.maintenance_page'))
    all_alerts = Alert.query.order_by(Alert.created_at.desc()).all()
    severity_filter = request.args.get('severity', 'all')
    status_filter = request.args.get('status', 'unresolved')
    alerts = [
        alert for alert in all_alerts
        if (severity_filter == 'all' or alert.severity == severity_filter)
        and (status_filter == 'all'
             or (status_filter == 'unresolved' and alert.status != 'resolved')
             or alert.status == status_filter)
    ]
    summary = {
        'unresolved': sum(alert.status != 'resolved' for alert in all_alerts),
        'critical': sum(alert.severity == 'critical' and alert.status != 'resolved' for alert in all_alerts),
        'warning': sum(alert.severity == 'warning' and alert.status != 'resolved' for alert in all_alerts),
        'invalid_readings': sum(alert.alert_type == 'invalid_reading' and alert.status != 'resolved' for alert in all_alerts),
    }
    return render_template('alerts.html', alerts=alerts, summary=summary,
                           selected_severity=severity_filter, selected_status=status_filter)


@web.post('/alerts/<int:alert_id>/update')
@login_required
def update_alert_page(alert_id):
    # Apply acknowledgement or resolution actions to an alert.
    if current_user.role not in ('super_admin', 'admin'):
        return redirect(url_for('web.maintenance_page'))
    alert = Alert.query.get(alert_id)
    status = request.form.get('status', '')
    notes = request.form.get('resolution_notes', '').strip()
    if not alert:
        flash('Alert not found.', 'danger')
    elif alert.status == 'resolved':
        flash('Resolved alerts cannot be changed.', 'danger')
    elif status not in ('acknowledged', 'resolved') or not notes:
        flash('Choose an alert action and enter corrective-action notes.', 'danger')
    else:
        now = datetime.now(timezone.utc)
        alert.resolution_notes = notes[:1000]
        if status == 'acknowledged':
            alert.status = 'acknowledged'
            alert.acknowledged_at = now
            alert.acknowledged_by = current_user.id
        else:
            alert.status = 'resolved'
            alert.resolved_at = now
            alert.resolved_by = current_user.id
        db.session.add(alert)
        db.session.commit()
        flash('Alert updated.', 'success')
    return redirect(url_for('web.alerts_page'))


@web.post('/kiosk/maintenance')
@login_required
def set_kiosk_maintenance():
    # Toggle kiosk maintenance mode for JSON or form requests.
    if current_user.role not in ('super_admin', 'admin'):
        if request.is_json:
            return jsonify(error='Insufficient role for this operation'), 403
        abort(403)
    device = Device.query.first()
    if request.is_json:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or not isinstance(payload.get('maintenance_mode'), bool):
            return jsonify(error='maintenance_mode must be true or false'), 400
        if not device:
            return jsonify(error='No device is configured for kiosk maintenance mode.'), 404
        enable_maintenance = payload['maintenance_mode'] and not device.kiosk_maintenance_mode
        device.kiosk_maintenance_mode = payload['maintenance_mode']
        db.session.add(device)
        if enable_maintenance:
            queue_valve_close(device, current_user.id)
        db.session.commit()
        state = 'enabled' if device.kiosk_maintenance_mode else 'disabled'
        return jsonify(
            maintenance_mode=device.kiosk_maintenance_mode,
            message=f'Kiosk maintenance mode {state}.',
        )
    if not device:
        flash('No device is configured for kiosk maintenance mode.', 'danger')
    else:
        maintenance_mode = request.form.get('maintenance_mode') == 'true'
        enable_maintenance = maintenance_mode and not device.kiosk_maintenance_mode
        device.kiosk_maintenance_mode = maintenance_mode
        db.session.add(device)
        if enable_maintenance:
            queue_valve_close(device, current_user.id)
        db.session.commit()
        state = 'enabled' if device.kiosk_maintenance_mode else 'disabled'
        flash(f'Kiosk maintenance mode {state}.', 'success')
    return redirect(url_for('web.maintenance_page'))


@web.post('/settings/flow-rate')
@login_required
def set_flow_rate():
    # Save calibrated dispensing flow and return to the requested page.
    if current_user.role not in ('super_admin', 'admin'):
        abort(403)
    destination = request.form.get('return_to')
    redirect_endpoint = (
        'web.dispensing_page' if destination == 'dispensing'
        else 'web.maintenance_page' if destination == 'maintenance'
        else 'web.analytics_page'
    )
    device = Device.query.first()
    try:
        flow_rate = float(request.form.get('flow_rate_ml_per_second', ''))
        if not 0 <= flow_rate <= 1000:
            raise ValueError
    except (TypeError, ValueError):
        flash('Enter a flow rate from 0 to 1000 mL/s.', 'danger')
        return redirect(url_for(redirect_endpoint))
    if not device:
        flash('No device is configured for flow calibration.', 'danger')
        return redirect(url_for(redirect_endpoint))
    device.flow_rate_ml_per_second = flow_rate
    db.session.add(device)
    db.session.commit()
    flash('Pump flow rate saved.', 'success')
    return redirect(url_for(redirect_endpoint))


@web.route('/dispensing')
@login_required
def dispensing_page():
    # Show dispensing history and configured flow rate.
    if current_user.role not in ('super_admin', 'admin'):
        return redirect(url_for('web.maintenance_page'))
    events = DispensingEvent.query.order_by(DispensingEvent.requested_at.desc()).limit(1000).all()
    device = Device.query.first()
    flow_rate = (device.flow_rate_ml_per_second if device else 0) or (
        current_app.config.get('DISPENSE_FLOW_RATE_LPM', 0) * 1000 / 60
    )
    rate_configured = flow_rate > 0
    return render_template('dispensing.html', events=events, rate_configured=rate_configured,
                           flow_rate_ml_per_second=flow_rate,
                           flow_rate_return_to='dispensing')


@web.get('/exports/<report>.<file_format>')
@login_required
def export_report(report, file_format):
    # Generate a filtered CSV or PDF report for authorized staff.
    if file_format not in ('csv', 'pdf'):
        abort(404)
    allowed = {
        'readings': current_user.role in ('super_admin', 'admin'),
        'alerts': current_user.role in ('super_admin', 'admin'),
        'maintenance': current_user.is_administrator,
        'dispensing': current_user.role in ('super_admin', 'admin'),
    }
    if report not in allowed:
        abort(404)
    if not allowed[report]:
        abort(403)

    manila_timezone = timezone(timedelta(hours=8))

    export_datetime_format = '%b %d, %Y · %I:%M %p' if file_format == 'pdf' else '%b %d, %Y %I:%M %p'

    def local_datetime(value, output_format=None):
        if not value:
            return ''
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(manila_timezone).strftime(output_format or export_datetime_format)

    station = Device.query.first()
    station_name = station.name if station else 'Saint Benedict Hall Fountain'
    if report == 'readings':
        readings = SensorReading.query.order_by(SensorReading.timestamp.desc()).limit(10000).all()
        rows = [
            ['Timestamp', 'Station', 'pH', 'TDS (ppm)', 'Turbidity (NTU)', 'Status', 'Condition'],
            *[[
                local_datetime(r.timestamp), station_name, r.ph, r.tds_ppm, r.turbidity_ntu,
                r.validity_status.title(),
                'Normal' if 6.5 <= r.ph <= 8.5 and r.tds_ppm < 50 and r.turbidity_ntu < 5 else 'Warning',
            ] for r in readings],
        ]
        summary_readings = [r for r in readings if r.validity_status == 'valid']
    elif report == 'alerts':
        alerts = Alert.query.order_by(Alert.created_at.desc()).all()
        severity_filter = request.args.get('severity', 'all')
        status_filter = request.args.get('status', 'all')
        if severity_filter != 'all':
            alerts = [alert for alert in alerts if alert.severity == severity_filter]
        if status_filter == 'unresolved':
            alerts = [alert for alert in alerts if alert.status != 'resolved']
        elif status_filter != 'all':
            alerts = [alert for alert in alerts if alert.status == status_filter]
        rows = [
            ['Created', 'Station', 'Severity', 'Status', 'Message', 'Corrective action', 'Condition'],
            *[[
                local_datetime(a.created_at), station_name, a.severity.title(),
                a.status.replace('_', ' ').title(), a.message, a.resolution_notes or '',
                a.severity.title(),
            ] for a in alerts],
        ]
        summary_readings = SensorReading.query.filter_by(validity_status='valid').limit(10000).all()
    elif report == 'maintenance':
        filters = {item.id: item.filter_type for item in Filter.query.all()}
        records = MaintenanceRecord.query.order_by(MaintenanceRecord.event_date.desc()).all()
        rows = [
            ['Service date', 'Station', 'Filter', 'Action', 'Notes', 'Condition'],
            *[[
                local_datetime(r.event_date), station_name,
                filters.get(r.filter_id, 'Unknown filter'), r.action.title(), r.notes or '', 'Recorded',
            ] for r in records],
        ]
        summary_readings = SensorReading.query.filter_by(validity_status='valid').limit(10000).all()
    else:
        events = DispensingEvent.query.filter_by(reported_state='completed').order_by(
            DispensingEvent.started_at.desc()
        ).all()
        rows = [
            ['Started', 'Completed', 'Station', 'Mode', 'Duration (seconds)', 'Estimated volume (L)', 'Status', 'Condition'],
            *[[local_datetime(e.started_at), local_datetime(e.completed_at), station_name,
               e.mode.replace('_', ' ').title(),
               e.duration_seconds if e.duration_seconds is not None else '',
               e.volume_liters if e.volume_liters is not None else '',
               e.reported_state.replace('_', ' ').title(), 'Completed']
              for e in events],
        ]
        summary_readings = SensorReading.query.filter_by(validity_status='valid').limit(10000).all()

    filename = f'aquaguard-{report}-audit.{file_format}'
    if file_format == 'csv':
        buffer = StringIO()
        writer = csv.writer(buffer)
        writer.writerows(rows)
        return send_file(BytesIO(('\ufeff' + buffer.getvalue()).encode('utf-8')),
                         mimetype='text/csv', as_attachment=True, download_name=filename)

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    pdf_buffer = BytesIO()
    document = SimpleDocTemplate(
        pdf_buffer, pagesize=landscape(A4), title=f'AquaGuard {report} audit',
        leftMargin=30, rightMargin=30, topMargin=30, bottomMargin=38,
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name='AquaGuardTableHeader', parent=styles['BodyText'], textColor=colors.white,
        fontName='Helvetica-Bold', fontSize=7, leading=9,
    ))
    styles.add(ParagraphStyle(
        name='AquaGuardTableCell', parent=styles['BodyText'], fontSize=7, leading=9,
    ))
    styles.add(ParagraphStyle(
        name='AquaGuardNumeric', parent=styles['AquaGuardTableCell'], alignment=TA_RIGHT,
    ))
    numeric_columns = {
        'readings': {2, 3, 4},
        'dispensing': {4, 5},
    }.get(report, set())
    table_rows = [[
        Paragraph(escape(str(cell)), styles['AquaGuardTableHeader'] if row_index == 0 else
                  (styles['AquaGuardNumeric'] if column_index in numeric_columns else styles['AquaGuardTableCell']))
        for column_index, cell in enumerate(row)
    ] for row_index, row in enumerate(rows)]
    table = Table(table_rows, repeatRows=1, hAlign='LEFT', repeatCols=0)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#6B1D2F')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('GRID', (0, 0), (-1, -1), 0.35, colors.HexColor('#dce3e7')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f4f6f7')]),
    ]))
    total = len(rows) - 1
    if summary_readings:
        averages = [
            sum(getattr(item, column) for item in summary_readings) / len(summary_readings)
            for column in ('ph', 'tds_ppm', 'turbidity_ntu')
        ]
        normal_count = sum(
            6.5 <= item.ph <= 8.5 and item.tds_ppm < 50 and item.turbidity_ntu < 5
            for item in summary_readings
        )
        overall_condition = 'Normal' if normal_count == len(summary_readings) else 'Warning'
        summary_values = [str(total), f'{averages[0]:.2f}', f'{averages[1]:.2f}', f'{averages[2]:.2f}']
    else:
        overall_condition = '—'
        summary_values = [str(total), '—', '—', '—']
    generated_at = local_datetime(datetime.now(timezone.utc), '%b %d, %Y · %I:%M %p')
    active_filters = ', '.join(
        f'{key.replace("_", " ").title()}: {value}'
        for key, value in request.args.items()
    ) or 'None (all available records)'
    report_header = [
        Paragraph('AquaGuard — Post-Filtration Water Quality &amp; Operations Report', styles['Title']),
        Paragraph(
            f'<b>Facility:</b> OLFU Valenzuela – Saint Benedict Hall<br/>'
            f'<b>Report Type:</b> {escape(report.title())}<br/>'
            f'<b>Generated:</b> {escape(generated_at)} (Asia/Manila)<br/>'
            f'<b>Exported By:</b> {escape(current_user.username)}<br/>'
            f'<b>Active Filters:</b> {escape(active_filters)}',
            styles['BodyText'],
        ),
        Spacer(1, 12),
        Paragraph('Summary Statistics', styles['Heading2']),
    ]
    summary_labels = ['Total Records', 'Avg pH', 'Avg TDS (ppm)', 'Avg Turbidity (NTU)']
    summary_table = Table(
        [summary_labels, summary_values, [f'Overall Condition: {overall_condition}']],
        colWidths=[(landscape(A4)[0] - 60) / 4] * 4,
        hAlign='LEFT',
    )
    summary_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f0e9eb')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor('#1d2b36')),
        ('SPAN', (0, 2), (-1, 2)),
        ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#dce3e7')),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('PADDING', (0, 0), (-1, -1), 7),
    ]))

    def draw_report_footer(canvas, report_document):
        canvas.saveState()
        canvas.setFont('Helvetica', 7)
        canvas.setFillColor(colors.HexColor('#667681'))
        canvas.drawString(30, 20, 'Sensor readings reflect post-filtration physicochemical indicators only and do not certify microbiological potability.')
        canvas.drawRightString(landscape(A4)[0] - 30, 20, f'Page {report_document.page}')
        canvas.restoreState()

    document.build([*report_header, summary_table, Spacer(1, 14), table], onFirstPage=draw_report_footer, onLaterPages=draw_report_footer)
    pdf_buffer.seek(0)
    return send_file(pdf_buffer, mimetype='application/pdf', as_attachment=True, download_name=filename)


@web.route('/admin/users', methods=['GET', 'POST'])
@login_required
def manage_users():
    # Let the super administrator provision and manage staff accounts.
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
    # Complete the one-time temporary-password change flow.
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
    # Register filters and append maintenance events.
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
    device = Device.query.first()
    service_interval_days = max(1, current_app.config.get('FILTER_SERVICE_INTERVAL_DAYS', 30))
    filter_metrics = {}
    maintenance_service = MaintenanceService(db.session)
    for filter_record in filters:
        filter_metrics[filter_record.id] = maintenance_service.inspection_metrics(
            filter_record, service_interval_days,
        )
    service_due_count = sum(
        1 for filter_record in filters
        if filter_record.status == 'active' and filter_metrics[filter_record.id]['service_due']
    )
    return render_template('maintenance.html', filters=filters, filters_by_id=filters_by_id,
                           records=records, assessments_by_filter=assessments_by_filter,
                           users_by_id=users_by_id, filter_metrics=filter_metrics,
                           service_interval_days=service_interval_days, device=device,
                           service_due_count=service_due_count,
                           flow_rate_ml_per_second=(device.flow_rate_ml_per_second if device else 0) or (
                               current_app.config.get('DISPENSE_FLOW_RATE_LPM', 0) * 1000 / 60
                           ))


@web.route('/logout')
@login_required
def logout():
    # End the staff session and clear login state.
    logout_user()
    return redirect(url_for('web.login'))
