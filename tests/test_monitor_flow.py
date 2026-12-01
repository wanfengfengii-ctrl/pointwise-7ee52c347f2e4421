import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.support import LiveFixture, submission


class MonitorFlowTests(unittest.TestCase):
    def assert_source_offline(self, live):
        live.runtime.close_source()
        status, error = live.call('seal', **submission(99, [(0, 0, 0)]))
        self.assertEqual((status, error['error']), (503, 'SOURCE_OFFLINE'))
        self.assertNotIn('packet', error)

    def assert_monitor(self, delivery, reader, mic, frame_no, samples, program_id='river'):
        self.assertEqual(delivery['samples'], samples)
        self.assertEqual(delivery['channel'], {
            'kind': 'monitor', 'reader_id': reader, 'microphone_id': mic, 'headset_id': 'H',
        })
        self.assertEqual(delivery['provenance']['program_id'], program_id)
        self.assertEqual(delivery['provenance']['frame_no'], frame_no)

    def test_offline_saturation(self):
        with LiveFixture() as live:
            live.configure()
            receipt = live.stock(1, [(80, 70, 30)])
            self.assert_source_offline(live)
            public = live.audio(1)
            live.bind('a')
            a = live.audio(1, headset_id='H')
            live.bind('b')
            b = live.audio(1, headset_id='H')
            self.assertEqual(public['samples'], [127])
            self.assert_monitor(a, 'a', 'mic-a', 1, [110])
            self.assert_monitor(b, 'b', 'mic-b', 1, [127])
            self.assertEqual(a['provenance'], public['provenance'])
            self.assertEqual(b['provenance'], public['provenance'])
            self.assertEqual(a['receipt_order'], receipt['receipt_order'])
            self.assertEqual(b['receipt_order'], receipt['receipt_order'])

    def test_indistinguishable_public(self):
        with LiveFixture() as live:
            live.configure()
            live.stock(1, [(80, 70, 30)])
            live.stock(2, [(70, 70, 30)])
            self.assert_source_offline(live)
            self.assertEqual([live.audio(frame)['samples'] for frame in (1, 2)], [[127], [127]])
            live.bind('a')
            self.assert_monitor(live.audio(1, headset_id='H'), 'a', 'mic-a', 1, [110])
            self.assert_monitor(live.audio(2, headset_id='H'), 'a', 'mic-a', 2, [100])

    def test_negative_clipping(self):
        with LiveFixture() as live:
            live.configure()
            live.stock(1, [(-100, -70, -20)])
            self.assert_source_offline(live)
            self.assertEqual(live.audio(1)['samples'], [-128])
            live.bind('a')
            self.assert_monitor(live.audio(1, headset_id='H'), 'a', 'mic-a', 1, [-120])
            live.bind('b')
            self.assert_monitor(live.audio(1, headset_id='H'), 'b', 'mic-b', 1, [-128])

    def test_rebind_and_replay(self):
        with LiveFixture() as live:
            live.configure()
            live.stock(1, [(80, 70, 30)])
            self.assert_source_offline(live)
            live.bind('a')
            original = live.audio(1, headset_id='H')
            self.assertEqual(live.bind('b')['reader_id'], 'b')
            later = live.audio(1, headset_id='H')
            self.assert_monitor(original, 'a', 'mic-a', 1, [110])
            self.assert_monitor(later, 'b', 'mic-b', 1, [127])
            self.assertEqual(original['provenance'], later['provenance'])
            self.assertNotEqual(original['delivery_id'], later['delivery_id'])
            count = live.delivery_count()
            self.assertEqual(live.replay(original), original)
            self.assertEqual(live.replay(later), later)
            self.assertEqual(live.delivery_count(), count)

    def test_invalid_rebind(self):
        with LiveFixture() as live:
            live.configure()
            live.stock(1, [(80, 70, 30)])
            self.assert_source_offline(live)
            live.bind('a')
            status, error = live.call('bind', program_id='river', headset_id='H', reader_id='guest')
            self.assertEqual((status, error['error']), (400, 'INVALID_BINDING'))
            self.assert_monitor(live.audio(1, headset_id='H'), 'a', 'mic-a', 1, [110])

    def test_program_isolation(self):
        with LiveFixture() as live:
            live.configure()
            live.configure(program_id='other', reader_ids=('c', 'd'), microphone_ids=('mic-c', 'mic-d'))
            live.stock(1, [(80, 70, 30)])
            live.stock(1, [(1, 21, 3)], program_id='other')
            self.assert_source_offline(live)
            live.bind('a')
            live.bind('d', program_id='other')
            self.assert_monitor(live.audio(1, headset_id='H'), 'a', 'mic-a', 1, [110])
            self.assert_monitor(live.audio(1, program_id='other', headset_id='H'),
                                'd', 'mic-d', 1, [22], program_id='other')

    def test_same_value_frames(self):
        with LiveFixture() as live:
            live.configure()
            first = live.stock(7, [(80, 70, 30)])
            second = live.stock(9, [(80, 70, 30)])
            self.assert_source_offline(live)
            live.bind('a')
            frame_7 = live.audio(7, headset_id='H')
            frame_9 = live.audio(9, headset_id='H')
            self.assert_monitor(frame_7, 'a', 'mic-a', 7, [110])
            self.assert_monitor(frame_9, 'a', 'mic-a', 9, [110])
            self.assertEqual(frame_7['receipt_order'], first['receipt_order'])
            self.assertEqual(frame_9['receipt_order'], second['receipt_order'])
            self.assertNotEqual(frame_7['delivery_id'], frame_9['delivery_id'])

    def test_same_microphone_bytes(self):
        with LiveFixture() as live:
            live.configure(display_names=('朗读员', '朗读员'))
            live.stock(1, [(10, 20, 20)])
            self.assert_source_offline(live)
            live.bind('a')
            self.assert_monitor(live.audio(1, headset_id='H'), 'a', 'mic-a', 1, [30])
            live.bind('b')
            self.assert_monitor(live.audio(1, headset_id='H'), 'b', 'mic-b', 1, [30])

    def test_unknown_delivery(self):
        with LiveFixture() as live:
            status, error = live.call('replay', delivery_id=7)
            self.assertEqual((status, error['error']), (404, 'DELIVERY_NOT_FOUND'))
            self.assertEqual(live.delivery_count(), 0)

    def test_reopen_without_reset(self):
        with TemporaryDirectory() as directory:
            db = Path(directory) / 'shift.sqlite3'
            with LiveFixture(db) as live:
                live.configure()
                live.stock(1, [(80, 70, 30)])
                self.assert_source_offline(live)
                live.bind('a')
                original = live.audio(1, headset_id='H')
                live.bind('b')
            with LiveFixture(db) as live:
                self.assert_source_offline(live)
                later = live.audio(1, headset_id='H')
                self.assert_monitor(later, 'b', 'mic-b', 1, [127])
                self.assertEqual(live.replay(original), original)
                self.assert_monitor(original, 'a', 'mic-a', 1, [110])
                self.assertNotEqual(later['delivery_id'], original['delivery_id'])

    def test_unbound_headset(self):
        with LiveFixture() as live:
            live.configure()
            live.stock(1, [(80, 70, 30)])
            self.assert_source_offline(live)
            self.assertEqual(live.audio(1)['samples'], [127])
            before = live.delivery_count()
            status, error = live.call('audio', program_id='river', frame_no=1, headset_id='H')
            self.assertEqual((status, error['error']), (404, 'HEADSET_UNBOUND'))
            self.assertNotIn('samples', error)
            self.assertNotIn('delivery_id', error)
            self.assertEqual(live.delivery_count(), before)


if __name__ == '__main__':
    unittest.main()
