"""Initialize a new installation with optional privately provisioned admin data."""
import argparse
import json
import secrets
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent/'v2'))
from pifids.store import Store
from pifids.security import Security, write_private, password_hash
from pifids import sites


def read_admin(path):
    if path is None:return None
    account=json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(account,dict) or set(account)!={'username','password'}:
        raise ValueError('Initial admin file must contain only username and password')
    Security.validate_user(account['username'],account['password'],'admin')
    return account


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--root', required=True)
    parser.add_argument('--airport',type=sites.airport_code, required=True)
    parser.add_argument('--timezone',type=sites.timezone_name, required=True)
    parser.add_argument('--lan-address',required=True)
    bundled=Path(__file__).with_name('initial-admin.local.json')
    parser.add_argument('--initial-admin-config',type=Path,default=bundled if bundled.exists() else None)
    parser.add_argument('--check-only',action='store_true')
    args=parser.parse_args()
    account=read_admin(args.initial_admin_config)
    if args.check_only:
        print('Airport, timezone and optional admin configuration verified')
        return
    root=Path(args.root)
    data=root/'data'
    data.mkdir(parents=True,exist_ok=True)
    store=Store(data/'manager.sqlite')
    store.configure_site(args.airport,args.timezone)
    write_private(data/'site.json',dict(airport=args.airport,timezone=args.timezone,lanAddress=args.lan_address),exclusive=True)
    salt=secrets.token_hex(16)
    write_private(data/'lan-auth.json',dict(airport=args.airport,timezone=args.timezone,username='unused-lan-only',salt=salt,passwordHash=password_hash(secrets.token_urlsafe(48),salt),terminals={}),exclusive=True)
    if account:
        Security(data/'lan-auth.json').bootstrap(account['username'],account['password'])
        with store.as_actor({'username':account['username'],'role':'admin'}):
            store.record_audit(args.airport,'user.bootstrap',account['username'],None,{'role':'admin','active':True})
        print('Initial administrator configured')
    print('Installation initialized')


if __name__=='__main__':main()
