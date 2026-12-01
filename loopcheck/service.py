"""Acceptance-side loop-check orchestration: open, capture, confirm, settle."""

import sqlite3

from delivery.ledger import DeliveryLedger
from loopcheck.artifacts import CandidateDelivery, Installation, PlaybackRecord
from loopcheck.errors import (
    DryVoiceOutOfRange,
    LoopConflict,
    LoopInvalid,
    LoopNotFound,
    LoopPending,
)
from loopcheck.security import DEFAULT_SECRET
from loopcheck.store import LoopCheckStore, LoopRow
from production.mix import mix_public
from production.pcm import PCM_MAX, PCM_MIN, validate_sample
from production.seal import (
    FrameProvenance,
    MicrophoneContribution,
    SealedFrame,
    require_frame_no,
)
from production.tracks import SourceTracks
from receipt.catalog import ReceiptCatalog
from receipt.envelope import encode_envelope
from receipt.verify import VerifiedFrame
from show.roster import require_identifier
from show.store import ProgramStore


def _pending(row: LoopRow) -> dict:
    missing = []
    if row.capture_tracks is None:
        missing.append('capture')
    if row.receipt is None:
        missing.append('receipt')
    return {'loop_id': row.loop_id, 'missing': missing}


def _result(row: LoopRow) -> dict:
    return {
        'program_id': row.program_id,
        'frame_no': row.frame_no,
        'receipt_order': row.receipt_order,
        'loop_check': row.loop_check_summary(),
    }


def _identifier(value: object, field: str) -> str:
    try:
        return require_identifier(value, field)
    except ValueError as exc:
        raise LoopInvalid(str(exc)) from exc


def _get_loop(store: LoopCheckStore, loop_id: str) -> LoopRow:
    row = store.find(loop_id)
    if row is None:
        raise LoopNotFound('unknown loop check id')
    return row


def open_loop_check(
    db: sqlite3.Connection,
    payload: dict,
    secret: str = DEFAULT_SECRET,
) -> dict:
    required = {'loop_id', 'program_id', 'headset_id', 'frame_no',
                'microphone_id', 'delivery_ids'}
    optional = {'selected_delivery_id'}
    if not isinstance(payload, dict) or not required <= set(payload) \
            or set(payload) - required - optional:
        raise LoopInvalid('incorrect fields for loop-check open')
    loop_id = _identifier(payload['loop_id'], 'loop_id')
    program_id = _identifier(payload['program_id'], 'program_id')
    headset_id = _identifier(payload['headset_id'], 'headset_id')
    microphone_id = _identifier(payload['microphone_id'], 'microphone_id')
    frame_no = require_frame_no(payload['frame_no'])
    raw_ids = payload['delivery_ids']
    if not isinstance(raw_ids, list) or len(raw_ids) != 2 or any(
            type(item) is not int or item <= 0 for item in raw_ids) or raw_ids[0] == raw_ids[1]:
        raise LoopInvalid('delivery_ids must contain two distinct positive integers')
    has_selection = 'selected_delivery_id' in payload
    selected = payload.get('selected_delivery_id')
    if has_selection and (type(selected) is not int or selected <= 0
                          or selected not in raw_ids):
        raise LoopInvalid('selected_delivery_id must be one of the candidate deliveries')
    policy = 'preselected' if has_selection else 'site_first'

    store = LoopCheckStore(db)
    existing = store.find(loop_id)
    if existing is not None:
        same = (
            existing.program_id == program_id
            and existing.headset_id == headset_id
            and existing.frame_no == frame_no
            and existing.microphone_id == microphone_id
            and existing.policy == policy
            and list(existing.delivery_ids) == raw_ids
            and existing.selected_delivery_id == selected
        )
        if not same:
            raise LoopConflict('loop_id is already in use with different parameters')
        return {'loop_id': loop_id, 'policy': policy,
                'installation': existing.installation}

    with db:
        if store.program_has_loop(program_id):
            raise LoopConflict('this program already has a loop check')
        program = ProgramStore(db).require(program_id)
        roster_mics = (program.roster.a.microphone_id, program.roster.b.microphone_id)
        if microphone_id not in roster_mics:
            raise LoopInvalid('microphone_id must belong to the program roster')
        if ReceiptCatalog(db).find(program_id, frame_no) is not None:
            raise LoopConflict('target frame is already received')

        ledger = DeliveryLedger(db)
        deliveries = []
        earlier_frames = set()
        for delivery_id in raw_ids:
            delivery = ledger.find(delivery_id)
            if delivery is None:
                raise LoopNotFound(f'delivery {delivery_id} does not exist')
            content = delivery.content
            if content.provenance.program_id != program_id:
                raise LoopConflict('candidate delivery belongs to another program')
            channel = content.channel
            if channel.kind != 'monitor' or channel.headset_id != headset_id:
                raise LoopConflict('candidates must be monitor deliveries bound to this headset')
            deliveries.append(delivery)
            earlier_frames.add(content.provenance.frame_no)
        if len(earlier_frames) != 1:
            raise LoopConflict('candidates must come from the same earlier frame')
        candidate_frame = earlier_frames.pop()
        if candidate_frame >= frame_no:
            raise LoopConflict('candidate frame must be earlier than the target frame')
        if len({delivery.content.samples for delivery in deliveries}) != 2:
            raise LoopConflict('candidates must be two different personal deliveries')

        installation = Installation(
            loop_id=loop_id,
            program_id=program_id,
            headset_id=headset_id,
            frame_no=frame_no,
            microphone_id=microphone_id,
            policy=policy,
            delivery_ids=tuple(raw_ids),
            candidates=tuple(
                CandidateDelivery(delivery.delivery_id, delivery.content.samples)
                for delivery in deliveries
            ),
            selected_delivery_id=selected,
        )
        signed = installation.signed(secret)
        store.insert(installation, signed)
    return {'loop_id': loop_id, 'policy': policy, 'installation': signed}


