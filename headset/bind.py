from headset.assignment import HeadsetAssignment, make_assignment
from headset.roster import resolve_binding_reader
from headset.store import BindingStore
from show.store import ProgramStore


def bind_headset(
    programs: ProgramStore,
    bindings: BindingStore,
    program_id: str,
    headset_id: str,
    reader_id: str,
) -> HeadsetAssignment:
    reader = resolve_binding_reader(programs, program_id, reader_id)
    assignment = make_assignment(program_id, headset_id, reader)
    bindings.set_current(assignment)
    return assignment
