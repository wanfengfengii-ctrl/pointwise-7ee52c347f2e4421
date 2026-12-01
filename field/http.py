"""HTTP entry point for the independent site (field) loop-check service.

Run on its own loopback port with its own SQLite file:

    python3 -B -m field.http --db field.sqlite3 --port 8001
"""

import argparse
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

from field.runtime import FieldRuntime, open_field_runtime
from field.service import install_loop, play_loop
from loopcheck.errors import (
    DryVoiceOutOfRange,
    InvalidArtifact,
    LoopConflict,
    LoopInvalid,
    LoopNotFound,
    UntrustedArtifact,
)

ROUTES = {'/loop-check/install', '/loop-check/play'}
ERRORS = {
    InvalidArtifact: (400, 'INVALID_REQUEST'),
    LoopInvalid: (400, 'INVALID_REQUEST'),
    UntrustedArtifact: (409, 'UNTRUSTED_ARTIFACT'),
    LoopConflict: (409, 'LOOP_CONFLICT'),
    DryVoiceOutOfRange: (409, 'DRY_VOICE_OUT_OF_RANGE'),
    LoopNotFound: (404, 'LOOP_NOT_FOUND'),
}


class FieldHTTPServer(HTTPServer):
    def __init__(self, runtime: FieldRuntime, port: int):
        self.runtime = runtime
        super().__init__(('127.0.0.1', port), FieldRequestHandler)


class FieldRequestHandler(BaseHTTPRequestHandler):
    server: FieldHTTPServer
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

    def do_GET(self) -> None:
        if self.path == '/health':
            self._reply(200, {'status': 'ok'})
            return
        self.send_error(501, f'Unsupported method ({self.command!r})')

    def do_POST(self) -> None:
        if self.path not in ROUTES:
            self._reply(404, {'error': 'UNKNOWN_ROUTE', 'message': 'unknown field operation'})
            return
        try:
            payload = self._read_body()
            with self.server.runtime.connection() as db:
                if self.path == '/loop-check/install':
                    if set(payload) != {'installation'}:
                        raise InvalidArtifact('install requires an installation object')
                    loop_id = install_loop(db, payload['installation'])
                    result = {'loop_id': loop_id}
                else:
                    result = play_loop(db, payload)
        except (ValueError, LookupError) as exc:
            failure = ERRORS.get(type(exc))
            if failure is None and isinstance(exc, ValueError):
                failure = (400, 'INVALID_REQUEST')
            if failure is None:
                raise
            status, code = failure
            self._reply(status, {'error': code, 'message': str(exc)})
            return
        self._reply(200, result)


def serve_field(runtime: FieldRuntime, port: int = 8001) -> FieldHTTPServer:
    return FieldHTTPServer(runtime, port)


def main() -> None:
    parser = argparse.ArgumentParser(description='Site loop-check speaker service')
    parser.add_argument('--db', default='field.sqlite3', help='path to the SQLite file')
    parser.add_argument('--port', default=8001, type=int)
    parser.add_argument('--host', choices=('127.0.0.1',), default='127.0.0.1',
                        help='the service listens only on the IPv4 loopback address')
    args = parser.parse_args()
    runtime = open_field_runtime(args.db)
    try:
        with serve_field(runtime, args.port) as server:
            print(f'Listening on http://127.0.0.1:{server.server_port}', flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        runtime.close()


if __name__ == '__main__':
    main()
