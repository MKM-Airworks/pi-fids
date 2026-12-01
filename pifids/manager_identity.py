"""Local machine identity; roles are configured, never inferred as HA status."""
import html
import json
import socket
from pathlib import Path


def identity(database):
    role = 'unassigned'
    try:
        role = json.loads(Path(database).with_name('manager-identity.json').read_text(encoding='utf-8-sig')).get('role', role)
    except (OSError, ValueError, AttributeError):
        pass
    if role not in ('primary', 'standby'):
        role = 'unassigned'
    return {'role':role, 'host':socket.gethostname()}


def banner(database, source=''):
    info=identity(database)
    role=info['role']
    label = {'primary':'主系', 'standby':'従系', 'unassigned':'役割未設定'}[role]
    escape = html.escape
    return (f'<div class="manager-identity {role}" role="status">'
            f'<strong>{label}</strong><span>{escape(info["host"])}</span>'
            '<small>設定された役割（切替は手動）</small></div>')
