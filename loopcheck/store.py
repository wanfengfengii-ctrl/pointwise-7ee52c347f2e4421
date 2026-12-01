"""SQLite persistence for loop checks on the point-of-receipt service."""

import json
import sqlite3
from dataclasses import dataclass

from loopcheck.artifacts import Installation


@dataclass(frozen=True, slots=True)
class LoopRow:
    loop_id: str
    program_id: str
    headset_id: str
    frame_no: int
    microphone_id: str
    policy: str
    delivery_ids: tuple[int, int]
    selected_delivery_id: int | None
    installation: dict
    status: str  # open, pending or settled
    capture_tracks: dict | None
    receipt: dict | None
    receipt_order: int | None
    played_delivery_id: int | None

    def loop_check_summary(self) -> dict | None:
        if self.status != 'settled':
            return None
        return {'loop_id': self.loop_id, 'delivery_id': self.played_delivery_id}


class LoopCheckStore:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def initialize(self) -> None:
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS loop_checks (
                loop_id TEXT PRIMARY KEY,
                program_id TEXT NOT NULL,
                headset_id TEXT NOT NULL,
                frame_no INTEGER NOT NULL,
                microphone_id TEXT NOT NULL,
                policy TEXT NOT NULL,
                delivery_ids TEXT NOT NULL,
                selected_delivery_id TEXT,
                installation TEXT NOT NULL,
                status TEXT NOT NULL,
                capture_tracks TEXT,
                receipt TEXT,
                receipt_order TEXT,
                played_delivery_id TEXT,
                UNIQUE (program_id)
            )
        ''')

    def find(self, loop_id: str) -> LoopRow | None:
        row = self.db.execute('''
            SELECT loop_id, program_id, headset_id, frame_no, microphone_id, policy,
                   delivery_ids, selected_delivery_id, installation, status,
                   capture_tracks, receipt, receipt_order, played_delivery_id
            FROM loop_checks WHERE loop_id = ?
        ''', (loop_id,)).fetchone()
        if row is None:
            return None
        return self._hydrate(row)

    def find_target(self, program_id: str, frame_no: int) -> LoopRow | None:
        row = self.db.execute('''
            SELECT loop_id, program_id, headset_id, frame_no, microphone_id, policy,
                   delivery_ids, selected_delivery_id, installation, status,
                   capture_tracks, receipt, receipt_order, played_delivery_id
            FROM loop_checks WHERE program_id = ? AND frame_no = ?
        ''', (program_id, frame_no)).fetchone()
        if row is None:
            return None
        return self._hydrate(row)

    def program_has_loop(self, program_id: str) -> bool:
        row = self.db.execute(
            'SELECT 1 FROM loop_checks WHERE program_id = ?', (program_id,)
        ).fetchone()
        return row is not None

    def insert(self, installation: Installation, signed: dict) -> None:
        self.db.execute('''
            INSERT INTO loop_checks (
                loop_id, program_id, headset_id, frame_no, microphone_id, policy,
                delivery_ids, selected_delivery_id, installation, status,
                capture_tracks, receipt, receipt_order, played_delivery_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', NULL, NULL, NULL, NULL)
        ''', (
            installation.loop_id, installation.program_id, installation.headset_id,
            installation.frame_no, installation.microphone_id, installation.policy,
            json.dumps(list(installation.delivery_ids)),
            None if installation.selected_delivery_id is None
            else str(installation.selected_delivery_id),
            json.dumps(signed, separators=(',', ':')),
        ))

    def save_capture(self, loop_id: str, tracks: dict) -> None:
        self.db.execute(
            'UPDATE loop_checks SET capture_tracks = ?, status = ? WHERE loop_id = ?',
            (json.dumps(tracks, separators=(',', ':')),
             'settled' if self._receipt_present(loop_id) else 'pending', loop_id),
        )

    def save_receipt(self, loop_id: str, receipt: dict, played_delivery_id: int) -> None:
        self.db.execute('''
            UPDATE loop_checks
            SET receipt = ?, played_delivery_id = ?, status = ?
            WHERE loop_id = ?
        ''', (json.dumps(receipt, separators=(',', ':')), str(played_delivery_id),
              'settled' if self._capture_present(loop_id) else 'pending', loop_id))

    def settle(self, loop_id: str, receipt_order: int) -> None:
        self.db.execute(
            'UPDATE loop_checks SET status = ?, receipt_order = ? WHERE loop_id = ?',
            ('settled', str(receipt_order), loop_id),
        )

    def _receipt_present(self, loop_id: str) -> bool:
        row = self.db.execute(
            'SELECT 1 FROM loop_checks WHERE loop_id = ? AND receipt IS NOT NULL',
            (loop_id,),
        ).fetchone()
        return row is not None

    def _capture_present(self, loop_id: str) -> bool:
        row = self.db.execute(
            'SELECT 1 FROM loop_checks WHERE loop_id = ? AND capture_tracks IS NOT NULL',
            (loop_id,),
        ).fetchone()
        return row is not None

    def _hydrate(self, row: tuple) -> LoopRow:
        return LoopRow(
            loop_id=row[0],
            program_id=row[1],
            headset_id=row[2],
            frame_no=row[3],
            microphone_id=row[4],
            policy=row[5],
            delivery_ids=tuple(json.loads(row[6])),
            selected_delivery_id=None if row[7] is None else int(row[7]),
            installation=json.loads(row[8]),
            status=row[9],
            capture_tracks=None if row[10] is None else json.loads(row[10]),
            receipt=None if row[11] is None else json.loads(row[11]),
            receipt_order=None if row[12] is None else int(row[12]),
            played_delivery_id=None if row[13] is None else int(row[13]),
        )
