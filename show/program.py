from dataclasses import dataclass

from show.roster import ProgramRoster, make_roster, require_identifier
from show.timebase import Timebase, make_timebase


@dataclass(frozen=True, slots=True)
class Program:
    program_id: str
    roster: ProgramRoster
    timebase: Timebase

    def to_dict(self) -> dict:
        return {
            'program_id': self.program_id,
            'readers': self.roster.to_list(),
            'sample_rate': self.timebase.sample_rate,
            'frame_samples': self.timebase.frame_samples,
        }


def make_program(payload: object) -> Program:
    fields = {'program_id', 'readers', 'sample_rate', 'frame_samples'}
    if not isinstance(payload, dict) or set(payload) != fields:
        raise ValueError('program needs program_id, readers, sample_rate and frame_samples')
    return Program(
        require_identifier(payload['program_id'], 'program_id'),
        make_roster(payload['readers']),
        make_timebase(payload['sample_rate'], payload['frame_samples']),
    )
