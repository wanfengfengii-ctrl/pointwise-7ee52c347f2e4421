"""Runtime wiring for the independent site (field) loop-check service."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from field.service import FieldStore


class FieldRuntime:
    def __init__(self, database: str | Path):
        self.database = Path(database).resolve()
        self._closed = False

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        if self._closed:
            raise RuntimeError('field runtime is closed')
        db = sqlite3.connect(self.database, timeout=5, isolation_level=None)
        try:
            db.execute('PRAGMA foreign_keys = ON')
            yield db
        finally:
            db.close()

    def close(self) -> None:
        self._closed = True


def open_field_runtime(database: str | Path) -> FieldRuntime:
    runtime = FieldRuntime(database)
    try:
        with runtime.connection() as db:
            with db:
                db.execute('BEGIN IMMEDIATE')
                FieldStore(db).initialize()
    except BaseException:
        runtime.close()
        raise
    return runtime
