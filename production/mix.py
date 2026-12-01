from dataclasses import dataclass

from production.pcm import clip_sample
from production.tracks import SourceTracks


@dataclass(frozen=True, slots=True)
class PublicMix:
    samples: tuple[int, ...]
    linear_sum: tuple[int, ...]


def mix_public(tracks: SourceTracks) -> PublicMix:
    totals = tuple(
        background + a + b
        for background, a, b in zip(tracks.background, tracks.a, tracks.b)
    )
    samples = tuple(clip_sample(total) for total in totals)
    return PublicMix(samples, totals)
