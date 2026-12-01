from headset.assignment import HeadsetAssignment
from headset.store import BindingStore


class UnboundHeadset(LookupError):
    pass


def lookup_binding(bindings: BindingStore, program_id: str, headset_id: str) -> HeadsetAssignment:
    assignment = bindings.get(program_id, headset_id)
    if assignment is None:
        raise UnboundHeadset('headset has no current assignment for this program')
    return assignment
