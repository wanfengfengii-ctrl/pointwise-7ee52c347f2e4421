from receipt.catalog import AcceptedFrame, ReceiptCatalog
from receipt.envelope import decode_envelope
from receipt.verify import verify_envelope
from show.store import ProgramStore


def accept_frame(
    programs: ProgramStore,
    catalog: ReceiptCatalog,
    program_id: str,
    frame_no: int,
    packet: object,
) -> AcceptedFrame:
    envelope = decode_envelope(packet)
    program = programs.require(program_id)
    verified = verify_envelope(envelope, program, frame_no)
    return catalog.register(verified)
