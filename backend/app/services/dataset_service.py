"""Turn an uploaded CSV / Excel file into a table users can query in English.

A hosted NeuroSQL cannot reach a database on the visitor's laptop, so uploads
are the way to bring your own data: each user gets one private SQLite file
(instance/datasets/user_<id>.db) exposed through a normal connection, with one
table per uploaded file.
"""
import csv
import io
import os
import re
import sqlite3
from typing import Any, Dict, List, Tuple

from flask import current_app

from app import db
from app.models import DatabaseConnection

DATASET_CONNECTION_NAME = 'My Datasets (SQLite)'
ALLOWED_EXTENSIONS = ('.csv', '.xlsx')
MAX_ROWS = 100_000
MAX_COLUMNS = 100

_IDENT_STRIP = re.compile(r'[^0-9a-zA-Z_]+')


class DatasetError(ValueError):
    """A user-correctable problem with an uploaded file."""


def dataset_db_path(user_id: int) -> str:
    folder = os.path.join(current_app.instance_path, 'datasets')
    os.makedirs(folder, exist_ok=True)
    return os.path.abspath(os.path.join(folder, f'user_{int(user_id)}.db'))


def ensure_dataset_connection(user) -> DatabaseConnection:
    conn = DatabaseConnection.query.filter_by(
        user_id=user.id, name=DATASET_CONNECTION_NAME).first()
    path = dataset_db_path(user.id)
    if conn:
        if conn.database != path:       # instance dir moved between deploys
            conn.database = path
            db.session.commit()
        return conn
    conn = DatabaseConnection(user_id=user.id, name=DATASET_CONNECTION_NAME,
                              db_type='sqlite', host='', port=0, database=path,
                              username='', password='', is_active=False)
    db.session.add(conn)
    db.session.commit()
    return conn


def sanitize_identifier(raw: str, fallback: str) -> str:
    name = _IDENT_STRIP.sub('_', str(raw or '').strip()).strip('_').lower()
    if not name:
        name = fallback
    if name[0].isdigit():
        name = f'{fallback}_{name}'
    return name[:60]


def _unique(names: List[str]) -> List[str]:
    seen: Dict[str, int] = {}
    out = []
    for n in names:
        if n in seen:
            seen[n] += 1
            n = f'{n}_{seen[n]}'
        else:
            seen[n] = 0
        out.append(n)
    return out


def _read_csv(data: bytes) -> List[list]:
    try:
        text = data.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = data.decode('latin-1')
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=',;\t|')
    except csv.Error:
        dialect = csv.excel
    return [row for row in csv.reader(io.StringIO(text), dialect)]


def _read_xlsx(data: bytes) -> List[list]:
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise DatasetError('That does not look like a valid .xlsx file.')
    ws = wb.worksheets[0]
    return [list(r) for r in ws.iter_rows(values_only=True)]


def _coerce(value):
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        return value if value != '' else None
    return value


def _infer_type(values: List[Any]) -> str:
    present = [v for v in values if v is not None]
    if not present:
        return 'TEXT'
    kind = 'INTEGER'
    for v in present:
        if isinstance(v, bool):
            continue
        if isinstance(v, int):
            continue
        if isinstance(v, float):
            kind = 'REAL' if v != int(v) or kind == 'REAL' else kind
            continue
        if isinstance(v, str):
            try:
                int(v.replace(',', ''))
                continue
            except ValueError:
                pass
            try:
                float(v.replace(',', ''))
                kind = 'REAL'
                continue
            except ValueError:
                return 'TEXT'
        return 'TEXT'
    return kind


def _cast(value, sql_type: str):
    if value is None or sql_type == 'TEXT':
        return None if value is None else str(value)
    if isinstance(value, str):
        value = value.replace(',', '')
    try:
        return int(value) if sql_type == 'INTEGER' else float(value)
    except (TypeError, ValueError):
        return None


def parse_upload(filename: str, data: bytes) -> Tuple[List[str], List[list]]:
    ext = os.path.splitext(filename or '')[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise DatasetError('Upload a .csv or .xlsx file.')
    raw = _read_csv(data) if ext == '.csv' else _read_xlsx(data)
    raw = [r for r in raw if r and any(_coerce(c) is not None for c in r)]
    if len(raw) < 2:
        raise DatasetError('The file needs a header row and at least one data row.')

    header = raw[0]
    if len(header) > MAX_COLUMNS:
        raise DatasetError(f'Too many columns (max {MAX_COLUMNS}).')
    columns = _unique([sanitize_identifier(h, f'col{i + 1}')
                       for i, h in enumerate(header)])
    body = raw[1:]
    if len(body) > MAX_ROWS:
        raise DatasetError(f'Too many rows (max {MAX_ROWS:,}).')
    width = len(columns)
    rows = [[_coerce(c) for c in (list(r) + [None] * width)[:width]] for r in body]
    return columns, rows


def import_dataset(user, filename: str, data: bytes, table_name: str = None) -> Dict[str, Any]:
    columns, rows = parse_upload(filename, data)
    base = os.path.splitext(os.path.basename(filename))[0]
    table = sanitize_identifier(table_name or base, 'dataset')

    types = [_infer_type([r[i] for r in rows]) for i in range(len(columns))]
    cleaned = [[_cast(v, types[i]) for i, v in enumerate(r)] for r in rows]

    col_sql = ', '.join(f'"{c}" {t}' for c, t in zip(columns, types))
    marks = ', '.join('?' * len(columns))
    path = dataset_db_path(user.id)
    con = sqlite3.connect(path)
    try:
        con.execute(f'DROP TABLE IF EXISTS "{table}"')
        con.execute(f'CREATE TABLE "{table}" ({col_sql})')
        con.executemany(f'INSERT INTO "{table}" VALUES ({marks})', cleaned)
        con.commit()
    finally:
        con.close()

    conn = ensure_dataset_connection(user)
    return {'table': table, 'columns': list(zip(columns, types)),
            'row_count': len(cleaned), 'connection_id': conn.id}


def list_datasets(user) -> List[Dict[str, Any]]:
    path = dataset_db_path(user.id)
    if not os.path.exists(path):
        return []
    con = sqlite3.connect(path)
    try:
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        out = []
        for t in tables:
            cols = [r[1] for r in con.execute(f'PRAGMA table_info("{t}")')]
            n = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            out.append({'table': t, 'columns': cols, 'row_count': n})
        return out
    finally:
        con.close()


def drop_dataset(user, table: str) -> bool:
    table = sanitize_identifier(table, 'dataset')
    path = dataset_db_path(user.id)
    if not os.path.exists(path):
        return False
    con = sqlite3.connect(path)
    try:
        exists = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table,)).fetchone()
        if not exists:
            return False
        con.execute(f'DROP TABLE "{table}"')
        con.commit()
        return True
    finally:
        con.close()
