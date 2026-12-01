"""Exceptions shared by the loop-check acceptance and site services."""


class LoopCheckError(Exception):
    """Base class for loop-check failures."""


class LoopInvalid(LoopCheckError, ValueError):
    """Malformed loop-check request or artifact (HTTP 400)."""


class InvalidArtifact(LoopInvalid):
    """An installation or playback record has the wrong shape."""


class LoopConflict(LoopCheckError, ValueError):
    """A loop-check business rule was violated (HTTP 409)."""


class UntrustedArtifact(LoopConflict):
    """An artifact signature is missing or does not verify."""


class DryVoiceOutOfRange(LoopConflict):
    """Subtracting the playback leaves PCM outside the signed 8-bit range."""


class LoopNotFound(LoopCheckError, LookupError):
    """The referenced loop check is unknown to this service (HTTP 404)."""


class LoopPending(LoopCheckError, ValueError):
    """The loop is waiting for capture tracks, a verified receipt, or both."""

    def __init__(self, loop_id: str, missing: list[str]):
        super().__init__(f'loop {loop_id} is waiting for {", ".join(missing)}')
        self.loop_id = loop_id
        self.missing = missing
