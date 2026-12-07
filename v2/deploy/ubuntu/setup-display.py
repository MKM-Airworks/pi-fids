"""Interactive USB entry point; leaves existing installations untouched."""
import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
from urllib.parse import urlsplit

PACKAGE = Path(__file__).resolve().parent

def run(*args, **kw):
    return subprocess.run(args, check=True, **kw)

def yes(prompt):
    return input(prompt + ' [y/N]: ').strip().lower() in ('y', 'yes')

def main():
    parser = argparse.ArgumentParser(description='Pi-FIDS Ubuntu display USB setup')
    parser.add_argument('--connection', type=Path)
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    if sys.platform != 'linux' or os.geteuid() == 0:
        parser.error('Use the Ubuntu display desktop account, without sudo.')
    if (PACKAGE / 'ROLE').read_text().strip() != 'display':
        parser.error('Use the Display package.')
    root = Path.home() / '.local/share/pi-fids-display'
    config_root = Path(os.environ.get('XDG_CONFIG_HOME', Path.home()/'.config'))
    if not args.check_only and (root.exists() or (config_root/'systemd/user/pi-fids-display.service').exists() or (config_root/'autostart/pi-fids-display.desktop').exists()):
        parser.error('Existing installation preserved. This entry point is for fresh installation only.')
    path = args.connection
    if path is None:
        print('Select the terminal connection JSON issued by the manager. / 管理PCで発行した端末専用JSONを選んでください。')
        matches = sorted(PACKAGE.glob('*.connection.json'))
        for item in matches:
            print('  ' + str(item))
        value = input('Connection JSON path (drag & drop is supported): ').strip()
        parts = shlex.split(value)
        if len(parts) != 1:
            parser.error('Enter one connection file path.')
        path = Path(parts[0]).expanduser().resolve()
    # Authenticate feed and verify terminal identity before changing this PC.
    from install import validate_display
    cfg = validate_display(path)
    print('Airport / 空港:', cfg['airport'])
    print('Terminal / 端末:', cfg['displayId'])
    print('Manager / 管理PC:', cfg['source'])
    run('systemctl', '--user', 'show-environment', stdout=subprocess.DEVNULL)
    browser = any(shutil.which(n) for n in ('chromium', 'chromium-browser', 'google-chrome', 'microsoft-edge'))
    if args.check_only:
        print('Connection OK. Browser installed:', browser)
        return
    if not yes('Install on this PC? / このPCにインストールしますか？'):
        return
    if not browser:
        print('A browser is required. Chromium installation needs Internet and an administrator password.')
        if not yes('Install Chromium now? / Chromiumを導入しますか？'):
            parser.error('Install a supported browser, then run setup again.')
        if not shutil.which('snap'):
            parser.error('Snap is unavailable. Install Chrome/Edge/Chromium, then run setup again.')
        run('sudo', 'snap', 'install', 'chromium')
    run(sys.executable, str(PACKAGE/'install.py'), '--connection', str(path))
    if yes('Disable screen blanking, automatic lock and AC sleep? / 画面消灯・自動ロック・ACスリープを無効にしますか？'):
        keys = [('org.gnome.desktop.session', 'idle-delay', '0'),
                ('org.gnome.desktop.screensaver', 'lock-enabled', 'false'),
                ('org.gnome.desktop.screensaver', 'ubuntu-lock-on-suspend', 'false'),
                ('org.gnome.settings-daemon.plugins.power', 'sleep-inactive-ac-type', 'nothing')]
        before = []
        for schema, key, value in keys:
            old = subprocess.check_output(['gsettings', 'get', schema, key], text=True).strip()
            before.append([schema, key, old])
        backup = root/'data/desktop-before.json'
        backup.write_text(json.dumps(before, indent=2)+'\n')
        backup.chmod(0o600)
        for schema, key, value in keys:
            run('gsettings', 'set', schema, key, value)
    host = urlsplit(cfg['source']).hostname
    auto = yes('Enable automatic desktop login for this account? / このアカウントの自動ログインを有効にしますか？')
    ntp = yes('Use the manager as time server? / 管理PCを時刻同期先にしますか？')
    if auto or ntp:
        command = ['sudo', sys.executable, str(PACKAGE/'configure-display-system.py'), '--user', __import__('pwd').getpwuid(os.getuid()).pw_name]
        if auto: command.append('--auto-login')
        if ntp: command += ['--ntp-host', host]
        run(*command)
    print('Installed. Reboot later to check automatic login and full-screen display. / 再起動後に自動ログインと全画面表示を確認してください。')
    print('The terminal purpose/image is configured on the manager. / 用途・案内画像は管理PCで設定します。')
    if os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'):
        subprocess.Popen([sys.executable, str(root/'launch.py'), 'kiosk'], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print('Setup stopped. / 設定を中止しました:', type(error).__name__, file=sys.stderr)
        print('If installation already completed, do not reinstall; inspect the service and complete remaining settings. / 導入済みの場合は再実行せず残りの設定を確認してください。', file=sys.stderr)
        sys.exit(1)
