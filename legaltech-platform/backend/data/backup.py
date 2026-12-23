"""Create a consistent, non-destructive SQLite backup using SQLite's backup API."""
import argparse
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import ROOT


def backup(source: Path, destination: Path):
    source, destination = source.resolve(), destination.resolve()
    if not source.is_file():
        raise ValueError('Source database does not exist; no empty database will be created.')
    if destination.exists() or source == destination:
        raise ValueError('Backup target already exists or points to the source. Choose a new file.')
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + '.partial')
    if temporary.exists():
        raise ValueError('A partial backup already exists; inspect it or choose a new target.')
    # sqlite3.Connection's own context manager commits but does NOT close files.
    # Explicitly close handles before the atomic rename, especially on Windows.
    with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as original, closing(sqlite3.connect(temporary)) as copied:
        original.backup(copied)
        if copied.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
            raise ValueError('SQLite backup failed integrity check; target was not published.')
    temporary.replace(destination)
    return destination


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT / 'demo.db')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    timestamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    target = args.output or ROOT / 'artifacts/backups' / f'{args.source.stem}-{timestamp}.sqlite3'
    print(backup(args.source, target))
