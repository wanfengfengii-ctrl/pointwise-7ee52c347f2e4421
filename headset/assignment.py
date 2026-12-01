from dataclasses import dataclass

from show.roster import Reader


@dataclass(frozen=True, slots=True)
class HeadsetAssignment:
    program_id: str
    headset_id: str
    reader_id: str
    microphone_id: str

    def to_dict(self) -> dict:
        return {
            'program_id': self.program_id,
            'headset_id': self.headset_id,
            'reader_id': self.reader_id,
            'microphone_id': self.microphone_id,
        }


def make_assignment(program_id: str, headset_id: str, reader: Reader) -> HeadsetAssignment:
    return HeadsetAssignment(program_id, headset_id, reader.reader_id, reader.microphone_id)
