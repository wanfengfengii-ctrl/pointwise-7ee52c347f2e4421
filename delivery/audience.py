from delivery.ledger import AudioChannel, AudioContent
from receipt.catalog import AcceptedFrame


def render_audience(accepted: AcceptedFrame) -> AudioContent:
    return AudioContent(
        accepted.frame.public_pcm,
        accepted.frame.provenance,
        accepted.receipt_order,
        AudioChannel('public'),
    )
