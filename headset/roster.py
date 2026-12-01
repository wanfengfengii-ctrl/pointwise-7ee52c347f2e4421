from show.roster import Reader
from show.store import ProgramStore


class InvalidBinding(ValueError):
    pass


def resolve_binding_reader(programs: ProgramStore, program_id: str, reader_id: str) -> Reader:
    program = programs.require(program_id)
    reader = program.roster.find_reader(reader_id)
    if reader is None:
        raise InvalidBinding('reader is not in the program roster')
    return reader
