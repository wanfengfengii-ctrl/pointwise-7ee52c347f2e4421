"""Local speaker simulator. A committed output row represents audible playback."""

import json
import sqlite3
from dataclasses import dataclass

from production.pcm import validate_sample


@dataclass(frozen=True, slots=True)
class Playback:
    playback_id: int
    samples: tuple[int, ...]


class SpeakerDevice:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def initialize(self) -> None:
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS speaker_output (
                playback_id INTEGER PRIMARY KEY,
                samples TEXT NOT NULL
            )
        ''')

    def emit(self, samples: list | tuple) -> Playback:
        """Record one output in the caller's active local transaction."""
        if not self.db.in_transaction:
            raise RuntimeError('speaker output requires an active transaction')
        if not isinstance(samples, (list, tuple)) or not samples:
            raise ValueError('speaker output requires nonempty PCM')
        pcm = tuple(validate_sample(sample) for sample in samples)
        cursor = self.db.execute(
            'INSERT INTO speaker_output (samples) VALUES (?)', (json.dumps(pcm),)
        )
        return Playback(cursor.lastrowid, pcm)

    def find(self, playback_id: int) -> Playback | None:
        if type(playback_id) is not int or not 0 < playback_id < 2**63:
            return None
        row = self.db.execute(
            'SELECT samples FROM speaker_output WHERE playback_id = ?', (playback_id,)
        ).fetchone()
        if row is None:
            return None
        return Playback(playback_id, tuple(json.loads(row[0])))
