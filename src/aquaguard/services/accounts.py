from aquaguard.models import MaintenanceRecord, ValveEvent


class AccountManagementService:
    # Enforce account rules and protect the administrator audit trail.
    ALLOWED_ROLES = frozenset({'super_admin', 'admin', 'maintenance'})

    def __init__(self, session, user_model):
        self._session = session
        self._user_model = user_model

    def create_account(self, username: str, password: str, role: str,
                       must_change_password: bool = False):
        # Create an authorized account with a hashed password.
        username = username.strip()
        if len(username) < 3:
            raise ValueError('Username must contain at least 3 characters.')
        if len(password) < 12:
            raise ValueError('Password must contain at least 12 characters.')
        if role not in self.ALLOWED_ROLES:
            raise ValueError('Select a valid staff or user role.')
        if self._session.query(self._user_model).filter_by(username=username).first():
            raise ValueError('That username already exists.')
        if role == 'super_admin' and self._session.query(self._user_model).filter_by(
            role='super_admin',
        ).first():
            raise ValueError('A super administrator already exists.')

        account = self._user_model(username=username, role=role)
        account.set_password(password)
        account.must_change_password = must_change_password
        self._session.add(account)
        self._session.commit()
        return account

    def list_accounts(self):
        # Keep account listings deterministic by username.
        return (
            self._session.query(self._user_model)
            .order_by(self._user_model.username.asc())
            .all()
        )

    def delete_account(self, account_id: int, requesting_user_id: int):
        # Delete only an account with no own activity or protected-admin status.
        account = self._session.get(self._user_model, account_id)
        if not account:
            raise ValueError('That account no longer exists.')
        if account.id == requesting_user_id:
            raise ValueError('You cannot delete your own account.')
        if account.role == 'super_admin':
            super_admins = self._session.query(self._user_model).filter_by(
                role='super_admin',
            ).all()
            if account.is_active and sum(user.is_active for user in super_admins) <= 1:
                raise ValueError('The last super administrator cannot be deleted.')

        has_maintenance_history = self._session.query(MaintenanceRecord).filter_by(
            recorded_by=account.id,
        ).first()
        has_valve_history = self._session.query(ValveEvent).filter_by(
            user_id=account.id,
        ).first()
        if has_maintenance_history or has_valve_history:
            raise ValueError('This account has recorded activity and cannot be deleted without removing its audit history.')

        self._session.delete(account)
        self._session.commit()
        return account

    def update_role(self, account_id: int, role: str, requesting_user_id: int):
        # Change a manageable staff role without allowing self changes.
        if role not in ('admin', 'maintenance'):
            raise ValueError('Select a valid administrator or maintenance role.')
        account = self._get_managed_account(account_id, requesting_user_id)
        account.role = role
        self._session.add(account)
        self._session.commit()
        return account

    def set_account_active(self, account_id: int, is_active: bool, requesting_user_id: int):
        # Disable or re-enable staff while retaining the last-admin safeguard.
        account = self._get_managed_account(account_id, requesting_user_id)
        if not is_active and account.role == 'super_admin' and account.is_active:
            active_super_admins = self._session.query(self._user_model).filter_by(
                role='super_admin',
                is_active=True,
            ).all()
            if len(active_super_admins) <= 1:
                raise ValueError('The last active super administrator cannot be deactivated.')
        account.is_active = is_active
        self._session.add(account)
        self._session.commit()
        return account

    def reset_password(self, account_id: int, password: str, requesting_user_id: int):
        # Set a temporary password that must be changed at next login.
        if len(password) < 12:
            raise ValueError('Temporary password must contain at least 12 characters.')
        account = self._get_managed_account(account_id, requesting_user_id)
        account.set_password(password)
        account.must_change_password = True
        self._session.add(account)
        self._session.commit()
        return account

    def change_password(self, account_id: int, password: str, confirmation: str):
        # Replace a temporary password after confirming it and preventing reuse.
        if len(password) < 12:
            raise ValueError('Password must contain at least 12 characters.')
        if password != confirmation:
            raise ValueError('The passwords do not match.')
        account = self._session.get(self._user_model, account_id)
        if not account or not account.is_active:
            raise ValueError('This account is unavailable.')
        if account.check_password(password):
            raise ValueError('Choose a password different from the temporary password.')
        account.set_password(password)
        account.must_change_password = False
        self._session.add(account)
        self._session.commit()
        return account

    def _get_managed_account(self, account_id: int, requesting_user_id: int):
        # Apply shared safeguards before account changes.
        account = self._session.get(self._user_model, account_id)
        if not account:
            raise ValueError('That account no longer exists.')
        if account.id == requesting_user_id:
            raise ValueError('You cannot change your own account from this page.')
        if account.role == 'super_admin':
            raise ValueError('Super administrator accounts cannot be changed here.')
        return account
