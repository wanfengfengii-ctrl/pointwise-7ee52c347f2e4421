import json
from dataclasses import dataclass

from production.seal import (
    FrameProvenance, MicrophoneContribution, SealedFrame, require_frame_no,
)
from show.roster import require_identifier


class InvalidEnvelope(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ReceiptEnvelope:
    program_id: str
    frame_no: int
    frame: SealedFrame


def encode_envelope(frame: SealedFrame) -> str:
    payload = {
        'program_id': frame.provenance.program_id,
        'frame_no': frame.provenance.frame_no,
        'provenance': frame.provenance.to_dict(),
        'public_pcm': frame.public_pcm,
        'linear_sum': frame.linear_sum,
        'microphones': [
            {'microphone_id': item.microphone_id, 'samples': item.samples}
            for item in frame.microphones
        ],
    }
    return json.dumps(payload, sort_keys=True, separators=(',', ':'))


def _sequence(value: object, label: str) -> tuple:
    if not isinstance(value, list):
        raise ValueError(f'{label} must be an array')
    return tuple(value)


def _contribution(value: object) -> MicrophoneContribution:
    if not isinstance(value, dict) or set(value) != {'microphone_id', 'samples'}:
        raise ValueError('invalid microphone contribution')
    return MicrophoneContribution(
        require_identifier(value['microphone_id'], 'microphone_id'),
        _sequence(value['samples'], 'microphone samples'),
    )


def decode_envelope(packet: object) -> ReceiptEnvelope:
    if not isinstance(packet, str):
        raise InvalidEnvelope('packet must be a JSON string from seal')
    try:
        payload = json.loads(packet)
        fields = {'program_id', 'frame_no', 'provenance', 'public_pcm', 'linear_sum', 'microphones'}
        if not isinstance(payload, dict) or set(payload) != fields:
            raise ValueError('invalid sealed packet fields')
        frame = SealedFrame(
            FrameProvenance.from_dict(payload['provenance']),
            _sequence(payload['public_pcm'], 'public PCM'),
            _sequence(payload['linear_sum'], 'linear sum'),
            tuple(_contribution(item) for item in _sequence(payload['microphones'], 'microphones')),
        )
        return ReceiptEnvelope(
            require_identifier(payload['program_id'], 'program_id'),
            require_frame_no(payload['frame_no']),
            frame,
        )
    except (ValueError, RecursionError) as exc:
        raise InvalidEnvelope(str(exc)) from exc
