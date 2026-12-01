import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from delivery.speaker import SpeakerDevice


class SpeakerDeviceTests(unittest.TestCase):
    def test_reopen_preserves_separate_outputs_with_equal_pcm(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'speaker.sqlite3'
            with closing(sqlite3.connect(path, isolation_level=None)) as db:
                device = SpeakerDevice(db)
                device.initialize()
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    first = device.emit([110, 0, -128])
                    second = device.emit([110, 0, -128])
                self.assertNotEqual(first.playback_id, second.playback_id)
                self.assertEqual(first.samples, (110, 0, -128))
            with closing(sqlite3.connect(path, isolation_level=None)) as db:
                device = SpeakerDevice(db)
                device.initialize()
                self.assertEqual(device.find(first.playback_id), first)
                self.assertEqual(device.find(second.playback_id), second)

    def test_rollback_and_invalid_pcm_leave_no_output(self):
        with closing(sqlite3.connect(':memory:', isolation_level=None)) as db:
            device = SpeakerDevice(db)
            device.initialize()
            with self.assertRaises(RuntimeError):
                device.emit([10])
            db.execute('BEGIN IMMEDIATE')
            provisional = device.emit([10])
            db.rollback()
            self.assertIsNone(device.find(provisional.playback_id))
            with db:
                db.execute('BEGIN IMMEDIATE')
                for samples in ([], [128], [True]):
                    with self.subTest(samples=samples), self.assertRaises(ValueError):
                        device.emit(samples)
            self.assertIsNone(device.find(provisional.playback_id))


if __name__ == '__main__':
    unittest.main()
