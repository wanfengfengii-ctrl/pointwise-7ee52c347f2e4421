from dataclasses import dataclass

from production.mix import mix_public
from production.tracks import SourceTracks
from show.program import Program
from show.roster import require_identifier
from show.timebase import make_timebase


def require_frame_no(value: object) -> int:
    if type(value) is not int or value < 0:
        raise ValueError('frame_no must be a nonnegative integer')
    return value


@dataclass(frozen=True, slots=True)
class SourceIdentity:
    reader_id: str
    microphone_id: str

    def to_dict(self) -> dict:
        return {'reader_id': self.reader_id, 'microphone_id': self.microphone_id}

    @classmethod
    def from_dict(cls, value: object) -> 'SourceIdentity':
        if not isinstance(value, dict) or set(value) != {'reader_id', 'microphone_id'}:
            raise ValueError('invalid microphone provenance')
        return cls(
            require_identifier(value['reader_id'], 'reader_id'),
            require_identifier(value['microphone_id'], 'microphone_id'),
        )


@dataclass(frozen=True, slots=True)
class FrameProvenance:
    program_id: str
    frame_no: int
    sample_rate: int
    frame_samples: int
    microphones: tuple[SourceIdentity, ...]

    @classmethod
    def for_program(cls, program: Program, frame_no: int) -> 'FrameProvenance':
        return cls(
            program.program_id,
            require_frame_no(frame_no),
            program.timebase.sample_rate,
            program.timebase.frame_samples,
            tuple(SourceIdentity(reader.reader_id, reader.microphone_id)
                  for reader in (program.roster.a, program.roster.b)),
        )

    @classmethod
    def from_dict(cls, value: object) -> 'FrameProvenance':
        fields = {'program_id', 'frame_no', 'sample_rate', 'frame_samples', 'microphones'}
        if not isinstance(value, dict) or set(value) != fields:
            raise ValueError('invalid frame provenance fields')
        sources = value['microphones']
        if not isinstance(sources, list) or len(sources) != 2:
            raise ValueError('frame provenance needs two microphone identities')
        timebase = make_timebase(value['sample_rate'], value['frame_samples'])
        return cls(
            require_identifier(value['program_id'], 'program_id'),
            require_frame_no(value['frame_no']),
            timebase.sample_rate,
            timebase.frame_samples,
            tuple(SourceIdentity.from_dict(source) for source in sources),
        )

    def to_dict(self) -> dict:
        return {
            'program_id': self.program_id,
            'frame_no': self.frame_no,
            'sample_rate': self.sample_rate,
            'frame_samples': self.frame_samples,
            'microphones': [source.to_dict() for source in self.microphones],
        }


@dataclass(frozen=True, slots=True)
class MicrophoneContribution:
    microphone_id: str
    samples: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class SealedFrame:
    provenance: FrameProvenance
    public_pcm: tuple[int, ...]
    linear_sum: tuple[int, ...]
    microphones: tuple[MicrophoneContribution, ...]


def seal_frame(program: Program, frame_no: int, tracks: SourceTracks) -> SealedFrame:
    provenance = FrameProvenance.for_program(program, frame_no)
    mixed = mix_public(tracks)
    contributions = (
        MicrophoneContribution(program.roster.a.microphone_id, tracks.a),
        MicrophoneContribution(program.roster.b.microphone_id, tracks.b),
    )
    return SealedFrame(provenance, mixed.samples, mixed.linear_sum, contributions)
