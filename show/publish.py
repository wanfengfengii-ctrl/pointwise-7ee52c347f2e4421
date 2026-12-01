from show.program import Program, make_program
from show.store import ProgramStore


class ProgramConflict(ValueError):
    pass


def publish_program(store: ProgramStore, payload: object) -> Program:
    candidate = make_program(payload)
    published = store.put_if_absent(candidate)
    if published != candidate:
        raise ProgramConflict('program is already published with a different definition')
    return published
