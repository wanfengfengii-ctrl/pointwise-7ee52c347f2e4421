import sqlite3
from dataclasses import dataclass

from production.seal import SealedFrame
from receipt.envelope import decode_envelope
from receipt.verify import VerifiedFrame


class ReceiptConflict(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class AcceptedFrame:
    frame: SealedFrame
    receipt_order: int

    def identity(self) -> dict:
        return {
            'program_id': self.frame.provenance.program_id,
            'frame_no': self.frame.provenance.frame_no,
            'receipt_order': self.receipt_order,
        }


class ReceiptCatalog:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def initialize(self) -> None:
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS receipts (
                program_id TEXT NOT NULL REFERENCES programs (program_id),
                frame_no TEXT NOT NULL,
                receipt_order INTEGER NOT NULL,
                packet TEXT NOT NULL,
                PRIMARY KEY (program_id, frame_no),
                UNIQUE (program_id, receipt_order)
            )
        ''')

    def _row(self, program_id: str, frame_no: int) -> tuple | None:
        return self.db.execute('''
            SELECT receipt_order, packet FROM receipts
            WHERE program_id = ? AND frame_no = ?
        ''', (program_id, str(frame_no))).fetchone()

    def register(self, verified: VerifiedFrame) -> AcceptedFrame:
        frame = verified.frame
        key = frame.provenance
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            existing = self._row(key.program_id, key.frame_no)
            if existing is not None:
                receipt_order, packet = existing
                if packet != verified.canonical_packet:
                    raise ReceiptConflict('different material already accepted for this frame')
                return AcceptedFrame(frame, receipt_order)
            receipt_order = self.db.execute('''
                SELECT COALESCE(MAX(receipt_order), 0) + 1 FROM receipts WHERE program_id = ?
            ''', (key.program_id,)).fetchone()[0]
            self.db.execute('''
                INSERT INTO receipts (program_id, frame_no, receipt_order, packet)
                VALUES (?, ?, ?, ?)
            ''', (key.program_id, str(key.frame_no), receipt_order, verified.canonical_packet))
        return AcceptedFrame(frame, receipt_order)

    def find(self, program_id: str, frame_no: int) -> AcceptedFrame | None:
        row = self._row(program_id, frame_no)
        if row is None:
            return None
        receipt_order, packet = row
        return AcceptedFrame(decode_envelope(packet).frame, receipt_order)

    def insert_new(self, verified: VerifiedFrame) -> AcceptedFrame:
        """Insert a not-yet-received frame inside the caller's open transaction."""
        frame = verified.frame
        key = frame.provenance
        if self._row(key.program_id, key.frame_no) is not None:
            raise ReceiptConflict('different material already accepted for this frame')
        receipt_order = self.db.execute('''
            SELECT COALESCE(MAX(receipt_order), 0) + 1 FROM receipts WHERE program_id = ?
        ''', (key.program_id,)).fetchone()[0]
        self.db.execute('''
            INSERT INTO receipts (program_id, frame_no, receipt_order, packet)
            VALUES (?, ?, ?, ?)
        ''', (key.program_id, str(key.frame_no), receipt_order, verified.canonical_packet))
        return AcceptedFrame(frame, receipt_order)
