import json
from contextlib import ExitStack, closing
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from delivery.http import serve_http
from delivery.runtime import open_runtime
from field.http import serve_field
from field.runtime import open_field_runtime


def program_definition(program_id='river', frame_samples=1, sample_rate=8000,
                       reader_ids=('a', 'b'), microphone_ids=('mic-a', 'mic-b'),
                       display_names=('甲', '乙')):
    return {
        'program_id': program_id,
        'sample_rate': sample_rate,
        'frame_samples': frame_samples,
        'readers': [
            {'reader_id': reader, 'microphone_id': mic, 'display_name': name}
            for reader, mic, name in zip(reader_ids, microphone_ids, display_names, strict=True)
        ],
    }


def submission(frame_no, positions, program_id='river'):
    return {
        'program_id': program_id,
        'frame_no': frame_no,
        'tracks': {
            'background': [position[0] for position in positions],
            'a': [position[1] for position in positions],
            'b': [position[2] for position in positions],
        },
    }


class LiveFixture:
    def __init__(self, db_path=None):
        self.db_path = db_path

    def __enter__(self):
        self.resources = ExitStack()
        try:
            if self.db_path is None:
                directory = self.resources.enter_context(TemporaryDirectory(prefix='read-aloud-'))
                self.db_path = Path(directory) / 'live.sqlite3'
            self.runtime = open_runtime(self.db_path)
            self.resources.callback(self.runtime.close)
            self.server = serve_http(self.runtime, port=0)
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
            raise RuntimeError('HTTP fixture did not stop')

    def call(self, route, **payload):
        wire = json.dumps(payload).encode('utf-8')
        with closing(HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)) as client:
            client.request('POST', f'/{route}', body=wire,
                           headers={'Content-Type': 'application/json'})
            response = client.getresponse()
            return response.status, json.loads(response.read())

    def ok(self, route, **payload):
        status, result = self.call(route, **payload)
        if status != 200:
            raise RuntimeError(f'/{route} returned HTTP {status}: {result}')
        return result

    def configure(self, **settings):
        return self.ok('program', **program_definition(**settings))

    def seal(self, frame_no, positions, program_id='river'):
        return self.ok('seal', **submission(frame_no, positions, program_id))

    def accept(self, sealed):
        return self.ok('accept', **sealed)

    def stock(self, frame_no, positions, program_id='river'):
        return self.accept(self.seal(frame_no, positions, program_id))

    def bind(self, reader_id, program_id='river', headset_id='H'):
        return self.ok('bind', program_id=program_id, headset_id=headset_id, reader_id=reader_id)

    def audio(self, frame_no, program_id='river', headset_id=None):
        payload = {'program_id': program_id, 'frame_no': frame_no}
        if headset_id is not None:
            payload['headset_id'] = headset_id
        return self.ok('audio', **payload)

    def replay(self, delivery):
        return self.ok('replay', delivery_id=delivery['delivery_id'])

    def delivery_count(self):
        with self.runtime.connection() as db:
            return db.execute('SELECT COUNT(*) FROM deliveries').fetchone()[0]

    def receipt_count(self, program_id='river'):
        with self.runtime.connection() as db:
            return db.execute('SELECT COUNT(*) FROM receipts WHERE program_id = ?',
                              (program_id,)).fetchone()[0]
