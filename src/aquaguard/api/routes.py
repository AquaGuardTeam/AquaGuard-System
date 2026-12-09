from datetime import datetime, timezone, timedelta
from functools import wraps
import secrets
from flask import Blueprint, jsonify, request, current_app
from flask_login import login_required, current_user

from aquaguard.extensions import db
from aquaguard.models import User, Device, SensorReading, Filter, MaintenanceRecord, FilterAssessment, Alert, ValveEvent, DispensingEvent
from aquaguard.services import MaintenanceService, ReadingIngestionService
from aquaguard.services.simulated_readings import display_condition, readings_for_display

api = Blueprint('api', __name__)

from aquaguard import csrf


def roles_required(*roles):
    # Require one of the allowed staff roles for an API operation.
    def decorate(view):
        @wraps(view)
        def guarded(*args, **kwargs):
            if current_user.role not in roles:
                return jsonify(error='Insufficient role for this operation'), 403
            return view(*args, **kwargs)
        return guarded
    return decorate


def authenticated_device():
    # Authenticate kiosk requests with a hashed bearer token.
    token = request.headers.get('Authorization', '').replace('Bearer ', '').strip()
    from werkzeug.security import check_password_hash
    for device in Device.query.all():
        if check_password_hash(device.api_token_hash, token):
            return device
    return None


def latest_filter_service(active_filter):
    # Use the latest service date, or the install date as a fallback.
    if not active_filter:
        return None
    record = (MaintenanceRecord.query.filter_by(filter_id=active_filter.id)
              .order_by(MaintenanceRecord.event_date.desc()).first())
    return record.event_date if record else active_filter.installed_at


def configured_flow_rate_ml_per_second(device):
    # Prefer a device override before the configured liters-per-minute value.
    device_rate = getattr(device, 'flow_rate_ml_per_second', 0) or 0
    if device_rate > 0:
        return float(device_rate)
    configured_lpm = max(0.0, current_app.config.get('DISPENSE_FLOW_RATE_LPM', 0.0))
    return configured_lpm * 1000 / 60


def expire_stale_valve_command(event):
    # Keep dashboard status accurate even when an offline kiosk cannot poll.
    if not event or event.reported_state != 'queued':
        return
    requested_at = event.requested_at
    if requested_at.tzinfo is None:
        requested_at = requested_at.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - requested_at > timedelta(seconds=10):
        event.reported_state = 'expired'
        db.session.add(event)
        db.session.commit()


