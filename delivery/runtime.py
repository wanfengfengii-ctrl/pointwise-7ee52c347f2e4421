import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from delivery.ledger import DeliveryLedger
from headset.store import BindingStore
from loopcheck.store import LoopCheckStore
from production.source import SourceSession
from receipt.catalog import ReceiptCatalog
from show.store import ProgramStore


class LiveRuntime:
    def __init__(self, database: str | Path):
        self.database = Path(database).resolve()
        self.source = SourceSession()
        self._closed = False

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        if self._closed:
            raise RuntimeError('live runtime is closed')
        db = sqlite3.connect(self.database, timeout=5, isolation_level=None)
        try:
            db.execute('PRAGMA foreign_keys = ON')
            yield db
        finally:
            db.close()

    def close_source(self) -> None:
        self.source.close()

    def close(self) -> None:
        self.close_source()
        self._closed = True


def open_runtime(database: str | Path) -> LiveRuntime:
    runtime = LiveRuntime(database)
    try:
        with runtime.connection() as db:
            with db:
                db.execute('BEGIN IMMEDIATE')
                ProgramStore(db).initialize()
                ReceiptCatalog(db).initialize()
                BindingStore(db).initialize()
                DeliveryLedger(db).initialize()
                LoopCheckStore(db).initialize()
    except BaseException:
        runtime.close()
        raise
    return runtime