def _normalized_tracks(value: object, frame_samples: int) -> dict:
    if not isinstance(value, dict) or set(value) != {'background', 'a', 'b'}:
        raise LoopInvalid('tracks must contain background, a and b')
    normalized = {}
    for name in ('background', 'a', 'b'):
        track = value[name]
        if not isinstance(track, list) or len(track) != frame_samples:
            raise LoopInvalid(f'{name} must contain {frame_samples} samples')
        normalized[name] = [validate_sample(sample) for sample in track]
    return normalized


def _verify_receipt(row: LoopRow, receipt: object, secret: str) -> PlaybackRecord:
    record = PlaybackRecord.parse(receipt, secret)
    if record.loop_id != row.loop_id:
        raise LoopConflict('receipt belongs to a different loop (cross-loop)')
    if (record.program_id, record.headset_id) != (row.program_id, row.headset_id):
        raise LoopConflict('receipt program or headset does not match the loop')
    if record.delivery_id not in row.delivery_ids:
        raise LoopConflict('receipt delivery is not one of the candidates')
    installation = Installation.parse(row.installation, secret)
    candidate = installation.candidate(record.delivery_id)
    if candidate is None or candidate.samples != record.samples:
        raise LoopConflict('receipt samples do not match the signed original delivery')
    if row.policy == 'preselected' and record.delivery_id != row.selected_delivery_id:
        raise LoopConflict('site played a delivery other than the preselected one')
    return record


def _dry_tracks(program, row: LoopRow, capture_tracks: dict,
                record: PlaybackRecord) -> SourceTracks:
    frame_length = program.timebase.frame_samples
    playback = record.samples
    if len(playback) != frame_length:
        raise LoopConflict('playback length does not match the program frame length')
    affected = 'a' if program.roster.a.microphone_id == row.microphone_id else 'b'
    dry = []
    for recorded, emitted in zip(capture_tracks[affected], playback, strict=True):
        value = recorded - emitted
        if not PCM_MIN <= value <= PCM_MAX:
            raise DryVoiceOutOfRange(
                f'dry voice sample {value} is outside the signed 8-bit PCM range')
        dry.append(value)
    corrected = dict(capture_tracks)
    corrected[affected] = dry
    return SourceTracks(
        tuple(corrected['background']), tuple(corrected['a']), tuple(corrected['b']))


