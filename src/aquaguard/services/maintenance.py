from datetime import datetime, timezone

from aquaguard.models import Device, Filter, MaintenanceRecord


class MaintenanceService:
    def __init__(self, session):
        self._session = session

    def register_filter(self, device_id: int, filter_type: str, installed_at: datetime):
        filter_type = filter_type.strip()
        if not filter_type:
            raise ValueError('Enter the filter type.')
        self._validate_not_future(installed_at, 'Installation date')
        if not self._session.get(Device, device_id):
            raise ValueError('Unknown device.')

        active_filters = (
            self._session.query(Filter)
            .filter_by(device_id=device_id, status='active')
            .all()
        )
        for active_filter in active_filters:
            active_filter.status = 'replaced'
            self._session.add(active_filter)

        filter_record = Filter(
            device_id=device_id,
            filter_type=filter_type,
            installed_at=installed_at,
            status='active',
        )
        self._session.add(filter_record)
        self._session.commit()
        return filter_record

    def record_service(self, filter_id: int, action: str, event_date: datetime,
                       notes: str = '', recorded_by: int = None):
        action = action.strip()
        if not action:
            raise ValueError('Enter a maintenance action.')
        self._validate_not_future(event_date, 'Service date')
        filter_record = self._session.get(Filter, filter_id)
        if not filter_record:
            raise ValueError('Unknown filter.')

        record = MaintenanceRecord(
            filter_id=filter_record.id,
            event_date=event_date,
            action=action,
            notes=notes.strip(),
            recorded_by=recorded_by,
        )
        self._session.add(record)
        if action.lower() in ('replaced', 'replacement'):
            filter_record.replaced_at = event_date
            filter_record.status = 'replaced'
            self._session.add(filter_record)
        self._session.commit()
        return record

    @staticmethod
    def _validate_not_future(value: datetime, label: str):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        if value.date() > datetime.now(timezone.utc).date():
            raise ValueError(f'{label} cannot be in the future.')
