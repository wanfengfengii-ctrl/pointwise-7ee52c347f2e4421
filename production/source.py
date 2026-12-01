from threading import Lock

from production.seal import SealedFrame, require_frame_no, seal_frame
from production.tracks import SourceTracks, validate_tracks
from show.program import Program


class SourceOffline(RuntimeError):
    pass


class SourceConflict(ValueError):
    pass


class SourceSession:
    def __init__(self):
        self._lock = Lock()
        self._closed = False
        self._frames: dict[tuple[str, int], tuple[SourceTracks, SealedFrame]] = {}

    def submit(self, program: Program, frame_no: int, raw_tracks: object) -> SealedFrame:
        with self._lock:
            if self._closed:
                raise SourceOffline('production session is closed')
            key = (program.program_id, require_frame_no(frame_no))
            tracks = validate_tracks(raw_tracks, program.timebase)
            existing = self._frames.get(key)
            if existing is not None:
                original_tracks, frame = existing
                if frame.provenance.sample_rate != program.timebase.sample_rate or (
                    frame.provenance.frame_samples != program.timebase.frame_samples
                    or tuple(item.microphone_id for item in frame.provenance.microphones)
                    != (program.roster.a.microphone_id, program.roster.b.microphone_id)
                    or tuple(item.reader_id for item in frame.provenance.microphones)
                    != (program.roster.a.reader_id, program.roster.b.reader_id)
                    or original_tracks != tracks
                ):
                    raise SourceConflict('production already sealed different material for this frame')
                return frame
            frame = seal_frame(program, frame_no, tracks)
            self._frames[key] = (tracks, frame)
            return frame

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._frames.clear()
