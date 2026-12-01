"""HTTP fixtures and helpers for the two loop-check services."""

import json
from contextlib import ExitStack, closing
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from field.http import serve_field
from field.runtime import open_field_runtime
from tests.support import LiveFixture


def http_call(port, route, **payload):
    wire = json.dumps(payload).encode('utf-8')
    with closing(HTTPConnection('127.0.0.1', port, timeout=5)) as client:
        client.request('POST', f'/{route}', body=wire,
                       headers={'Content-Type': 'application/json'})
        response = client.getresponse()
        return response.status, json.loads(response.read())


class FieldFixture:
    """Independent site service with its own persistent SQLite database."""

    def __init__(self, db_path=None):
        self.db_path = db_path

    def __enter__(self):
        self.resources = ExitStack()
        try:
            if self.db_path is None:
                directory = self.resources.enter_context(TemporaryDirectory(prefix='field-'))
                self.db_path = Path(directory) / 'field.sqlite3'
            self.runtime = open_field_runtime(self.db_path)
            self.resources.callback(self.runtime.close)
            self.server = serve_field(self.runtime, port=0)
            self.resources.callback(self.server.server_close)
            self.thread = Thread(target=self.server.serve_forever,
                                 kwargs={'poll_interval': 0.02}, daemon=True)
            self.thread.start()
            self.resources.callback(self._stop_http)
            return self
        except BaseException:
            self.resources.close()
            raise

    def __exit__(self, *exc):
        return self.resources.__exit__(*exc)

    def _stop_http(self):
        self.server.shutdown()
        self.thread.join(timeout=5)
        if self.thread.is_alive():
            raise RuntimeError('field HTTP fixture did not stop')

    @property
    def port(self):
        return self.server.server_port

    def call(self, route, **payload):
        return http_call(self.port, route, **payload)

    def ok(self, route, **payload):
        status, result = self.call(route, **payload)
        if status != 200:
            raise RuntimeError(f'/{route} returned HTTP {status}: {result}')
        return result


class LoopPair:
    """Acceptance and field services backed by separate databases."""

    def __init__(self, accept_db=None, field_db=None):
        self.accept_db = accept_db
        self.field_db = field_db

    def __enter__(self):
        self.stack = ExitStack()
        self.live = self.stack.enter_context(LiveFixture(self.accept_db))
        self.field = self.stack.enter_context(FieldFixture(self.field_db))
        return self

    def __exit__(self, *exc):
        return self.stack.__exit__(*exc)

    def open(self, **payload):
        return self.live.call('loop-check/open', **payload)

    def install(self, installation):
        return self.field.call('loop-check/install', installation=installation)

    def play(self, loop_id, delivery_id):
        return self.field.call('loop-check/play', loop_id=loop_id,
                               delivery_id=delivery_id)

    def capture(self, loop_id, tracks):
        return self.live.call('loop-check/capture', loop_id=loop_id, tracks=tracks)

    def confirm(self, loop_id, receipt):
        return self.live.call('loop-check/confirm', loop_id=loop_id, receipt=receipt)

    def prepare(self, frame_no=2, capture_positions=((40, 120, 10),),
                microphone_id='mic-a', **open_kwargs):
        from loop_check_example import prepare
        first, second, capture, ordinary_packet = prepare(self.live)
        payload = {
            'loop_id': open_kwargs.pop('loop_id', 'loop-1'),
            'program_id': 'river',
            'headset_id': 'H',
            'frame_no': frame_no,
            'microphone_id': microphone_id,
            'delivery_ids': [first['delivery_id'], second['delivery_id']],
            **open_kwargs,
        }
        status, opened = self.open(**payload)
        assert status == 200, opened
        return {
            'first': first,
            'second': second,
            'capture': capture['tracks'],
            'ordinary_packet': ordinary_packet,
            'opened': opened,
        }
