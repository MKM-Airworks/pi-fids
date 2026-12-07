"""Consistent handover archives with deliberately fenced management accounts."""
import json
from .security import Security
from .backup import Backups
from .store import Store


def export_archive(root, auth_name, users=None):
    class ExportSecurity(Security):
        def users(self):
            return users if users is not None else super().users()
    security=ExportSecurity(root/auth_name)
    backups=Backups(Store(root/'manager.sqlite'),security)
    result=backups.create()
    return backups.path(result['id'])
