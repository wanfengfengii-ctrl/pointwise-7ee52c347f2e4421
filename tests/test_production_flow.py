import json
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from production.source import SourceSession
from receipt.envelope import encode_envelope
from show.program import make_program
from tests.support import LiveFixture, program_definition, submission


class ProgramFlowTests(unittest.TestCase):
    def test_seal_and_accept(self):
        with LiveFixture() as live:
            configured = live.configure()
            sealed = live.seal(3, [(2, 5, 7)])
            received = live.accept(sealed)
            self.assertEqual(configured, program_definition())
            self.assertEqual(received, {'program_id': 'river', 'frame_no': 3, 'receipt_order': 1})
            audio = live.audio(3)
            self.assertEqual(audio['samples'], [14])
            self.assertEqual(audio['provenance']['frame_no'], 3)
            self.assertEqual(audio['provenance']['sample_rate'], 8000)
            self.assertEqual(audio['receipt_order'], received['receipt_order'])

    def test_same_program_config(self):
        with LiveFixture() as live:
            original = live.configure()
            self.assertEqual(live.configure(), original)
            result = live.call('program', **program_definition(frame_samples=2))
            self.assertEqual((result[0], result[1]['error']), (409, 'PROGRAM_CONFLICT'))
            self.assertEqual(live.configure(), original)
            self.assertEqual(live.stock(1, [(0, 0, 0)])['receipt_order'], 1)

    def test_duplicate_microphone(self):
        with LiveFixture() as live:
            bad = program_definition(microphone_ids=('shared', 'shared'))
            status, error = live.call('program', **bad)
            self.assertEqual((status, error['error']), (400, 'INVALID_REQUEST'))
            status, error = live.call('seal', **submission(1, [(0, 0, 0)]))
            self.assertEqual((status, error['error']), (404, 'PROGRAM_NOT_FOUND'))
            live.configure()
            self.assertEqual(live.stock(1, [(0, 0, 0)])['receipt_order'], 1)

    def test_invalid_timebase(self):
        with LiveFixture() as live:
            for rate, length in [(0, 1), (8000, 0), (True, 1), (8000, 1.5)]:
                with self.subTest(rate=rate, length=length):
                    status, error = live.call('program', **program_definition(
                        sample_rate=rate, frame_samples=length))
                    self.assertEqual((status, error['error']), (400, 'INVALID_REQUEST'))
                    status, error = live.call('seal', **submission(1, [(0, 0, 0)]))
                    self.assertEqual((status, error['error']), (404, 'PROGRAM_NOT_FOUND'))
            self.assertEqual(live.configure(), program_definition())

    def test_sealed_snapshot(self):
        with LiveFixture() as live, closing(SourceSession()) as source:
            config = live.configure()
            program = make_program(config)
            raw = submission(4, [(10, 20, 30)])['tracks']
            sealed = source.submit(program, 4, raw)
            raw['background'][0] = -100
            raw['a'].append(4)
            config['readers'][0]['microphone_id'] = 'changed'
            receipt = live.accept({'program_id': 'river', 'frame_no': 4,
                                   'packet': encode_envelope(sealed)})
            public = live.audio(4)
            self.assertEqual(public['receipt_order'], receipt['receipt_order'])
            self.assertEqual(public['samples'], [60])
            self.assertEqual(public['provenance']['microphones'][0],
                             {'reader_id': 'a', 'microphone_id': 'mic-a'})
            live.runtime.close_source()
            live.bind('a')
            self.assertEqual(live.audio(4, headset_id='H')['samples'], [40])

    def test_duplicate_accept(self):
        with LiveFixture() as live:
            live.configure()
            first_packet = live.seal(1, [(1, 2, 3)])
            first = live.accept(first_packet)
            second = live.stock(2, [(4, 5, 6)])
            formatted = {**first_packet, 'packet': json.dumps(json.loads(first_packet['packet']), indent=2)}
            self.assertEqual(live.accept(formatted), first)
            self.assertEqual((first['receipt_order'], second['receipt_order']), (1, 2))
            self.assertEqual(live.audio(1)['receipt_order'], first['receipt_order'])
            self.assertEqual(live.audio(2)['receipt_order'], second['receipt_order'])
            self.assertEqual(live.receipt_count(), 2)
            self.assertEqual(live.stock(3, [(7, 8, 9)])['receipt_order'], 3)

    def test_reopen_without_reset(self):
        with TemporaryDirectory() as directory:
            database = Path(directory) / 'shift.sqlite3'
            with LiveFixture(database) as live:
                original = live.configure()
                first_packet = live.seal(5, [(1, 2, 3)])
                first = live.accept(first_packet)
                second = live.stock(2, [(4, 5, 6)])
            with LiveFixture(database) as reopened:
                self.assertEqual(reopened.configure(), original)
                self.assertEqual(reopened.accept(first_packet), first)
                self.assertEqual(reopened.audio(5)['receipt_order'], first['receipt_order'])
                self.assertEqual(reopened.audio(2)['receipt_order'], second['receipt_order'])
                self.assertEqual(reopened.stock(7, [(3, 5, 7)])['receipt_order'], 3)

    def test_track_length(self):
        with LiveFixture() as live:
            live.configure(frame_samples=2)
            correct = {'background': [1, 2], 'a': [3, 4], 'b': [5, 6]}
            for invalid in (
                {**correct, 'a': [3]},
                {**correct, 'b': [5, 6, 7]},
                {**correct, 'background': []},
                {'background': [1, 2], 'b': [5, 6]},
                {'background': [1], 'a': [3], 'b': [5]},
            ):
                with self.subTest(tracks=invalid):
                    status, error = live.call('seal', program_id='river', frame_no=1, tracks=invalid)
                    self.assertEqual((status, error['error']), (400, 'INVALID_REQUEST'))
                    self.assertNotIn('packet', error)
            self.assertEqual(live.receipt_count(), 0)
            live.stock(1, [(1, 3, 5), (2, 4, 6)])
            self.assertEqual(live.audio(1)['samples'], [9, 12])

    def test_invalid_pcm(self):
        with LiveFixture() as live:
            live.configure()
            for value in (128, -129, True, 0.5, None):
                with self.subTest(sample=value):
                    status, error = live.call('seal', **submission(1, [(0, 0, value)]))
                    self.assertEqual((status, error['error']), (400, 'INVALID_REQUEST'))
                    self.assertNotIn('packet', error)
            self.assertEqual(live.receipt_count(), 0)
            live.stock(1, [(0, 0, 0)])
            self.assertEqual(live.audio(1)['samples'], [0])


if __name__ == '__main__':
    unittest.main()