def _settle(db: sqlite3.Connection, row: LoopRow, source_tracks: SourceTracks,
            record: PlaybackRecord) -> dict:
    program = ProgramStore(db).require(row.program_id)
    frame = _seal_corrected(program, row.frame_no, source_tracks)
    accepted = ReceiptCatalog(db).insert_new(
        VerifiedFrame(frame, encode_envelope(frame)))
    LoopCheckStore(db).settle(row.loop_id, accepted.receipt_order)
    settled = LoopCheckStore(db).find(row.loop_id)
    return _result(settled)


def _seal_corrected(program, frame_no: int, tracks: SourceTracks) -> SealedFrame:
    provenance = FrameProvenance.for_program(program, frame_no)
    mixed = mix_public(tracks)
    contributions = (
        MicrophoneContribution(program.roster.a.microphone_id, tracks.a),
        MicrophoneContribution(program.roster.b.microphone_id, tracks.b),
    )
    return SealedFrame(provenance, mixed.samples, mixed.linear_sum, contributions)


def submit_capture(db: sqlite3.Connection, payload: dict,
                   secret: str = DEFAULT_SECRET) -> dict:
    if not isinstance(payload, dict) or set(payload) != {'loop_id', 'tracks'}:
        raise LoopInvalid('capture requires loop_id and tracks')
    loop_id = _identifier(payload['loop_id'], 'loop_id')
    store = LoopCheckStore(db)
    with db:
        row = _get_loop(store, loop_id)
        program = ProgramStore(db).require(row.program_id)
        tracks = _normalized_tracks(payload['tracks'],
                                    program.timebase.frame_samples)
        if row.capture_tracks is not None:
            if row.capture_tracks != tracks:
                raise LoopConflict('different capture tracks already submitted for this loop')
            if row.status == 'settled':
                return _result(row)
            raise LoopPending(row.loop_id, _pending(row)['missing'])
        store.save_capture(loop_id, tracks)
        row = store.find(loop_id)
        if row.receipt is None:
            raise LoopPending(row.loop_id, _pending(row)['missing'])
        record = _verify_receipt(row, row.receipt, secret)
        program = ProgramStore(db).require(row.program_id)
        source_tracks = _dry_tracks(program, row, tracks, record)
        return _settle(db, row, source_tracks, record)


def confirm_receipt(db: sqlite3.Connection, payload: dict,
                    secret: str = DEFAULT_SECRET) -> dict:
    if not isinstance(payload, dict) or set(payload) != {'loop_id', 'receipt'}:
        raise LoopInvalid('confirm requires loop_id and receipt')
    loop_id = _identifier(payload['loop_id'], 'loop_id')
    store = LoopCheckStore(db)
    with db:
        row = _get_loop(store, loop_id)
        record = _verify_receipt(row, payload['receipt'], secret)
        if row.receipt is not None:
            previous = PlaybackRecord.parse(row.receipt, secret)
            if previous != record:
                raise LoopConflict('a different verified receipt already settled this loop')
            if row.status == 'settled':
                return _result(row)
            raise LoopPending(row.loop_id, _pending(row)['missing'])
        if row.capture_tracks is not None:
            # Validate the dry voice before persisting this receipt so an
            # out-of-range rejection leaves the stored capture intact.
            program = ProgramStore(db).require(row.program_id)
            source_tracks = _dry_tracks(program, row, row.capture_tracks, record)
        store.save_receipt(loop_id, payload['receipt'], record.delivery_id)
        row = store.find(loop_id)
        if row.capture_tracks is None:
            raise LoopPending(row.loop_id, _pending(row)['missing'])
        return _settle(db, row, source_tracks, record)


def ensure_frame_takeable(db: sqlite3.Connection, program_id: str,
                          frame_no: int) -> None:
    """Block ordinary takes and accepts while a loop target is unresolved."""
    row = LoopCheckStore(db).find_target(program_id, frame_no)
    if row is not None and row.status != 'settled':
        raise LoopPending(row.loop_id, _pending(row)['missing'])
