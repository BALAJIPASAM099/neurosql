"""Where a user-supplied connection is allowed to point.

On a public deployment "connect to my database" is also "make the server open
whatever path / host I typed". Two things must not be reachable:

* SQLite files other than the bundled sample and the user's own uploads - the
  app's own ``neurosql.db`` holds every account's password hash.
* Private / loopback hosts for MySQL and PostgreSQL (the server's own network).

Both checks are strict in production and relaxed for local development, where
pointing at ``C:\data\my.db`` or ``localhost:3306`` is the whole point.
"""
import ipaddress
import os
import socket
from typing import Optional


def is_production() -> bool:
    return os.getenv('FLASK_ENV', '').lower() == 'production'


def _flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ('1', 'true', 'yes', 'on')


def _same_file(a: str, b: str) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def check_target(user_id: int, db_type: str, host: str, database: str) -> Optional[str]:
    """Return an error message if the target is not allowed, else None."""
    if db_type == 'sqlite':
        if _flag('ALLOW_ANY_SQLITE', not is_production()):
            return None
        from app.services.dataset_service import dataset_db_path
        from app.services.sample_data import sample_db_path
        path = os.path.abspath(os.path.expanduser(str(database or '').strip()))
        from app.services.practice_service import find_lab_key
        if _same_file(path, sample_db_path()) or _same_file(path, dataset_db_path(user_id)) \
                or find_lab_key(user_id, path):
            return None
        return ('On this deployment SQLite connections are limited to the '
                'sample store, your practice labs and your uploaded datasets. Use the Datasets '
                'page to bring your own data.')

    if _flag('BLOCK_PRIVATE_HOSTS', is_production()):
        try:
            infos = socket.getaddrinfo(str(host), None)
        except socket.gaierror:
            return None  # let the real connection attempt report the DNS error
        for info in infos:
            ip = ipaddress.ip_address(info[4][0].split('%')[0])
            if (ip.is_private or ip.is_loopback or ip.is_link_local
                    or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
                return ('That host resolves to a private network address, which '
                        'a public deployment cannot connect to.')
    return None
