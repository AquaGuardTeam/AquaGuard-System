import json
import re
import secrets
import sqlite3
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app, g


_IDENTIFIER = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')


def _quote_identifier(identifier):
    if not _IDENTIFIER.fullmatch(identifier):
        raise ValueError(f'Invalid database identifier: {identifier}')
    return f'"{identifier}"'


def _serialize(value):
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    if isinstance(value, bool):
        return int(value)
    return value


class Predicate:
    # Represent a safe model-column comparison for query construction.
    def __init__(self, column, operator, value):
        self.column = column
        self.operator = operator
        self.value = value

    def sql(self):
        name = _quote_identifier(self.column.name)
        if self.value is None and self.operator in ('=', '!='):
            return (f'{name} IS {"NOT " if self.operator == "!=" else ""}NULL', ())
        return f'{name} {self.operator} ?', (_serialize(self.value),)


class Column:
    # Expose model attributes and build typed query predicates.
    def __init__(self, name):
        self.name = name
        self.owner = None

    def __set_name__(self, owner, name):
        self.owner = owner

    def __get__(self, instance, owner):
        if instance is None:
            return self
        return instance.__dict__.get(self.name)

    def __set__(self, instance, value):
        instance.__dict__[self.name] = value

    def __eq__(self, value):
        return Predicate(self, '=', value)

    def __ne__(self, value):
        return Predicate(self, '!=', value)

    def __ge__(self, value):
        return Predicate(self, '>=', value)

    def __gt__(self, value):
        return Predicate(self, '>', value)

    def __le__(self, value):
        return Predicate(self, '<=', value)

    def __lt__(self, value):
        return Predicate(self, '<', value)

    def desc(self):
        return Order(self, 'DESC')

    def asc(self):
        return Order(self, 'ASC')


class Order:
    def __init__(self, column, direction):
        self.column = column
        self.direction = direction


class Model:
    # Provide the shared model fields, defaults, and row conversion used by the SQLite/D1 adapter.
    __table__ = ''
    __columns__ = ()
    __datetime_fields__ = ()
    __boolean_fields__ = ()
    __defaults__ = {}

    def __init__(self, **values):
        for column in self.__columns__:
            if column == 'id' and not values.get(column):
                value = secrets.randbelow(2**53 - 1) + 1
            elif column in values:
                value = values[column]
            elif column in self.__defaults__:
                value = self.__defaults__[column]()
            else:
                value = None
            setattr(self, column, value)
        self._persisted = values.get('_persisted', False)

    @classmethod
    def from_row(cls, row):
        values = dict(row)
        for column in cls.__datetime_fields__:
            if values.get(column) is not None:
                values[column] = datetime.fromisoformat(values[column])
        for column in cls.__boolean_fields__:
            if values.get(column) is not None:
                values[column] = bool(values[column])
        values['_persisted'] = True
        return cls(**values)

    def to_row(self):
        return {column: _serialize(getattr(self, column)) for column in self.__columns__}


