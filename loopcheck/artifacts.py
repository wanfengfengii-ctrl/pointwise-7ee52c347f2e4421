"""Signed installation and playback-record artifacts exchanged over HTTP."""

from dataclasses import dataclass

from loopcheck.errors import InvalidArtifact, UntrustedArtifact
from loopcheck.security import DEFAULT_SECRET, sign, verify


@dataclass(frozen=True, slots=True)
class CandidateDelivery:
    delivery_id: int
    samples: tuple[int, ...]

    def to_dict(self) -> dict:
        return {'delivery_id': self.delivery_id, 'samples': list(self.samples)}


@dataclass(frozen=True, slots=True)
class Installation:
    loop_id: str
    program_id: str
    headset_id: str
    frame_no: int
    microphone_id: str
    policy: str
    delivery_ids: tuple[int, ...]
    candidates: tuple[CandidateDelivery, ...]
    selected_delivery_id: int | None

    def signed(self, secret: str = DEFAULT_SECRET) -> dict:
        payload = {
            'loop_id': self.loop_id,
            'program_id': self.program_id,
            'headset_id': self.headset_id,
            'frame_no': self.frame_no,
            'microphone_id': self.microphone_id,
            'policy': self.policy,
            'delivery_ids': list(self.delivery_ids),
            'candidates': [item.to_dict() for item in self.candidates],
            'selected_delivery_id': self.selected_delivery_id,
        }
        return {'payload': payload, 'signature': sign(payload, secret)}

    @classmethod
    def parse(cls, artifact: object, secret: str = DEFAULT_SECRET) -> 'Installation':
        if not isinstance(artifact, dict) or set(artifact) != {'payload', 'signature'}:
            raise InvalidArtifact('installation must carry payload and signature')
        payload = artifact['payload']
        required = {'loop_id', 'program_id', 'headset_id', 'frame_no', 'microphone_id',
                    'policy', 'delivery_ids', 'candidates', 'selected_delivery_id'}
        if not isinstance(payload, dict) or set(payload) != required:
            raise InvalidArtifact('installation payload has the wrong fields')
        if not verify(payload, artifact['signature'], secret):
            raise UntrustedArtifact('installation signature does not verify')
        ids = payload['delivery_ids']
        candidates = payload['candidates']
        selected = payload['selected_delivery_id']
        if (not isinstance(ids, list) or len(ids) != 2
                or any(type(item) is not int for item in ids) or ids[0] == ids[1]):
            raise InvalidArtifact('installation needs two distinct delivery ids')
        if not isinstance(candidates, list) or len(candidates) != 2:
            raise InvalidArtifact('installation needs two candidate deliveries')
        parsed_candidates = []
        for item in candidates:
            if not isinstance(item, dict) or set(item) != {'delivery_id', 'samples'}:
                raise InvalidArtifact('candidate delivery has the wrong fields')
            samples = item['samples']
            if not isinstance(samples, list) or not samples or any(
                    type(sample) is not int for sample in samples):
                raise InvalidArtifact('candidate samples must be a nonempty integer array')
            parsed_candidates.append(CandidateDelivery(item['delivery_id'], tuple(samples)))
        if tuple(item.delivery_id for item in parsed_candidates) != tuple(ids):
            raise InvalidArtifact('candidate ids do not match the installation order')
        if selected is not None and (type(selected) is not int or selected not in ids):
            raise InvalidArtifact('preselected delivery must be one of the candidates')
        if payload['policy'] not in ('preselected', 'site_first'):
            raise InvalidArtifact('unknown loop-check policy')
        if payload['policy'] == 'preselected' and selected is None:
            raise InvalidArtifact('preselected policy requires a selected delivery')
        return cls(
            payload['loop_id'], payload['program_id'], payload['headset_id'],
            payload['frame_no'], payload['microphone_id'], payload['policy'],
            tuple(ids), tuple(parsed_candidates), selected,
        )

    def candidate(self, delivery_id: int) -> CandidateDelivery | None:
        for item in self.candidates:
            if item.delivery_id == delivery_id:
                return item
        return None


@dataclass(frozen=True, slots=True)
class PlaybackRecord:
    loop_id: str
    program_id: str
    headset_id: str
    delivery_id: int
    samples: tuple[int, ...]
    playback_id: int

    def to_payload(self) -> dict:
        return {
            'loop_id': self.loop_id,
            'program_id': self.program_id,
            'headset_id': self.headset_id,
            'delivery_id': self.delivery_id,
            'samples': list(self.samples),
            'playback_id': self.playback_id,
        }

    def signed(self, secret: str = DEFAULT_SECRET) -> dict:
        payload = self.to_payload()
        return {'payload': payload, 'signature': sign(payload, secret)}

    @classmethod
    def parse(cls, artifact: object, secret: str = DEFAULT_SECRET) -> 'PlaybackRecord':
        if not isinstance(artifact, dict) or set(artifact) != {'payload', 'signature'}:
            raise InvalidArtifact('receipt must carry payload and signature')
        payload = artifact['payload']
        required = {'loop_id', 'program_id', 'headset_id', 'delivery_id',
                    'samples', 'playback_id'}
        if not isinstance(payload, dict) or set(payload) != required:
            raise InvalidArtifact('playback record has the wrong fields')
        if not verify(payload, artifact['signature'], secret):
            raise UntrustedArtifact('playback record signature does not verify')
        samples = payload['samples']
        if not isinstance(samples, list) or not samples or any(
                type(sample) is not int for sample in samples):
            raise InvalidArtifact('playback samples must be a nonempty integer array')
        if type(payload['playback_id']) is not int or payload['playback_id'] <= 0:
            raise InvalidArtifact('playback_id must be a positive integer')
        if type(payload['delivery_id']) is not int or payload['delivery_id'] <= 0:
            raise InvalidArtifact('delivery_id must be a positive integer')
        return cls(
            payload['loop_id'], payload['program_id'], payload['headset_id'],
            payload['delivery_id'], tuple(samples), payload['playback_id'],
        )
