import json
import sqlite3

from show.program import Program, make_program


class UnknownProgram(LookupError):
    pass


class ProgramStore:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def initialize(self) -> None:
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS programs (
                program_id TEXT PRIMARY KEY,
                definition TEXT NOT NULL
            )
        ''')

    def find(self, program_id: str) -> Program | None:
        row = self.db.execute(
            'SELECT definition FROM programs WHERE program_id = ?', (program_id,)
        ).fetchone()
        if row is None:
            return None
        return make_program(json.loads(row[0]))

    def require(self, program_id: str) -> Program:
        program = self.find(program_id)
        if program is None:
            raise UnknownProgram('program has not been published')
        return program

    def put_if_absent(self, program: Program) -> Program:
        definition = json.dumps(program.to_dict(), sort_keys=True)
        with self.db:
            self.db.execute('''
                INSERT INTO programs (program_id, definition) VALUES (?, ?)
                ON CONFLICT (program_id) DO NOTHING
            ''', (program.program_id, definition))
            return self.require(program.program_id)
