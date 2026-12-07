"""Configure GDM auto-login / timesyncd, preserving dated root-only backups."""
import argparse
from datetime import datetime, timezone
import ipaddress
import os
from pathlib import Path
import pwd
import re
import shutil
import subprocess

def daemon_config(text, user):
    lines = text.splitlines()
    result = []
    inside = False
    found = False
    for line in lines:
        if re.match(r'^\s*\[', line):
            if inside:
                result.extend(['AutomaticLoginEnable=true', 'AutomaticLogin='+user])
            inside = line.strip() == '[daemon]'
            found = found or inside
        if inside and re.match(r'^\s*(AutomaticLoginEnable|AutomaticLogin)\s*=', line):
            continue
        result.append(line)
    if inside:
        result.extend(['AutomaticLoginEnable=true', 'AutomaticLogin='+user])
    if not found:
        result.extend(['[daemon]', 'AutomaticLoginEnable=true', 'AutomaticLogin='+user])
    return '\n'.join(result)+'\n'

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--user', required=True)
    p.add_argument('--auto-login', action='store_true')
    p.add_argument('--ntp-host')
    a = p.parse_args()
    if os.geteuid() != 0: p.error('Administrator permission required.')
    account = pwd.getpwnam(a.user)
    if account.pw_uid < 1000 or not re.fullmatch(r'[a-z_][a-z0-9_-]*[$]?', a.user):
        p.error('Select a regular display desktop account.')
    # Only the invoking desktop account may be configured through sudo.
    if os.environ.get('SUDO_USER') != a.user:
        p.error('Use sudo from the display account.')
    if a.ntp_host:
        try:
            address = ipaddress.ip_address(a.ntp_host)
        except ValueError:
            if not re.fullmatch(r'(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?', a.ntp_host) or a.ntp_host in ('localhost',):
                p.error('Invalid manager time-server host.')
        else:
            if address.is_loopback or address.is_unspecified or address.is_multicast:
                p.error('Invalid manager time-server address.')
    gdm = Path('/etc/gdm3/custom.conf')
    if a.auto_login and not gdm.is_file(): p.error('GDM is not available; configure automatic login in System Settings.')
    if a.ntp_host:
        subprocess.run(['systemctl', 'cat', 'systemd-timesyncd.service'], check=True, stdout=subprocess.DEVNULL)
    os.umask(0o077)
    backup = Path('/var/backups/mkm-pifids-display')/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backup.mkdir(parents=True, mode=0o700)
    if a.auto_login:
        shutil.copy2(gdm, backup/'gdm-custom.conf.before')
        content = daemon_config(gdm.read_text(), a.user)
        gdm.write_text(content)
    if a.ntp_host:
        target = Path('/etc/systemd/timesyncd.conf.d/90-pifids.conf')
        target.parent.mkdir(exist_ok=True)
        if target.exists(): shutil.copy2(target, backup/'90-pifids.conf.before')
        else: (backup/'90-pifids.conf.did-not-exist').touch()
        # Windows offline LAN clock reports ~10s root dispersion. 30s accepts it;
        # this threshold is not a claim of clock accuracy or Internet UTC sync.
        target.write_text('[Time]\nNTP='+a.ntp_host+'\nFallbackNTP=\nRootDistanceMaxSec=30\n')
        subprocess.run(['systemctl', 'restart', 'systemd-timesyncd'], check=True)
    print('System settings saved; originals:', backup)
    print('Automatic login takes effect after reboot. / 自動ログインは再起動後に有効です。')

if __name__ == '__main__': main()
