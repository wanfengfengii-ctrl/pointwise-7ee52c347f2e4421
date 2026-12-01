import sqlite3

from delivery.audience import render_audience
from delivery.ledger import AudioDelivery, DeliveryLedger
from delivery.monitor import render_monitor
from headset.lookup import lookup_binding
from headset.store import BindingStore
from loopcheck.service import ensure_frame_takeable
from loopcheck.store import LoopCheckStore
from receipt.catalog import ReceiptCatalog


class FrameNotReceived(LookupError):
    pass


def take_audio(
    db: sqlite3.Connection, program_id: str, frame_no: int, headset_id: str | None = None
) -> AudioDelivery:
    catalog = ReceiptCatalog(db)
    with db:
        db.execute('BEGIN')
        ensure_frame_takeable(db, program_id, frame_no)
        accepted = catalog.find(program_id, frame_no)
        if accepted is None:
            raise FrameNotReceived('the specified program frame has not been accepted')
        assignment = None
        if headset_id is not None:
            assignment = lookup_binding(BindingStore(db), program_id, headset_id)

    if assignment is None:
        content = render_audience(accepted)
    else:
        content = render_monitor(accepted, assignment)
    return DeliveryLedger(db).record(content)


def delivery_to_dict(db: sqlite3.Connection, delivery: AudioDelivery) -> dict:
    """Serialize a delivery, attaching loop_check for settled loop-check frames."""
    result = delivery.to_dict()
    provenance = delivery.content.provenance
    row = LoopCheckStore(db).find_target(
        provenance.program_id, provenance.frame_no)
    if row is not None and row.status == 'settled':
        result['loop_check'] = row.loop_check_summary()
    return result
