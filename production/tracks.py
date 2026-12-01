from dataclasses import dataclass

from production.pcm import validate_sample
from show.timebase import Timebase


@dataclass(frozen=True, slots=True)
class SourceTracks:
    background: tuple[int, ...]
    a: tuple[int, ...]
    b: tuple[int, ...]


def validate_tracks(value: object, timebase: Timebase) -> SourceTracks:
    track_names = ('background', 'a', 'b')
    if not isinstance(value, dict) or set(value) != set(track_names):
        raise ValueError('tracks must contain background, a and b')
    validated = []
    for name in track_names:
        raw = value[name]
        if not isinstance(raw, (list, tuple)):
            raise ValueError(f'{name} must be a sequence of samples')
        timebase.require_frame_length(len(raw), name)
        validated.append(tuple(validate_sample(sample) for sample in raw))
    return SourceTracks(*validated)
