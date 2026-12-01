from dataclasses import dataclass

from production.pcm import PCM_MAX, PCM_MIN, validate_sample
from production.seal import FrameProvenance, SealedFrame
from receipt.envelope import InvalidEnvelope, ReceiptEnvelope, encode_envelope
from show.program import Program


@dataclass(frozen=True, slots=True)
class VerifiedFrame:
    frame: SealedFrame
    canonical_packet: str


def verify_envelope(envelope: ReceiptEnvelope, program: Program, frame_no: int) -> VerifiedFrame:
    frame = envelope.frame
    expected = FrameProvenance.for_program(program, frame_no)
    if (envelope.program_id, envelope.frame_no) != (program.program_id, frame_no):
        raise InvalidEnvelope('packet frame key differs from the requested frame')
    if frame.provenance != expected:
        raise InvalidEnvelope('sealed provenance differs from the program or frame')
    expected_ids = tuple(source.microphone_id for source in expected.microphones)
    if tuple(item.microphone_id for item in frame.microphones) != expected_ids:
        raise InvalidEnvelope('microphone contributions differ from the program roster')
    try:
        program.timebase.require_frame_length(len(frame.public_pcm), 'public PCM')
        program.timebase.require_frame_length(len(frame.linear_sum), 'linear sum')
        for sample in frame.public_pcm:
            validate_sample(sample)
        for total in frame.linear_sum:
            if type(total) is not int or not 3 * PCM_MIN <= total <= 3 * PCM_MAX:
                raise ValueError('linear sum is outside the three-track integral range')
        for contribution in frame.microphones:
            program.timebase.require_frame_length(len(contribution.samples), contribution.microphone_id)
            for sample in contribution.samples:
                validate_sample(sample)
    except ValueError as exc:
        raise InvalidEnvelope(str(exc)) from exc
    return VerifiedFrame(frame, encode_envelope(frame))
