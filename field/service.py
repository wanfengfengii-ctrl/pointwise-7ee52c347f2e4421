"""Site-side loop-check logic with an independent persistent database."""

import json
import sqlite3

from delivery.speaker import SpeakerDevice
from loopcheck.artifacts import Installation, PlaybackRecord
from loopcheck.errors import (
    InvalidArtifact,
    LoopConflict,
    LoopNotFound,
)
from loopcheck.security import DEFAULT_SECRET


class FieldStore:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def initialize(self) -> None:
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS field_installs (
                loop_id TEXT PRIMARY KEY,
                installation TEXT NOT NULL
            )
        ''')
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS field_plays (
                loop_id TEXT PRIMARY KEY,
                delivery_id INTEGER NOT NULL,
                playback_id INTEGER NOT NULL,
                record TEXT NOT NULL
            )
        ''')
        SpeakerDevice(self.db).initialize()

    def get_install(self, loop_id: str) -> dict | None:
        row = self.db.execute(
            'SELECT installation FROM field_installs WHERE loop_id = ?', (loop_id,)
        ).fetchone()
        return None if row is None else json.loads(row[0])

    def put_install(self, loop_id: str, signed: dict) -> None:
        self.db.execute('''
            INSERT INTO field_installs (loop_id, installation) VALUES (?, ?)
        ''', (loop_id, json.dumps(signed, separators=(',', ':'))))

    def get_play(self, loop_id: str) -> tuple | None:
        row = self.db.execute('''
            SELECT delivery_id, playback_id, record FROM field_plays WHERE loop_id = ?
        ''', (loop_id,)).fetchone()
        return row


def install_loop(db: sqlite3.Connection, artifact: object,
                 secret: str = DEFAULT_SECRET) -> str:
    installation = Installation.parse(artifact, secret)
    store = FieldStore(db)
    with db:
        db.execute('BEGIN IMMEDIATE')
        existing = store.get_install(installation.loop_id)
        if existing is not None:
            if existing != installation.signed(secret):
                raise LoopConflict('a different installation already uses this loop id')
            return installation.loop_id
        store.put_install(installation.loop_id, installation.signed(secret))
    return installation.loop_id


def play_loop(db: sqlite3.Connection, payload: dict,
              secret: str = DEFAULT_SECRET) -> dict:
    if not isinstance(payload, dict) or set(payload) != {'loop_id', 'delivery_id'}:
        raise InvalidArtifact('play requires loop_id and delivery_id')
    loop_id = payload['loop_id']
    delivery_id = payload['delivery_id']
    if not isinstance(loop_id, str) or not loop_id.strip():
        raise InvalidArtifact('loop_id must be a nonblank string')
    if type(delivery_id) is not int or delivery_id <= 0:
        raise InvalidArtifact('delivery_id must be a positive integer')

    store = FieldStore(db)
    with db:
        db.execute('BEGIN IMMEDIATE')
        signed = store.get_install(loop_id)
        if signed is None:
            raise LoopNotFound('loop is not installed on this site service')
        installation = Installation.parse(signed, secret)
        if delivery_id not in installation.delivery_ids:
            raise LoopConflict('delivery is not one of the installed candidates')
        prior = store.get_play(loop_id)
        if prior is not None:
            prior_delivery, _prior_playback, prior_record = prior
            if prior_delivery != delivery_id:
                if installation.policy == 'preselected':
                    raise LoopConflict('the preselected delivery is the only allowed playback')
                raise LoopConflict('site_first policy keeps the first actual playback')
            return json.loads(prior_record)
        if installation.policy == 'preselected' \
                and delivery_id != installation.selected_delivery_id:
            raise LoopConflict('only the preselected delivery may be played first')

        candidate = installation.candidate(delivery_id)
        playback = SpeakerDevice(db).emit(list(candidate.samples))
        record = PlaybackRecord(
            loop_id=installation.loop_id,
            program_id=installation.program_id,
            headset_id=installation.headset_id,
            delivery_id=delivery_id,
            samples=playback.samples,
            playback_id=playback.playback_id,
        )
        signed_record = record.signed(secret)
        db.execute('''
            INSERT INTO field_plays (loop_id, delivery_id, playback_id, record)
            VALUES (?, ?, ?, ?)
        ''', (loop_id, delivery_id, playback.playback_id,
              json.dumps(signed_record, separators=(',', ':'))))
    return signed_record
