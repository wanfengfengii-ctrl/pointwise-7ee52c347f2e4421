from dataclasses import dataclass


def require_identifier(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or '\x00' in value:
        raise ValueError(f'{field} must be a nonblank string without NUL')
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as exc:
        raise ValueError(f'{field} must be valid Unicode') from exc
    return value


@dataclass(frozen=True, slots=True)
class Reader:
    reader_id: str
    microphone_id: str
    display_name: str

    def to_dict(self) -> dict:
        return {
            'reader_id': self.reader_id,
            'microphone_id': self.microphone_id,
            'display_name': self.display_name,
        }


@dataclass(frozen=True, slots=True)
class ProgramRoster:
    a: Reader
    b: Reader

    def find_reader(self, reader_id: str) -> Reader | None:
        for reader in (self.a, self.b):
            if reader.reader_id == reader_id:
                return reader
        return None

    def to_list(self) -> list[dict]:
        return [self.a.to_dict(), self.b.to_dict()]


def make_roster(value: object) -> ProgramRoster:
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError('readers must list exactly two readers in a, b order')
    readers = []
    for entry in value:
        if not isinstance(entry, dict) or set(entry) != {
            'reader_id', 'microphone_id', 'display_name'
        }:
            raise ValueError('each reader needs reader_id, microphone_id and display_name')
        readers.append(Reader(
            require_identifier(entry['reader_id'], 'reader_id'),
            require_identifier(entry['microphone_id'], 'microphone_id'),
            require_identifier(entry['display_name'], 'display_name'),
        ))
    a, b = readers
    if a.reader_id == b.reader_id:
        raise ValueError('reader identities must differ')
    if a.microphone_id == b.microphone_id:
        raise ValueError('microphone identities must differ')
    return ProgramRoster(a, b)
