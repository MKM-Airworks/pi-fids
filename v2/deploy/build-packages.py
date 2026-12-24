"""Build matching Windows x64 and Ubuntu Pi-FIDS release kits."""
import argparse
import html
from importlib.metadata import distribution
import json
from pathlib import Path
import re
import shutil
import tarfile
import tempfile
import zipfile
import sys

V2 = Path(__file__).resolve().parents[1]
SETUP = V2 / 'deploy/windows/setup'
UBUNTU = V2 / 'deploy/ubuntu'

WINDOWS_SCRIPTS = {
    'Manager': ('Initialize-Manager.py', 'Install-Manager.cmd', 'Install-Manager.ps1',
                'Install-ClockHelper.ps1', 'clock_helper.py',
                'Run-Manager.pyw', 'Open-Manager.ps1', 'Prepare-Display.cmd',
                'Prepare-Display.ps1', 'Prepare-Recovery.ps1', 'Start-Recovered-Manager.ps1',
                'Backup-Recovery-ja-en.md'),
    'Display': ('Install-Display.cmd', 'Install-Display.ps1', 'Run-Receiver.pyw',
                'Configure-DisplayPower.ps1', 'USB-INSTALL-ja.md', 'USB-INSTALL-en.md',
                'Open-Display.ps1', 'Hide-Taskbar.ps1', 'Update-DisplayStartup.cmd',
                'Update-DisplayStartup.ps1'),
}


def populate(root, role, download_files):
    shutil.copytree(V2 / 'pifids', root / 'v2/pifids',
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc', 'ror-inventory.json', 'ror_known_hosts', 'ror-panel-key.json'))
    (root / 'guides').mkdir()
    for language in ('ja', 'en'):
        guide = 'operator-quick-guide-' + language + '.md'
        shutil.copy2(V2 / 'docs' / guide, root / 'guides' / guide)
    if role == 'Manager':
        (root / 'downloads').mkdir()
        for file in download_files:
            shutil.copy2(file, root / 'downloads')


def ubuntu(output, role, version, displays=()):
    name = f'Pi-FIDS-{role}-{version}-ubuntu'
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary) / name
        populate(root, role, displays)
        for name_in in ('install.py', 'launch.py'):
            shutil.copy2(UBUNTU / name_in, root)
        if role == 'Display':
            for name_in in ('Install-Display.sh', 'setup-display.py', 'configure-display-system.py',
                            'USB-INSTALL-ja.md', 'USB-INSTALL-en.md'):
                shutil.copy2(UBUNTU / name_in, root)
            (root / 'Install-Display.sh').chmod(0o755)
        shutil.copy2(UBUNTU / (role.lower()+'.html'), root / 'START-HERE.html')
        (root / 'ROLE').write_text(role.lower(), encoding='utf-8')
        path = output / (name + '.tar.gz')
        with tarfile.open(path, 'w:gz') as archive:
            archive.add(root, arcname=root.name)
    return path


def read_initial_admin(path):
    if path is None:return None
    sys.path.insert(0,str(V2))
    from pifids.security import Security
    account=json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(account,dict) or set(account)!={'username','password'}:
        raise ValueError('Initial admin file must contain only username and password')
    Security.validate_user(account['username'],account['password'],'admin')
    return account


def initial_login_page(account):
    if account:
        user,password=html.escape(account['username']),html.escape(account['password'])
        content=f'<p>ユーザー名 / Username: <code>{user}</code></p><p>初期パスワード / Initial password: <code>{password}</code></p><p>このZIPには初期認証情報が含まれます。公開サイトやGitHubへアップロードしないでください。設置後は⑥ユーザー管理から変更できます。</p><p>This private kit contains initial credentials. Keep it out of public websites and GitHub. Change the password in section 6 after installation.</p>'
    else:
        content='<p>初回起動時に管理者を登録してください。このZIPには共通パスワードはありません。</p><p>Create the first administrator at initial launch. This public kit has no shared password.</p>'
    return '<!doctype html><html lang="ja"><meta charset="utf-8"><title>Pi-FIDS Initial Login</title><style>body{font:18px/1.8 system-ui;max-width:48rem;margin:3rem auto;padding:1rem}code{font-size:1.2em}</style><h1>初期ログイン / Initial login</h1>'+content+'</html>'


def windows(output, role, version, runtime, displays=(), initial_admin=None):
    import tzdata
    if initial_admin is not None and role!='Manager':
        raise ValueError('Initial admin credentials are only for a private manager kit')
    private='-private' if initial_admin is not None else ''
    path = output / f'Pi-FIDS-{role}-{version}{private}-win-x64.zip'
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        populate(root, role, displays)
        for filename in WINDOWS_SCRIPTS[role]:
            shutil.copy2(SETUP / filename, root)
        guide = 'DISPLAY-START-HERE.html' if role == 'Display' else 'START-HERE.html'
        shutil.copy2(SETUP / guide, root / 'START-HERE.html')
        if role=='Manager':
            (root/'INITIAL-LOGIN.html').write_text(initial_login_page(initial_admin),encoding='utf-8')
            if initial_admin is not None:
                (root/'initial-admin.local.json').write_text(json.dumps(initial_admin),encoding='utf-8')
        shutil.copytree(Path(tzdata.__file__).parent, root/'v2/tzdata',
                        ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        metadata = distribution('tzdata')
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as archive:
            for entry in metadata.files or ():
                if 'licenses' in entry.parts:
                    archive.write(metadata.locate_file(entry), 'licenses/tzdata/' + entry.name)
            for file in sorted(root.rglob('*')):
                if file.is_file():
                    archive.write(file, file.relative_to(root).as_posix())
            with zipfile.ZipFile(runtime) as embedded:
                if not {'python.exe','pythonw.exe'} <= set(embedded.namelist()):
                    raise ValueError('Use the official Windows x64 embeddable Python ZIP')
                for entry in embedded.infolist():
                    if entry.is_dir():
                        continue
                    name = Path(entry.filename)
                    if name.is_absolute() or '..' in name.parts:
                        raise ValueError('Invalid Windows runtime archive')
                    value = embedded.read(entry)
                    if name.suffix == '._pth':
                        value += b'\n..\\v2\n'
                    archive.writestr('runtime/'+name.as_posix(), value)
    if initial_admin is not None:path.chmod(0o600)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--windows-runtime', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--version', required=True)
    parser.add_argument('--windows-initial-admin-config',type=Path,help='Private JSON with username/password; creates an additional private Windows manager ZIP, never a display or public kit credential')
    args = parser.parse_args()
    account=read_initial_admin(args.windows_initial_admin_config)
    if not re.fullmatch('[A-Za-z0-9.-]+',args.version):
        parser.error('Use a version containing letters, digits, dots or hyphens')
    args.output.mkdir(parents=True, exist_ok=True)
    output, version = args.output, args.version
    win = windows(output, 'Display', version, args.windows_runtime)
    linux = ubuntu(output, 'Display', version)
    for path in (win, linux, windows(output,'Manager',version,args.windows_runtime,(win,linux)),
                 ubuntu(output,'Manager',version,(win,linux))):
        print(path)
    if account:
        print(windows(output,'Manager',version,args.windows_runtime,(win,linux),initial_admin=account))


if __name__ == '__main__':
    main()
