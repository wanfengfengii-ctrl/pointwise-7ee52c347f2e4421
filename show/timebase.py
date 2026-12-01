from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Timebase:
    sample_rate: int
    frame_samples: int

    def require_frame_length(self, length: int, label: str) -> None:
        if length != self.frame_samples:
            raise ValueError(f'{label} must contain {self.frame_samples} samples, got {length}')


def make_timebase(sample_rate: object, frame_samples: object) -> Timebase:
    if type(sample_rate) is not int or sample_rate <= 0:
        raise ValueError('sample_rate must be a positive integer in Hz')
    if type(frame_samples) is not int or frame_samples <= 0:
        raise ValueError('frame_samples must be a positive integer')
    return Timebase(sample_rate, frame_samples)
