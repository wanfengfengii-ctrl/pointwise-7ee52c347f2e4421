import json
import sqlite3
from dataclasses import asdict, dataclass

from production.seal import FrameProvenance


@dataclass(frozen=True, slots=True)
class AudioChannel:
    kind: str
    reader_id: str | None = None
    microphone_id: str | None = None
    headset_id: str | None = None

    def to_dict(self) -> dict:
        if self.kind == 'public':
            return {'kind': self.kind}
        return asdict(self)


@dataclass(frozen=True, slots=True)
class AudioContent:
    samples: tuple[int, ...]
    provenance: FrameProvenance
    receipt_order: int
    channel: AudioChannel

    def to_dict(self) -> dict:
        return {
            'samples': list(self.samples),
            'provenance': self.provenance.to_dict(),
            'receipt_order': self.receipt_order,
            'channel': self.channel.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'AudioContent':
        return cls(
            tuple(data['samples']),
            FrameProvenance.from_dict(data['provenance']),
            data['receipt_order'],
            AudioChannel(**data['channel']),
        )


@dataclass(frozen=True, slots=True)
class AudioDelivery:
    delivery_id: int
    content: AudioContent

    def to_dict(self) -> dict:
        return {'delivery_id': self.delivery_id, **self.content.to_dict()}


class DeliveryLedger:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def initialize(self) -> None:
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS deliveries (
                delivery_id INTEGER PRIMARY KEY,
                snapshot TEXT NOT NULL
            )
        ''')

    def record(self, content: AudioContent) -> AudioDelivery:
        snapshot = json.dumps(content.to_dict(), separators=(',', ':'))
        with self.db:
            cursor = self.db.execute('INSERT INTO deliveries (snapshot) VALUES (?)', (snapshot,))
            delivery_id = cursor.lastrowid
        return AudioDelivery(delivery_id, content)

    def find(self, delivery_id: int) -> AudioDelivery | None:
        if not 0 < delivery_id < 2**63:
            return None
        row = self.db.execute(
            'SELECT snapshot FROM deliveries WHERE delivery_id = ?', (delivery_id,)
        ).fetchone()
        if row is None:
            return None
        return AudioDelivery(delivery_id, AudioContent.from_dict(json.loads(row[0])))
