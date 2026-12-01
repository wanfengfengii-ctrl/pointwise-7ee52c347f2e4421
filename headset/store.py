import sqlite3

from headset.assignment import HeadsetAssignment


class BindingStore:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def initialize(self) -> None:
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS bindings (
                program_id TEXT NOT NULL REFERENCES programs (program_id),
                headset_id TEXT NOT NULL,
                reader_id TEXT NOT NULL,
                microphone_id TEXT NOT NULL,
                PRIMARY KEY (program_id, headset_id)
            )
        ''')

    def get(self, program_id: str, headset_id: str) -> HeadsetAssignment | None:
        row = self.db.execute('''
            SELECT reader_id, microphone_id FROM bindings
            WHERE program_id = ? AND headset_id = ?
        ''', (program_id, headset_id)).fetchone()
        if row is None:
            return None
        return HeadsetAssignment(program_id, headset_id, *row)

    def set_current(self, assignment: HeadsetAssignment) -> None:
        with self.db:
            self.db.execute('''
                INSERT INTO bindings (program_id, headset_id, reader_id, microphone_id)
                VALUES (?, ?, ?, ?)
                ON CONFLICT (program_id, headset_id) DO UPDATE SET
                    reader_id = excluded.reader_id,
                    microphone_id = excluded.microphone_id
            ''', (assignment.program_id, assignment.headset_id,
                  assignment.reader_id, assignment.microphone_id))
