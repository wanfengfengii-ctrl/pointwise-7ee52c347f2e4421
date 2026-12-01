import argparse
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

from delivery.ledger import DeliveryLedger
from delivery.replay import UnknownDelivery, replay_audio
from delivery.runtime import LiveRuntime, open_runtime
from delivery.take import FrameNotReceived, delivery_to_dict, take_audio
from headset.bind import bind_headset
from headset.lookup import UnboundHeadset
from headset.roster import InvalidBinding
from headset.store import BindingStore
from loopcheck.errors import (
    DryVoiceOutOfRange,
    LoopConflict,
    LoopInvalid,
    LoopNotFound,
    LoopPending,
    UntrustedArtifact,
)
from loopcheck.service import (
    confirm_receipt,
    ensure_frame_takeable,
    open_loop_check,
    submit_capture,
)
from production.seal import require_frame_no
from production.source import SourceConflict, SourceOffline
from receipt.accept import accept_frame
from receipt.catalog import ReceiptCatalog, ReceiptConflict
from receipt.envelope import InvalidEnvelope, encode_envelope
from show.publish import ProgramConflict, publish_program
from show.roster import require_identifier
from show.store import ProgramStore, UnknownProgram


ROUTES = {'/program', '/seal', '/accept', '/bind', '/audio', '/replay',
          '/loop-check/open', '/loop-check/capture', '/loop-check/confirm'}
ERRORS = {
    ProgramConflict: (409, 'PROGRAM_CONFLICT'),
    UnknownProgram: (404, 'PROGRAM_NOT_FOUND'),
    SourceConflict: (409, 'SOURCE_CONFLICT'),
    SourceOffline: (503, 'SOURCE_OFFLINE'),
    InvalidEnvelope: (400, 'INVALID_PACKET'),
    ReceiptConflict: (409, 'RECEIPT_CONFLICT'),
    InvalidBinding: (400, 'INVALID_BINDING'),
    FrameNotReceived: (404, 'FRAME_NOT_RECEIVED'),
    UnboundHeadset: (404, 'HEADSET_UNBOUND'),
    UnknownDelivery: (404, 'DELIVERY_NOT_FOUND'),
    LoopInvalid: (400, 'INVALID_REQUEST'),
    UntrustedArtifact: (409, 'UNTRUSTED_ARTIFACT'),
    LoopConflict: (409, 'LOOP_CONFLICT'),
    DryVoiceOutOfRange: (409, 'DRY_VOICE_OUT_OF_RANGE'),
    LoopNotFound: (404, 'LOOP_NOT_FOUND'),
}


def _require_fields(payload: dict, required: set[str], optional: set[str] | None = None) -> None:
    keys = set(payload)
    if not required <= keys or keys - required - (optional or set()):
        raise ValueError('incorrect request fields for this operation')


class LiveHTTPServer(HTTPServer):
    def __init__(self, runtime: LiveRuntime, port: int):
        self.runtime = runtime
        super().__init__(('127.0.0.1', port), LiveRequestHandler)


