# Keep account provisioning on the trusted server instead of the web surface.
import argparse
import getpass
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / 'src'))

from aquaguard import create_app
from aquaguard.extensions import db
from aquaguard.models import User
from aquaguard.services import AccountManagementService


parser = argparse.ArgumentParser(description='Provision AquaGuard users from the trusted server terminal.')
subparsers = parser.add_subparsers(dest='action', required=True)

add_parser = subparsers.add_parser('add', help='Create an authorized staff account')
add_parser.add_argument('--username', required=True)
add_parser.add_argument(
    '--role',
    choices=sorted(AccountManagementService.ALLOWED_ROLES),
    required=True,
)

subparsers.add_parser('list', help='List account names and roles')
args = parser.parse_args()

app = create_app()
with app.app_context():
    accounts = AccountManagementService(db.session, User)
    if args.action == 'list':
        for account in accounts.list_accounts():
            print(f'{account.id}\t{account.username}\t{account.role}')
    else:
        password = getpass.getpass('Temporary password: ')
        confirmation = getpass.getpass('Confirm password: ')
        if password != confirmation:
            raise SystemExit('Password confirmation does not match.')

        try:
            account = accounts.create_account(args.username, password, args.role)
        except ValueError as error:
            raise SystemExit(str(error)) from error
        print(f'Created {account.role} account: {account.username}')