class D1Client:
    # Send parameterized SQL to the remote D1 gateway.
    def __init__(self, gateway_url):
        self._gateway_url = gateway_url.rstrip('/')

    def query(self, sql, parameters=()):
        response = self._request('/query', {
            'sql': sql,
            'params': [_serialize(value) for value in parameters],
        })
        return response['results']

    def batch(self, statements):
        return self._request('/batch', {
            'statements': [
                {'sql': sql, 'params': [_serialize(value) for value in parameters]}
                for sql, parameters in statements
            ],
        })

    def _request(self, path, body):
        request = urllib.request.Request(
            f'{self._gateway_url}{path}',
            data=json.dumps(body).encode('utf-8'),
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                result = json.loads(response.read())
        except (urllib.error.URLError, TimeoutError) as error:
            raise RuntimeError(f'Cloudflare D1 gateway request failed: {error}') from error
        if not result.get('success'):
            raise RuntimeError(f'Cloudflare D1 query failed: {result.get("error", "unknown error")}')
        return result


class DatabaseClient:
    # Choose the D1 gateway or a local SQLite file at app startup.
    def __init__(self, app):
        gateway_url = app.config.get('D1_GATEWAY_URL')
        self._d1 = D1Client(gateway_url) if gateway_url else None
        self._memory_connection = None
        self._database_path = None

        if not self._d1:
            database_url = app.config.get('DATABASE_URL', 'sqlite:///aquaguard.db')
            if not database_url:
                database_url = 'sqlite:///aquaguard.db'
            if not database_url.startswith('sqlite:///'):
                raise RuntimeError('Local DATABASE_URL must use SQLite; production uses D1.')
            database_name = database_url[len('sqlite:///'):]
            if database_name in ('', ':memory:'):
                self._memory_connection = sqlite3.connect(':memory:', check_same_thread=False)
                self._memory_connection.row_factory = sqlite3.Row
            else:
                path = Path(database_name)
                if not path.is_absolute():
                    path = Path(app.instance_path) / path
                path.parent.mkdir(parents=True, exist_ok=True)
                self._database_path = path

    def query(self, sql, parameters=()):
        if self._d1:
            return self._d1.query(sql, parameters)
        connection = self._connect()
        try:
            cursor = connection.execute(sql, tuple(_serialize(v) for v in parameters))
            return [dict(row) for row in cursor.fetchall()]
        finally:
            if connection is not self._memory_connection:
                connection.close()

    def batch(self, statements):
        if not statements:
            return
        if self._d1:
            self._d1.batch(statements)
            return
        connection = self._connect()
        try:
            connection.execute('BEGIN')
            for sql, parameters in statements:
                connection.execute(sql, tuple(_serialize(v) for v in parameters))
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            if connection is not self._memory_connection:
                connection.close()

    def initialize(self):
        # Apply numbered SQL migrations when using local SQLite.
        if self._d1:
            return
        migrations_directory = Path(__file__).resolve().parents[2] / 'migrations'
        connection = self._connect()
        try:
            migration_files = sorted(migrations_directory.glob('[0-9][0-9][0-9][0-9]_*.sql'))
            for migration in migration_files:
                version = int(migration.name[:4])
                current_version = connection.execute('PRAGMA user_version').fetchone()[0]
                if version <= current_version:
                    continue
                connection.executescript(migration.read_text(encoding='utf-8'))
                connection.execute(f'PRAGMA user_version = {version}')
        finally:
            if connection is not self._memory_connection:
                connection.close()

    def drop_all(self):
        if self._d1:
            raise RuntimeError('D1 tables are managed by Wrangler migrations.')
        tables = (
            'valve_events', 'dispensing_events', 'alerts', 'filter_assessments',
            'maintenance_records', 'filters', 'sensor_readings', 'devices', 'users',
        )
        self.batch([(f'DROP TABLE IF EXISTS {_quote_identifier(table)}', ()) for table in tables])
        connection = self._connect()
        try:
            connection.execute('PRAGMA user_version = 0')
        finally:
            if connection is not self._memory_connection:
                connection.close()

    def _connect(self):
        if self._memory_connection:
            self._memory_connection.execute('PRAGMA foreign_keys = ON')
            return self._memory_connection
        connection = sqlite3.connect(self._database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys = ON')
        return connection


class Query:
    # Build small SELECT queries without exposing raw SQL to route code.
    def __init__(self, session, model):
        self._session = session
        self._model = model
        self._predicates = []
        self._orders = []
        self._limit = None

    def filter_by(self, **values):
        for name, value in values.items():
            if name not in self._model.__columns__:
                raise ValueError(f'Unknown {self._model.__name__} field: {name}')
            self._predicates.append(Predicate(Column(name), '=', value))
        return self

    def filter(self, *predicates):
        if not all(isinstance(predicate, Predicate) for predicate in predicates):
            raise TypeError('Query.filter expects model field comparisons.')
        self._predicates.extend(predicates)
        return self

    def order_by(self, *orders):
        if not all(isinstance(order, Order) for order in orders):
            raise TypeError('Query.order_by expects model field sort orders.')
        self._orders.extend(orders)
        return self

    def limit(self, count):
        if count < 0:
            raise ValueError('Query limit cannot be negative.')
        self._limit = count
        return self

    def get(self, identifier):
        return self.filter_by(id=identifier).first()

    def first(self):
        self._limit = 1
        rows = self.all()
        return rows[0] if rows else None

    def one(self):
        rows = self.all()
        if len(rows) != 1:
            raise LookupError(f'Expected exactly one {self._model.__name__}, found {len(rows)}.')
        return rows[0]

    def all(self):
        table = _quote_identifier(self._model.__table__)
        columns = ', '.join(_quote_identifier(name) for name in self._model.__columns__)
        sql = f'SELECT {columns} FROM {table}'
        parameters = []
        if self._predicates:
            parts = []
            for predicate in self._predicates:
                part, values = predicate.sql()
                parts.append(part)
                parameters.extend(values)
            sql += ' WHERE ' + ' AND '.join(parts)
        if self._orders:
            order_parts = [
                f'{_quote_identifier(order.column.name)} {order.direction}'
                for order in self._orders
            ]
            sql += ' ORDER BY ' + ', '.join(order_parts)
        if self._limit is not None:
            sql += ' LIMIT ?'
            parameters.append(self._limit)
        rows = self._session._database.query(sql, parameters)
        return [self._model.from_row(row) for row in rows]

class Session:
    # Track model changes and batch inserts or updates on commit.
    def __init__(self, database):
        self._database = database
        self._pending = []

    def query(self, model):
        return Query(self, model)

    def add(self, model):
        if not isinstance(model, Model):
            raise TypeError('Only AquaGuard model instances can be added.')
        if model not in self._pending:
            self._pending.append(model)

    def flush(self):
        if not self._pending:
            return
        statements = []
        for model in self._pending:
            table = _quote_identifier(model.__table__)
            row = model.to_row()
            if model._persisted:
                update_columns = [column for column in model.__columns__ if column != 'id']
                assignments = ', '.join(f'{_quote_identifier(column)} = ?' for column in update_columns)
                sql = f'UPDATE {table} SET {assignments} WHERE "id" = ?'
                values = tuple(row[column] for column in update_columns) + (model.id,)
            else:
                columns = ', '.join(_quote_identifier(name) for name in model.__columns__)
                placeholders = ', '.join('?' for _ in model.__columns__)
                sql = f'INSERT INTO {table} ({columns}) VALUES ({placeholders})'
                values = tuple(row[column] for column in model.__columns__)
            statements.append((sql, values))
        self._database.batch(statements)
        for model in self._pending:
            model._persisted = True
        self._pending.clear()

    def commit(self):
        self.flush()

    def delete(self, model):
        self.flush()
        sql = f'DELETE FROM {_quote_identifier(model.__table__)} WHERE "id" = ?'
        self._database.batch([(sql, (model.id,))])

    def get(self, model, identifier):
        return self.query(model).get(identifier)

    def remove(self):
        self._pending.clear()


class Database:
    # Attach the application database session and schema helpers to Flask.
    def init_app(self, app):
        app.extensions['aquaguard_database'] = DatabaseClient(app)
        app.teardown_appcontext(self._remove_session)

    @property
    def session(self):
        if '_aquaguard_db_session' not in g:
            g._aquaguard_db_session = Session(current_app.extensions['aquaguard_database'])
        return g._aquaguard_db_session

    def create_all(self):
        current_app.extensions['aquaguard_database'].initialize()

    def drop_all(self):
        current_app.extensions['aquaguard_database'].drop_all()

    @staticmethod
    def _remove_session(_error=None):
        active_session = g.pop('_aquaguard_db_session', None)
        if active_session:
            active_session.remove()


db = Database()


class QueryDescriptor:
    def __get__(self, instance, owner):
        return db.session.query(owner)


Model.query = QueryDescriptor()
