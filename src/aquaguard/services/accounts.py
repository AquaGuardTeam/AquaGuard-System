class AccountManagementService:
    ALLOWED_ROLES = frozenset({'super_admin', 'admin', 'maintenance'})

    def __init__(self, session, user_model):
        self._session = session
        self._user_model = user_model

    def create_account(self, username: str, password: str, role: str):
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
        self._session.add(account)
        self._session.commit()
        return account

    def list_accounts(self):
        return (
            self._session.query(self._user_model)
            .order_by(self._user_model.username.asc())
            .all()
        )
