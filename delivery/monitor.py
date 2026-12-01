from delivery.ledger import AudioChannel, AudioContent
from headset.assignment import HeadsetAssignment
from production.pcm import clip_sample
from receipt.catalog import AcceptedFrame


def render_monitor(accepted: AcceptedFrame, assignment: HeadsetAssignment) -> AudioContent:
    frame = accepted.frame
    own = next(
        item.samples for item in frame.microphones
        if item.microphone_id == assignment.microphone_id
    )
    samples = tuple(clip_sample(total - sample)
                    for total, sample in zip(frame.linear_sum, own, strict=True))
    channel = AudioChannel('monitor', assignment.reader_id,
                           assignment.microphone_id, assignment.headset_id)
    return AudioContent(samples, frame.provenance, accepted.receipt_order, channel)
