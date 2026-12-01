import json
import unittest
from contextlib import closing

from production.source import SourceSession
from receipt.envelope import encode_envelope
from show.program import make_program
from tests.support import LiveFixture, submission


class AudienceFlowTests(unittest.TestCase):
    def test_bad_receipt_preserves_audio(self):
        with LiveFixture() as live:
            live.configure()
            sealed = live.seal(1, [(10, 20, 30)])
            received = live.accept(sealed)
            original = live.audio(1)
            bad_origin = json.loads(sealed['packet'])
            bad_origin['provenance']['microphones'][0]['microphone_id'] = 'foreign-mic'
            bad_origin['public_pcm'][0] = -7
            bad_pcm = json.loads(sealed['packet'])
            bad_pcm['public_pcm'] = [128]
            for packet in ('{', json.dumps(bad_origin), json.dumps(bad_pcm)):
                with self.subTest(packet=packet):
                    status, error = live.call('accept', **{**sealed, 'packet': packet})
                    self.assertEqual((status, error['error']), (400, 'INVALID_PACKET'))
                    self.assertNotIn('receipt_order', error)
                    after = live.audio(1)
                    self.assertEqual(after['samples'], [60])
                    self.assertEqual(after['provenance'], original['provenance'])
                    self.assertEqual(after['receipt_order'], received['receipt_order'])
            self.assertEqual(live.receipt_count(), 1)
            self.assertEqual(live.accept(sealed), received)

    def test_valid_conflict(self):
        with LiveFixture() as live, closing(SourceSession()) as another_source:
            program = make_program(live.configure())
            original = live.stock(1, [(1, 2, 3)])
            audio = live.audio(1)
            tracks = submission(1, [(10, 20, 30)])['tracks']
            alternate = another_source.submit(program, 1, tracks)
            packet = encode_envelope(alternate)
            status, error = live.call('accept', program_id='river', frame_no=1, packet=packet)
            self.assertEqual((status, error['error']), (409, 'RECEIPT_CONFLICT'))
            later = live.audio(1)
            self.assertEqual(later['samples'], [6])
            self.assertEqual(later['provenance'], audio['provenance'])
            self.assertEqual(later['receipt_order'], original['receipt_order'])
            self.assertEqual(live.stock(2, [(10, 20, 30)])['receipt_order'], 2)

    def test_same_value_frames(self):
        with LiveFixture() as live:
            live.configure()
            first = live.stock(9, [(1, 2, 3)])
            second = live.stock(7, [(1, 2, 3)])
            self.assertEqual((first['receipt_order'], second['receipt_order']), (1, 2))
            audio_7 = live.audio(7)
            audio_9 = live.audio(9)
            self.assertEqual((audio_7['samples'], audio_9['samples']), ([6], [6]))
            self.assertEqual((audio_7['provenance']['frame_no'], audio_9['provenance']['frame_no']), (7, 9))
            self.assertEqual((audio_7['receipt_order'], audio_9['receipt_order']), (2, 1))
            self.assertNotEqual(audio_7['delivery_id'], audio_9['delivery_id'])

    def test_packet_key_mismatch(self):
        with LiveFixture() as live:
            live.configure()
            sealed = live.seal(3, [(1, 2, 3)])
            status, error = live.call('accept', **{**sealed, 'frame_no': 4})
            self.assertEqual((status, error['error']), (400, 'INVALID_PACKET'))
            self.assertEqual(live.receipt_count(), 0)
            self.assertEqual(live.accept(sealed)['frame_no'], 3)

    def test_public_clipping(self):
        with LiveFixture() as live:
            live.configure(frame_samples=4)
            live.stock(5, [(80, 70, 30), (-100, -70, -20), (100, 100, -100), (-100, -100, 100)])
            delivery = live.audio(5)
            self.assertEqual(delivery['samples'], [127, -128, 100, -100])
            self.assertEqual(delivery['channel'], {'kind': 'public'})
            self.assertEqual(delivery['provenance']['frame_no'], 5)
            self.assertEqual(live.replay(delivery), delivery)

    def test_not_received(self):
        with LiveFixture() as live:
            live.configure()
            live.configure(program_id='other')
            live.stock(7, [(1, 2, 3)])
            live.stock(9, [(4, 5, 6)])
            live.seal(8, [(1, 1, 1)])
            live.stock(8, [(1, 2, 3)], program_id='other')
            self.assertEqual(live.audio(7)['samples'], [6])
            self.assertEqual(live.audio(9)['samples'], [15])
            self.assertEqual(live.audio(8, program_id='other')['provenance']['program_id'], 'other')
            before = live.delivery_count()
            status, error = live.call('audio', program_id='river', frame_no=8)
            self.assertEqual(status, 404)
            self.assertEqual(error['error'], 'FRAME_NOT_RECEIVED')
            self.assertNotIn('samples', error)
            self.assertNotIn('delivery_id', error)
            self.assertEqual(live.delivery_count(), before)


if __name__ == '__main__':
    unittest.main()