def dispensing_summary(device_id=None, hours=0, mode='all', flow_rate_ml_per_second=0):
    # Aggregate completed sessions for the dashboard and kiosk.
    query = DispensingEvent.query.filter_by(reported_state='completed')
    if device_id:
        query = query.filter_by(device_id=device_id)
    if mode in ('cold', 'room_temperature'):
        query = query.filter_by(mode=mode)
    manila_timezone = timezone(timedelta(hours=8))
    now = datetime.now(manila_timezone)
    cutoff = now - timedelta(hours=hours) if hours else None
    events = query.order_by(DispensingEvent.started_at.asc()).all()
    if cutoff:
        filtered_events = []
        for event in events:
            event_time = event.started_at or event.requested_at
            if event_time.tzinfo is None:
                event_time = event_time.replace(tzinfo=timezone.utc)
            if event_time.astimezone(manila_timezone) >= cutoff:
                filtered_events.append(event)
        events = filtered_events
    hourly = [0] * 24
    day_counts = {}
    day_count = max(1, min(30, (hours + 23) // 24)) if hours else 7
    for offset in range(day_count - 1, -1, -1):
        day = (now.date() - timedelta(days=offset)).isoformat()
        day_counts[day] = 0

    cold_count = 0
    room_count = 0
    total_volume = 0.0
    has_volume_estimates = False
    for event in events:
        if event.mode == 'cold':
            cold_count += 1
        elif event.mode == 'room_temperature':
            room_count += 1
        volume_liters = event.volume_liters
        if volume_liters is None and flow_rate_ml_per_second > 0 and event.duration_seconds is not None:
            volume_liters = event.duration_seconds * flow_rate_ml_per_second / 1000
        if volume_liters is not None:
            total_volume += volume_liters
            has_volume_estimates = True
        event_time = event.started_at or event.requested_at
        if event_time.tzinfo is None:
            event_time = event_time.replace(tzinfo=timezone.utc)
        event_time = event_time.astimezone(manila_timezone)
        hourly[event_time.hour] += 1
        day = event_time.date().isoformat()
        if day in day_counts:
            day_counts[day] += 1

    if not events and flow_rate_ml_per_second > 0:
        has_volume_estimates = True

    return {
        'session_count': len(events),
        'estimated_volume_liters': round(total_volume, 3) if has_volume_estimates else None,
        'bottle_equivalents': round(total_volume / 0.5, 1) if has_volume_estimates else None,
        'cold_count': cold_count,
        'room_temperature_count': room_count,
        'hourly': [{'hour': hour, 'count': count} for hour, count in enumerate(hourly)],
        'daily': [{'date': day, 'count': count} for day, count in day_counts.items()],
    }


def parse_reading_payload(payload, require_source_id=False):
    # Normalize and validate a device reading JSON payload.
    if not isinstance(payload, dict):
        return None, 'Reading must be a JSON object'

    required = ('timestamp', 'ph', 'tds_ppm', 'turbidity_ntu')
    if any(key not in payload for key in required):
        return None, 'Missing required reading fields'

    source_id = payload.get('source_id')
    if require_source_id and source_id is None:
        return None, 'Queued readings require a source_id'
    if source_id is not None and (
        not isinstance(source_id, str) or not source_id or len(source_id) > 64
    ):
        return None, 'source_id must be a non-empty string of at most 64 characters'

    try:
        timestamp_value = payload['timestamp']
        if not isinstance(timestamp_value, str):
            raise ValueError
        return {
            'timestamp': datetime.fromisoformat(timestamp_value.replace('Z', '+00:00')),
            'ph': float(payload['ph']),
            'tds_ppm': float(payload['tds_ppm']),
            'turbidity_ntu': float(payload['turbidity_ntu']),
            'source_id': source_id,
        }, None
    except (TypeError, ValueError):
        return None, 'Invalid reading values'


@csrf.exempt
@api.post('/readings')
def post_reading():
    # Accept one live sensor reading from an authenticated device.
    device = authenticated_device()
    if not device:
        return jsonify(error='Invalid device credentials'), 401

    parsed, error = parse_reading_payload(request.get_json(silent=True) or {})
    if error:
        return jsonify(error=error), 400

    result = ReadingIngestionService(db.session).ingest(
        device=device,
        ph=parsed['ph'],
        tds_ppm=parsed['tds_ppm'],
        turbidity_ntu=parsed['turbidity_ntu'],
        timestamp=parsed['timestamp'],
        source_id=parsed['source_id'],
    )
    if not result.accepted:
        return jsonify(error='Reading is invalid or stale and was excluded',
                       id=result.reading_id), 422
    return jsonify(id=result.reading_id, condition=result.condition,
                   trend_summary=result.trend_summary), 201


@csrf.exempt
@api.post('/readings/batch')
def post_reading_batch():
    # Import queued samples with source IDs so retries remain idempotent.
    device = authenticated_device()
    if not device:
        return jsonify(error='Invalid device credentials'), 401

    payload = request.get_json(silent=True)
    readings = payload.get('readings') if isinstance(payload, dict) else None
    if not isinstance(readings, list) or not 1 <= len(readings) <= 20:
        return jsonify(error='readings must contain between 1 and 20 queued samples'), 400

    parsed_readings = []
    for reading in readings:
        parsed, error = parse_reading_payload(reading, require_source_id=True)
        if error:
            return jsonify(error=error), 400
        parsed_readings.append(parsed)

    service = ReadingIngestionService(db.session)
    results = []
    for reading in parsed_readings:
        result = service.ingest(
            device=device,
            ph=reading['ph'],
            tds_ppm=reading['tds_ppm'],
            turbidity_ntu=reading['turbidity_ntu'],
            timestamp=reading['timestamp'],
            source_id=reading['source_id'],
            allow_historical=True,
        )
        results.append({
            'id': result.reading_id,
            'accepted': result.accepted,
            'duplicate': result.duplicate,
        })

    return jsonify(processed_count=len(results), results=results), 200


@csrf.exempt
@api.post('/device/dispensing-events')
def post_dispensing_event():
    # Record a completed dispensing session and de-duplicate retries.
    device = authenticated_device()
    if not device:
        return jsonify(error='Invalid device credentials'), 401

    payload = request.get_json(silent=True) or {}
    mode = payload.get('mode')
    if mode not in ('cold', 'room_temperature'):
        return jsonify(error='Completed events require cold or room_temperature mode'), 400

    try:
        duration_seconds = float(payload['duration_seconds'])
        if not 0 < duration_seconds <= 120:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        return jsonify(error='duration_seconds must be between 0 and 120'), 400

    source_id = payload.get('source_id')
    if not isinstance(source_id, str) or not source_id or len(source_id) > 80:
        return jsonify(error='A valid source_id is required'), 400
    existing = DispensingEvent.query.filter_by(device_id=device.id, source_id=source_id).first()
    if existing:
        return jsonify(id=existing.id, duplicate=True, reported_state=existing.reported_state), 200

    started_value = payload.get('started_at')
    try:
        if not isinstance(started_value, str):
            raise ValueError
        started_at = datetime.fromisoformat(started_value.replace('Z', '+00:00'))
    except (TypeError, ValueError):
        started_at = datetime.now(timezone.utc) - timedelta(seconds=duration_seconds)

    flow_rate_ml_per_second = configured_flow_rate_ml_per_second(device)
    volume_liters = duration_seconds * flow_rate_ml_per_second / 1000 if flow_rate_ml_per_second > 0 else None

    event = DispensingEvent(
        device_id=device.id,
        mode=mode,
        started_at=started_at,
        completed_at=datetime.now(timezone.utc),
        duration_seconds=duration_seconds,
        volume_liters=volume_liters,
        source_id=source_id,
        reported_state='completed',
        feedback_available=False,
    )
    db.session.add(event)
    db.session.commit()
    return jsonify(id=event.id, mode=mode, duplicate=False,
                   reported_state=event.reported_state), 201


@api.get('/device/kiosk-state')
def device_kiosk_state():
    # Return device maintenance and dispensing state for kiosk clients.
    device = authenticated_device()
    if not device:
        return jsonify(error='Invalid device credentials'), 401
    active_filter = Filter.query.filter_by(device_id=device.id, status='active').first()
    service_date = latest_filter_service(active_filter)
    flow_rate = configured_flow_rate_ml_per_second(device)
    summary = dispensing_summary(device.id, flow_rate_ml_per_second=flow_rate)
    return jsonify(
        maintenance_mode=device.kiosk_maintenance_mode,
        session_count=summary['session_count'],
        estimated_volume_liters=summary['estimated_volume_liters'],
        bottle_equivalents=summary['bottle_equivalents'],
        last_filter_service=service_date.isoformat() if service_date else None,
        flow_rate_configured=flow_rate > 0,
        flow_rate_ml_per_second=flow_rate,
    )


@csrf.exempt
@api.post('/alerts/<int:alert_id>/resolve')
@login_required
@roles_required('super_admin', 'admin')
def update_alert_resolution(alert_id):
    # Record acknowledgement or resolution with an audit user.
    alert = Alert.query.get(alert_id)
    if not alert:
        return jsonify(error='Alert not found'), 404
    payload = request.get_json(silent=True) or {}
    status = payload.get('status')
    notes = payload.get('notes', '').strip()
    if status not in ('acknowledged', 'resolved') or not notes:
        return jsonify(error='Choose acknowledged or resolved and enter corrective-action notes'), 400
    if alert.status == 'resolved':
        return jsonify(error='Resolved alerts cannot be changed'), 409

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
    return jsonify(id=alert.id, status=alert.status)


@api.get('/kiosk/status')
def kiosk_status():
    # Provide the latest public kiosk water-status snapshot.
    reading = SensorReading.query.filter_by(validity_status='valid').order_by(SensorReading.timestamp.desc()).first()
    readings = readings_for_display(
        [reading] if reading else [],
        hours=0,
        newest_first=True,
        limit=1,
        device_id=reading.device_id if reading else None,
    )
    reading = readings[0] if readings else None
    assessment = FilterAssessment.query.order_by(FilterAssessment.timestamp.desc()).first()
    response = {
        'condition': display_condition(assessment),
        'timestamp': reading.timestamp.isoformat() if reading else None,
        'ph': reading.ph if reading else None,
        'tds_ppm': reading.tds_ppm if reading else None,
        'turbidity_ntu': reading.turbidity_ntu if reading else None,
        'dispensing_modes': ['cold', 'room_temperature'],
        'potability_notice': 'Post-filtration monitoring indicators.'
    }
    return jsonify(response)


@api.get('/readings/latest')
@login_required
@roles_required('super_admin', 'admin')
def latest_reading():
    # Return the newest valid reading for authorized staff.
    device_id = request.args.get('device_id', type=int)
    query = SensorReading.query.filter_by(validity_status='valid')
    if device_id:
        query = query.filter_by(device_id=device_id)
    reading = query.order_by(SensorReading.timestamp.desc()).first()
    readings = readings_for_display(
        [reading] if reading else [],
        hours=0,
        newest_first=True,
        limit=1,
        device_id=device_id or (reading.device_id if reading else None),
    )
    reading = readings[0] if readings else None
    if not reading:
        return jsonify(error='No valid readings found'), 404
    return jsonify(id=reading.id, device_id=reading.device_id, timestamp=reading.timestamp.isoformat(),
                   ph=reading.ph, tds_ppm=reading.tds_ppm, turbidity_ntu=reading.turbidity_ntu)


@api.get('/readings/history')
@login_required
@roles_required('super_admin', 'admin')
def reading_history():
    # Return bounded historical readings with optional validity filters.
    device_id = request.args.get('device_id', type=int)
    hours = max(0, min(request.args.get('hours', 24, type=int), 720))
    validity = request.args.get('validity', 'all')
    query = SensorReading.query
    if validity in ('valid', 'invalid'):
        query = query.filter_by(validity_status=validity)
    if hours:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        query = query.filter(SensorReading.timestamp >= cutoff)
    if device_id:
        query = query.filter_by(device_id=device_id)
    readings = query.order_by(SensorReading.timestamp.desc()).limit(1000).all()
    readings = readings_for_display(
        readings,
        hours=hours,
        limit=1000,
        newest_first=True,
        device_id=device_id,
    )
    return jsonify([{'timestamp': item.timestamp.isoformat(), 'ph': item.ph,
                     'tds_ppm': item.tds_ppm, 'turbidity_ntu': item.turbidity_ntu,
                     'validity_status': getattr(item, 'validity_status', 'valid')}
                    for item in readings])


@api.get('/dashboard')
@login_required
@roles_required('super_admin', 'admin')
def dashboard_data():
    # Build the role-protected dashboard JSON response.
    requested_hours = request.args.get('hours', 24, type=int)
    history_hours = max(24, min(requested_hours, 720))
    dispensing_hours = history_hours if 'hours' in request.args else 0
    dispensing_mode = request.args.get('mode', 'all')
    if dispensing_mode not in ('all', 'cold', 'room_temperature'):
        return jsonify(error='Unsupported dispensing mode'), 400
    device = Device.query.first()
    flow_rate = configured_flow_rate_ml_per_second(device)
    latest_reading = (SensorReading.query.filter_by(validity_status='valid')
                      .order_by(SensorReading.timestamp.desc()).first())
    reading = latest_reading
    assessment = FilterAssessment.query.order_by(FilterAssessment.timestamp.desc()).first()
    alerts = Alert.query.order_by(Alert.created_at.desc()).limit(5).all()
    all_alerts = Alert.query.all()
    valve_event = (ValveEvent.query.filter_by(device_id=device.id)
                   .order_by(ValveEvent.requested_at.desc()).first()) if device else None
    expire_stale_valve_command(valve_event)
    active_filter = (Filter.query.filter_by(device_id=device.id, status='active').first()
                     if device else None)
    filter_service_interval_days = max(1, current_app.config.get('FILTER_SERVICE_INTERVAL_DAYS', 30))
    active_filter_metrics = (
        MaintenanceService(db.session).inspection_metrics(active_filter, filter_service_interval_days)
        if active_filter else None
    )
    cutoff = datetime.now(timezone.utc) - timedelta(hours=history_hours)
    history = (SensorReading.query.filter(SensorReading.timestamp >= cutoff)
               .filter_by(validity_status='valid').order_by(SensorReading.timestamp.asc()).all())
    history = readings_for_display(
        history,
        hours=history_hours,
        device_id=latest_reading.device_id if latest_reading else None,
    )
    reading = history[-1] if history else latest_reading

    timeout = max(15, current_app.config.get('DEVICE_HEARTBEAT_TIMEOUT_SECONDS', 45))
    heartbeat_age = None
    if latest_reading:
        latest_timestamp = latest_reading.timestamp
        if latest_timestamp.tzinfo is None:
            latest_timestamp = latest_timestamp.replace(tzinfo=timezone.utc)
        heartbeat_age = max(0, int((datetime.now(timezone.utc) - latest_timestamp).total_seconds()))
    prototype_simulation = (
        current_app.config.get('PROTOTYPE_MODE', False)
        and current_app.config.get('SIMULATE_SENSOR_READINGS', False)
    )
    device_status = 'online' if prototype_simulation else (
        'offline' if heartbeat_age is None or heartbeat_age > timeout else 'online'
    )
    heartbeat_alert = False if prototype_simulation else (
        heartbeat_age is None or heartbeat_age > timeout
    )

    return jsonify(
        condition=display_condition(assessment),
        device_status=device_status,
        device_id=device.id if device else None,
        heartbeat_alert=heartbeat_alert,
        heartbeat_age_seconds=heartbeat_age,
        heartbeat_timeout_seconds=timeout,
        reading={
            'timestamp': reading.timestamp.isoformat(),
            'ph': reading.ph,
            'tds_ppm': reading.tds_ppm,
            'turbidity_ntu': reading.turbidity_ntu,
        } if reading else None,
        history=[{
            'timestamp': item.timestamp.isoformat(),
            'ph': item.ph,
            'tds_ppm': item.tds_ppm,
            'turbidity_ntu': item.turbidity_ntu,
        } for item in history],
        alerts=[{
            'severity': item.severity,
            'message': item.message,
            'created_at': item.created_at.isoformat(),
            'status': item.status,
        } for item in alerts],
        alert_summary={
            'unresolved': sum(alert.status != 'resolved' for alert in all_alerts),
            'critical': sum(alert.severity == 'critical' and alert.status != 'resolved' for alert in all_alerts),
            'warning': sum(alert.severity == 'warning' and alert.status != 'resolved' for alert in all_alerts),
            'invalid_readings': sum(alert.alert_type == 'invalid_reading' and alert.status != 'resolved' for alert in all_alerts),
        },
        valve={
            'state': valve_event.reported_state,
            'command': valve_event.command,
            'requested_at': valve_event.requested_at.isoformat(),
            'status': valve_event.reported_state,
            'feedback_available': valve_event.feedback_available,
        } if valve_event else None,
        active_filter={
            'filter_type': active_filter.filter_type,
            'installed_at': active_filter.installed_at.isoformat(),
            'last_service_at': active_filter_metrics['last_service_date'].isoformat(),
            'days_active': active_filter_metrics['days_active'],
            'days_until_service': active_filter_metrics['days_until_service'],
        } if active_filter_metrics else None,
        dispensing=dispensing_summary(
            device.id if device else None,
            hours=dispensing_hours,
            mode=dispensing_mode,
            flow_rate_ml_per_second=flow_rate,
        ),
        flow_rate_configured=flow_rate > 0,
        flow_rate_ml_per_second=flow_rate,
        kiosk_maintenance_mode=device.kiosk_maintenance_mode if device else False,
    )


@api.get('/devices')
@login_required
@roles_required('super_admin', 'admin')
def devices():
    # List configured kiosk devices for authorized staff.
    return jsonify([{'id': d.id, 'name': d.name, 'location': d.location, 'status': d.status} for d in Device.query.all()])


@api.get('/assessments/latest')
@login_required
@roles_required('super_admin', 'admin')
def latest_assessment():
    # Return the newest filter-condition assessment.
    assessment = FilterAssessment.query.order_by(FilterAssessment.timestamp.desc()).first()
    if not assessment:
        return jsonify(        condition='Unknown', trend_summary='No valid assessment data', rule_version='AG-RULE-1.0')
    return jsonify(condition=assessment.condition, trend_summary=assessment.trend_summary,
                   rule_version=assessment.rule_version)


@api.get('/alerts')
@login_required
@roles_required('super_admin', 'admin')
def alerts():
    # Return recent alerts for monitoring views.
    rows = Alert.query.order_by(Alert.created_at.desc()).limit(50).all()
    return jsonify([{'id': r.id, 'severity': r.severity, 'message': r.message,
                     'created_at': r.created_at.isoformat(), 'status': r.status} for r in rows])


@api.route('/filters', methods=['GET', 'POST'])
@login_required
@roles_required('super_admin', 'admin', 'maintenance')
def filters():
    # List or register filter records.
    if request.method == 'GET':
        rows = Filter.query.all()
        return jsonify([{'id': r.id, 'filter_type': r.filter_type, 'installed_at': r.installed_at.isoformat(),
                         'status': r.status} for r in rows])
    if not current_user.is_administrator:
        return jsonify(error='Administrator role required'), 403
    payload = request.get_json(silent=True) or {}
    try:
        device_id = int(payload['device_id'])
        installed_at = datetime.fromisoformat(payload['installed_at'].replace('Z', '+00:00'))
        row = MaintenanceService(db.session).register_filter(
            device_id, payload['filter_type'], installed_at,
        )
    except (KeyError, TypeError, ValueError):
        return jsonify(error='Invalid filter fields'), 400
    return jsonify(id=row.id), 201


@api.route('/maintenance', methods=['GET', 'POST'])
@login_required
@roles_required('super_admin', 'admin', 'maintenance')
def maintenance():
    # Read or append filter maintenance history.
    if request.method == 'GET':
        rows = MaintenanceRecord.query.order_by(MaintenanceRecord.event_date.desc()).all()
        return jsonify([{'id': r.id, 'filter_id': r.filter_id, 'event_date': r.event_date.isoformat(),
                         'action': r.action, 'notes': r.notes} for r in rows])
    if not current_user.is_administrator:
        return jsonify(error='Administrator role required'), 403
    payload = request.get_json(silent=True) or {}
    try:
        row = MaintenanceService(db.session).record_service(
            filter_id=int(payload['filter_id']),
            action=payload['action'],
            event_date=datetime.fromisoformat(payload['event_date'].replace('Z', '+00:00')),
            notes=payload.get('notes', ''),
            recorded_by=current_user.id,
        )
    except (KeyError, TypeError, ValueError):
        return jsonify(error='Invalid maintenance fields'), 400
    return jsonify(id=row.id), 201


@api.get('/maintenance/filters/<int:filter_id>')
@login_required
@roles_required('super_admin', 'admin', 'maintenance')
def filter_details(filter_id):
    # Return filter service metrics for an authorized client.
    filter_record = db.session.get(Filter, filter_id)
    if not filter_record:
        return jsonify(error='Filter not found'), 404

    interval_days = max(1, current_app.config.get('FILTER_SERVICE_INTERVAL_DAYS', 30))
    metrics = MaintenanceService(db.session).inspection_metrics(filter_record, interval_days)
    next_inspection = metrics['last_service_date'].date() if isinstance(
        metrics['last_service_date'], datetime
    ) else metrics['last_service_date']
    next_inspection += timedelta(days=interval_days)
    assessment = (
        FilterAssessment.query.filter_by(filter_id=filter_record.id)
        .order_by(FilterAssessment.timestamp.desc()).first()
    )
    records = (
        MaintenanceRecord.query.filter_by(filter_id=filter_record.id)
        .order_by(MaintenanceRecord.event_date.desc()).all()
    )
    users = {user.id: user.username for user in User.query.all()}
    return jsonify(
        filter_type=filter_record.filter_type,
        installed_at=filter_record.installed_at.strftime('%d %b %Y'),
        replaced_at=filter_record.replaced_at.strftime('%d %b %Y') if filter_record.replaced_at else 'Not recorded',
        days_active=metrics['days_active'],
        next_inspection=next_inspection.strftime('%d %b %Y'),
        condition=assessment.condition if assessment else 'No assessment',
        status=filter_record.status.title(),
        assessed_at=assessment.timestamp.strftime('%d %b %Y %H:%M') if assessment else 'Not available',
        summary=assessment.trend_summary if assessment else 'No condition assessment is available for this filter.',
        service_logs=[{
            'date': record.event_date.strftime('%d %b %Y'),
            'action': record.action,
            'notes': record.notes or 'No notes recorded.',
            'recorded_by': users.get(record.recorded_by, 'Unknown staff member'),
        } for record in records],
    )


@api.post('/control/valve')
@login_required
def valve_control():
    # Queue the newest administrator command for authenticated kiosk delivery.
    if current_user.role not in ('super_admin', 'admin'):
        return jsonify(error='Administrator role required'), 403
    payload = request.get_json(silent=True) or {}
    command = payload.get('command')
    if command not in ('open', 'close'):
        return jsonify(error='Command must be open or close'), 400
    try:
        device_id = int(payload.get('device_id', 0))
    except (TypeError, ValueError):
        return jsonify(error='A valid device_id is required'), 400
    device = Device.query.get(device_id)
    if not device:
        return jsonify(error='Unknown device'), 404
    if command == 'open':
        if device.kiosk_maintenance_mode:
            return jsonify(error='The kiosk is in maintenance mode; opening the valve is blocked'), 409
        assessment = FilterAssessment.query.order_by(FilterAssessment.timestamp.desc()).first()
        if assessment and assessment.condition.lower() == 'critical':
            return jsonify(error='A Critical water-quality assessment is active; opening the valve is blocked'), 409
        unresolved_critical = any(
            alert.status != 'resolved'
            for alert in Alert.query.filter_by(device_id=device.id, severity='critical').all()
        )
        if unresolved_critical:
            return jsonify(error='Resolve the active Critical alert before opening the valve'), 409
    for pending in ValveEvent.query.filter_by(device_id=device_id, reported_state='queued').all():
        pending.reported_state = 'superseded'
        db.session.add(pending)
    event = ValveEvent(
        device_id=device_id,
        user_id=current_user.id,
        command=command,
        reported_state='queued',
        feedback_available=False,
    )
    db.session.add(event)
    db.session.commit()
    return jsonify(id=event.id, command=event.command, reported_state=event.reported_state,
                   requested_at=event.requested_at.isoformat(), feedback_available=False)


@csrf.exempt
@api.get('/device/valve-command')
def device_valve_command():
    # Deliver only a fresh queued command to the device that owns it.
    device = authenticated_device()
    if not device:
        return jsonify(error='Invalid device credentials'), 401

    pending = (ValveEvent.query.filter_by(device_id=device.id, reported_state='queued')
               .order_by(ValveEvent.requested_at.desc()).all())
    if not pending:
        return jsonify(command=None)

    event = pending[0]
    for superseded in pending[1:]:
        superseded.reported_state = 'superseded'
        db.session.add(superseded)
    expire_stale_valve_command(event)
    if event.reported_state == 'expired':
        return jsonify(command=None)

    db.session.commit()
    return jsonify(
        id=event.id,
        command=event.command,
        requested_at=event.requested_at.isoformat(),
    )


@csrf.exempt
@api.post('/device/valve-command/<int:event_id>/acknowledge')
def acknowledge_device_valve_command(event_id):
    # Persist whether the kiosk applied or rejected a delivered command.
    device = authenticated_device()
    if not device:
        return jsonify(error='Invalid device credentials'), 401
    event = ValveEvent.query.filter_by(id=event_id, device_id=device.id).first()
    if not event:
        return jsonify(error='Valve command not found for this device'), 404
    payload = request.get_json(silent=True) or {}
    result = payload.get('result')
    if result not in ('applied', 'rejected', 'auto_closed'):
        return jsonify(error='result must be applied, rejected, or auto_closed'), 400
    if result == 'auto_closed':
        if event.command != 'open' or event.reported_state not in (
            'queued', 'applied', 'expired', 'auto_closed',
        ):
            return jsonify(error='Only an active open command can be reported auto-closed'), 409
    elif event.reported_state != 'queued':
        return jsonify(error='Valve command is no longer pending'), 409
    event.reported_state = result
    event.feedback_available = False
    db.session.add(event)
    db.session.commit()
    return jsonify(id=event.id, reported_state=event.reported_state,
                   feedback_available=event.feedback_available)


@api.get('/control/status')
@login_required
def valve_status():
    # Return the latest command delivery state for the signed-in dashboard.
    device = Device.query.first()
    event = (ValveEvent.query.filter_by(device_id=device.id)
             .order_by(ValveEvent.requested_at.desc()).first()) if device else None
    expire_stale_valve_command(event)
    if not event:
        return jsonify(command=None, status='unknown', feedback_available=False)
    return jsonify(reported_state=event.reported_state, feedback_available=event.feedback_available,
                   command=event.command, status=event.reported_state,
                   requested_at=event.requested_at.isoformat())