class LiveRequestHandler(BaseHTTPRequestHandler):
    server: LiveHTTPServer
    timeout = 5

    def _reply(self, status: int, content: dict) -> None:
        body = json.dumps(content, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> dict:
        if self.headers.get_content_type() != 'application/json':
            raise ValueError('expected an application/json request body')
        length = int(self.headers.get('Content-Length', '0'))
        if length <= 0:
            raise ValueError('expected a nonempty JSON request body')
        body = self.rfile.read(length)
        if len(body) != length:
            raise ValueError('incomplete request body')
        try:
            data = json.loads(body)
        except (UnicodeError, RecursionError) as exc:
            raise ValueError('invalid JSON request body') from exc
        if not isinstance(data, dict):
            raise ValueError('request body must be a JSON object')
        return data

    def _dispatch(self, db, payload: dict) -> dict:
        programs = ProgramStore(db)
        if self.path == '/loop-check/open':
            return open_loop_check(db, payload)
        if self.path == '/loop-check/capture':
            return submit_capture(db, payload)
        if self.path == '/loop-check/confirm':
            return confirm_receipt(db, payload)
        if self.path == '/program':
            return publish_program(programs, payload).to_dict()
        if self.path == '/replay':
            _require_fields(payload, {'delivery_id'})
            delivery_id = payload['delivery_id']
            if type(delivery_id) is not int or delivery_id <= 0:
                raise ValueError('delivery_id must be a positive integer')
            return delivery_to_dict(db, replay_audio(DeliveryLedger(db), delivery_id))
        program_id = require_identifier(payload.get('program_id'), 'program_id')
        if self.path == '/bind':
            _require_fields(payload, {'program_id', 'headset_id', 'reader_id'})
            return bind_headset(
                programs, BindingStore(db), program_id,
                require_identifier(payload['headset_id'], 'headset_id'),
                require_identifier(payload['reader_id'], 'reader_id'),
            ).to_dict()
        frame_no = require_frame_no(payload.get('frame_no'))
        if self.path == '/seal':
            _require_fields(payload, {'program_id', 'frame_no', 'tracks'})
            frame = self.server.runtime.source.submit(programs.require(program_id), frame_no, payload['tracks'])
            return {'program_id': program_id, 'frame_no': frame_no, 'packet': encode_envelope(frame)}
        if self.path == '/accept':
            _require_fields(payload, {'program_id', 'frame_no', 'packet'})
            ensure_frame_takeable(db, program_id, frame_no)
            return accept_frame(programs, ReceiptCatalog(db), program_id, frame_no, payload['packet']).identity()
        _require_fields(payload, {'program_id', 'frame_no'}, {'headset_id'})
        headset_id = None
        if 'headset_id' in payload:
            headset_id = require_identifier(payload['headset_id'], 'headset_id')
        return delivery_to_dict(db, take_audio(db, program_id, frame_no, headset_id))

    def do_GET(self) -> None:
        if self.path == '/health':
            self._reply(200, {'status': 'ok'})
            return
        self.send_error(501, f'Unsupported method ({self.command!r})')

    def do_POST(self) -> None:
        if self.path not in ROUTES:
            self._reply(404, {'error': 'UNKNOWN_ROUTE', 'message': 'unknown live operation'})
            return
        try:
            payload = self._read_body()
            with self.server.runtime.connection() as db:
                result = self._dispatch(db, payload)
        except LoopPending as pending:
            if self.path == '/accept':
                self._reply(409, {'error': 'LOOP_PENDING',
                                  'message': 'the target frame is awaiting loop-check materials',
                                  'loop_id': pending.loop_id,
                                  'missing': pending.missing})
            else:
                self._reply(202, {'loop_id': pending.loop_id, 'missing': pending.missing})
            return
        except (ValueError, LookupError, SourceOffline) as exc:
            failure = ERRORS.get(type(exc))
            if failure is None and isinstance(exc, ValueError):
                failure = (400, 'INVALID_REQUEST')
            if failure is None:
                raise
            status, code = failure
            self._reply(status, {'error': code, 'message': str(exc)})
            return
        except TimeoutError:
            self._reply(408, {'error': 'REQUEST_TIMEOUT', 'message': 'request body timed out'})
            return
        self._reply(200, result)


def serve_http(runtime: LiveRuntime, port: int = 8000) -> LiveHTTPServer:
    return LiveHTTPServer(runtime, port)


def main() -> None:
    parser = argparse.ArgumentParser(description='Local read-aloud live audio service')
    parser.add_argument('--db', default='live.sqlite3', help='path to the SQLite file')
    parser.add_argument('--port', default=8000, type=int)
    parser.add_argument('--host', choices=('127.0.0.1',), default='127.0.0.1',
                        help='the service listens only on the IPv4 loopback address')
    args = parser.parse_args()
    runtime = open_runtime(args.db)
    try:
        with serve_http(runtime, args.port) as server:
            print(f'Listening on http://127.0.0.1:{server.server_port}', flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        runtime.close()


if __name__ == '__main__':
    main()
