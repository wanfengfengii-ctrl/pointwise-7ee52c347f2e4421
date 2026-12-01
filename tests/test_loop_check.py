import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from loopcheck.security import DEFAULT_SECRET, sign
from tests.loop_support import LoopPair, http_call
from tests.support import submission


class LoopCheckFlowTests(unittest.TestCase):
    def test_capture_first_then_receipt_produces_documented_pcm(self):
        with LoopPair() as pair:
            ready = pair.prepare()
            first, second = ready['first'], ready['second']
            self.assertEqual([first['samples'], second['samples']], [[110], [127]])
            self.assertEqual(ready['opened']['policy'], 'site_first')

            # Pending target: ordinary /audio 202 with both missing, no delivery id.
            status, body = pair.live.call('audio', program_id='river', frame_no=2)
            self.assertEqual(status, 202)
            self.assertEqual(body, {'loop_id': 'loop-1',
                                    'missing': ['capture', 'receipt']})
            self.assertNotIn('delivery_id', body)

            # Ordinary /accept on the pending target is rejected with 409.
            status, body = pair.live.call('accept', **ready['ordinary_packet'])
            self.assertEqual(status, 409)
            self.assertEqual(body['error'], 'LOOP_PENDING')

            self.assertEqual(pair.install(ready['opened']['installation'])[0], 200)
            status, receipt = pair.play('loop-1', first['delivery_id'])
            self.assertEqual(status, 200)
            self.assertEqual(receipt['payload']['samples'], [110])

            # Capture first: waiting on the verified receipt.
            status, body = pair.capture('loop-1', ready['capture'])
            self.assertEqual((status, body),
                             (202, {'loop_id': 'loop-1', 'missing': ['receipt']}))
            # Resending the same capture keeps returning the current state.
            self.assertEqual(pair.capture('loop-1', ready['capture']), (status, body))

            status, settled = pair.confirm('loop-1', receipt)
            self.assertEqual(status, 200)
            self.assertEqual(settled, {
                'program_id': 'river', 'frame_no': 2, 'receipt_order': 2,
                'loop_check': {'loop_id': 'loop-1',
                               'delivery_id': first['delivery_id']},
            })

            public = pair.live.audio(2)
            pair.live.bind('a')
            monitor_a = pair.live.audio(2, headset_id='H')
            pair.live.bind('b')
            monitor_b = pair.live.audio(2, headset_id='H')
            self.assertEqual(public['samples'], [60])
            self.assertEqual(monitor_a['samples'], [50])
            self.assertEqual(monitor_b['samples'], [50])
            for delivery in (public, monitor_a, monitor_b):
                self.assertEqual(delivery['loop_check'],
                                 {'loop_id': 'loop-1', 'delivery_id': first['delivery_id']})
                self.assertEqual(delivery['receipt_order'], 2)
            replayed = pair.live.replay(public)
            self.assertEqual(replayed['samples'], [60])
            self.assertEqual(replayed['loop_check'], public['loop_check'])
            # The target frame only occupies one receipt slot.
            self.assertEqual(pair.live.receipt_count(), 2)

    def test_receipt_first_then_capture_in_a_clean_shift(self):
        with LoopPair() as pair:
            ready = pair.prepare(loop_id='loop-2')
            first = ready['first']
            pair.install(ready['opened']['installation'])
            _, receipt = pair.play('loop-2', first['delivery_id'])
            status, body = pair.confirm('loop-2', receipt)
            self.assertEqual((status, body),
                             (202, {'loop_id': 'loop-2', 'missing': ['capture']}))
            status, settled = pair.capture('loop-2', ready['capture'])
            self.assertEqual(status, 200)
            self.assertEqual(settled['receipt_order'], 2)
            self.assertEqual(pair.live.audio(2)['samples'], [60])

    def test_only_one_actual_playback_survives_lost_response_and_restart(self):
        with TemporaryDirectory() as directory:
            field_db = Path(directory) / 'field.sqlite3'
            with LoopPair(field_db=field_db) as pair:
                ready = pair.prepare(loop_id='loop-3')
                first = ready['first']
                pair.install(ready['opened']['installation'])
                _, receipt = pair.play('loop-3', first['delivery_id'])
                playback_id = receipt['payload']['playback_id']
                # Re-issuing the identical play returns the same physical playback id.
                _, again = pair.play('loop-3', first['delivery_id'])
                self.assertEqual(again['payload']['playback_id'], playback_id)
            # Restart the site service from its own database: idempotent replay.
            with LoopPair(field_db=field_db) as reopened:
                _, replayed = reopened.play('loop-3', first['delivery_id'])
                self.assertEqual(replayed['payload']['playback_id'], playback_id)

    def test_preselected_policy_forces_named_delivery(self):
        with LoopPair() as pair:
            ready = pair.prepare(loop_id='loop-4',
                                 selected_delivery_id=1)
            self.assertEqual(ready['opened']['policy'], 'preselected')
            pair.install(ready['opened']['installation'])
            # First attempt with the other candidate is refused, no playback happens.
            status, body = pair.play('loop-4', ready['second']['delivery_id'])
            self.assertEqual(status, 409)
            self.assertEqual(body['error'], 'LOOP_CONFLICT')
            status, receipt = pair.play('loop-4', ready['first']['delivery_id'])
            self.assertEqual(status, 200)
            pair.capture('loop-4', ready['capture'])
            status, settled = pair.confirm('loop-4', receipt)
            self.assertEqual(status, 200)
            self.assertEqual(
                settled['loop_check']['delivery_id'], ready['first']['delivery_id'])

    def test_site_first_locks_the_first_playback(self):
        with LoopPair() as pair:
            ready = pair.prepare(loop_id='loop-5')
            pair.install(ready['opened']['installation'])
            status, receipt = pair.play('loop-5', ready['second']['delivery_id'])
            self.assertEqual(status, 200)
            self.assertEqual(receipt['payload']['samples'], [127])
            # Switching choice after the first audible output is rejected.
            status, body = pair.play('loop-5', ready['first']['delivery_id'])
            self.assertEqual(status, 409)
            pair.capture('loop-5', ready['capture'])
            status, settled = pair.confirm('loop-5', receipt)
            self.assertEqual(status, 200)
            public = pair.live.audio(2)
            pair.live.bind('a')
            monitor_a = pair.live.audio(2, headset_id='H')
            pair.live.bind('b')
            monitor_b = pair.live.audio(2, headset_id='H')
            # 120 - 127 = -7 dry voice; public clips 40 + (-7) + 10 = 43.
            self.assertEqual(public['samples'], [43])
            self.assertEqual(monitor_a['samples'], [50])
            self.assertEqual(monitor_b['samples'], [33])

    def test_dry_voice_out_of_range_blocks_settlement(self):
        with LoopPair() as pair:
            ready = pair.prepare(loop_id='loop-6')
            pair.install(ready['opened']['installation'])
            _, receipt = pair.play('loop-6', ready['first']['delivery_id'])
            # Recorded -30 minus playback 110 = -140, outside signed 8-bit PCM.
            tracks = {'background': [40], 'a': [-30], 'b': [10]}
            pair.capture('loop-6', tracks)
            before = pair.live.receipt_count()
            status, body = pair.confirm('loop-6', receipt)
            self.assertEqual(status, 409)
            self.assertEqual(body['error'], 'DRY_VOICE_OUT_OF_RANGE')
            # Nothing was accepted and the loop remains pending; the ordinary
            # entrance reports the same 202 with the outstanding materials.
            self.assertEqual(pair.live.receipt_count(), before)
            status, pending = pair.live.call('audio', program_id='river', frame_no=2)
            self.assertEqual(status, 202)
            self.assertIn('missing', pending)
            status, body = pair.live.call('accept', **ready['ordinary_packet'])
            self.assertEqual(status, 409)
            self.assertEqual(body['error'], 'LOOP_PENDING')

    def test_cross_loop_receipt_is_rejected(self):
        with LoopPair() as pair:
            ready_a = pair.prepare(loop_id='loop-a')
            pair.install(ready_a['opened']['installation'])
            _, receipt_a = pair.play('loop-a', ready_a['first']['delivery_id'])
            # A second loop on another program using the same fixture.
            pair.live.configure(program_id='other', reader_ids=('c', 'd'),
                                microphone_ids=('mic-c', 'mic-d'))
            pair.live.stock(1, [(1, 2, 3)], program_id='other')
            pair.live.bind('c', program_id='other')
            other_first = pair.live.audio(1, program_id='other', headset_id='H')
            pair.live.bind('d', program_id='other')
            other_second = pair.live.audio(1, program_id='other', headset_id='H')
            status, opened_b = pair.open(
                loop_id='loop-b', program_id='other', headset_id='H', frame_no=2,
                microphone_id='mic-c',
                delivery_ids=[other_first['delivery_id'], other_second['delivery_id']])
            self.assertEqual(status, 200)
            pair.install(opened_b['installation'])
            _, receipt_b = pair.play('loop-b', other_first['delivery_id'])
            # Submitting loop-b's receipt to loop-a is a cross-loop rejection.
            status, body = pair.confirm('loop-a', receipt_b)
            self.assertEqual(status, 409)
            # The genuine receipt still settles loop-a.
            pair.capture('loop-a', ready_a['capture'])
            status, settled = pair.confirm('loop-a', receipt_a)
            self.assertEqual(status, 200)
            self.assertEqual(settled['loop_check']['loop_id'], 'loop-a')

    def test_forged_and_tampered_artifacts_are_refused(self):
        with LoopPair() as pair:
            ready = pair.prepare(loop_id='loop-forge')
            installation = ready['opened']['installation']
            # A self-made installation object with a guessed signature.
            forged = {'payload': dict(installation['payload']),
                      'signature': sign(installation['payload'], 'wrong-secret')}
            status, body = pair.field.call('loop-check/install', installation=forged)
            self.assertEqual(status, 409)
            self.assertEqual(body['error'], 'UNTRUSTED_ARTIFACT')
            # A valid install followed by a receipt with a mismatched playback id.
            pair.install(installation)
            _, receipt = pair.play('loop-forge', ready['first']['delivery_id'])
            tampered = {'payload': {**receipt['payload'], 'playback_id': 999999},
                        'signature': receipt['signature']}
            pair.capture('loop-forge', ready['capture'])
            status, body = pair.confirm('loop-forge', tampered)
            self.assertEqual(status, 409)
            self.assertEqual(body['error'], 'UNTRUSTED_ARTIFACT')

    def test_unknown_loop_and_bad_payloads(self):
        with LoopPair() as pair:
            pair.prepare(loop_id='loop-err')
            status, body = pair.capture('missing-loop',
                                        {'background': [1], 'a': [2], 'b': [3]})
            self.assertEqual(status, 404)
            self.assertEqual(body['error'], 'LOOP_NOT_FOUND')
            status, body = pair.live.call(
                'loop-check/open', loop_id='bad', program_id='river',
                headset_id='H', frame_no=2, microphone_id='mic-a',
                delivery_ids=[1])
            self.assertEqual(status, 400)
            self.assertEqual(body['error'], 'INVALID_REQUEST')
            status, body = pair.field.call('loop-check/play', loop_id='missing-loop',
                                           delivery_id=1)
            self.assertEqual(status, 404)
            self.assertEqual(body['error'], 'LOOP_NOT_FOUND')

    def test_only_one_loop_per_program_and_target_must_be_unreceived(self):
        with LoopPair() as pair:
            ready = pair.prepare(loop_id='loop-once')
            first, second = ready['first'], ready['second']
            status, body = pair.open(
                loop_id='loop-again', program_id='river', headset_id='H',
                frame_no=3, microphone_id='mic-a',
                delivery_ids=[first['delivery_id'], second['delivery_id']])
            self.assertEqual(status, 409)
            self.assertEqual(body['error'], 'LOOP_CONFLICT')
            # Re-opening with the same id and parameters is an idempotent re-issue.
            status, reopened = pair.open(
                loop_id='loop-once', program_id='river', headset_id='H', frame_no=2,
                microphone_id='mic-a',
                delivery_ids=[first['delivery_id'], second['delivery_id']])
            self.assertEqual(status, 200)
            self.assertEqual(reopened['installation'],
                             ready['opened']['installation'])

    def test_candidate_must_be_monitor_deliveries_of_same_headset_and_frame(self):
        with LoopPair() as pair:
            ready = pair.prepare(loop_id='loop-cand')
            first, second = ready['first'], ready['second']
            public = pair.live.audio(1)
            # A public delivery is not a personal monitor candidate.
            status, body = pair.open(
                loop_id='loop-bad-cand', program_id='river', headset_id='H',
                frame_no=2, microphone_id='mic-a',
                delivery_ids=[public['delivery_id'], second['delivery_id']])
            self.assertEqual(status, 409)
            self.assertEqual(body['error'], 'LOOP_CONFLICT')
            # Reusing the same delivery twice fails the two-delivery rule.
            status, body = pair.open(
                loop_id='loop-dup-cand', program_id='river', headset_id='H',
                frame_no=2, microphone_id='mic-a',
                delivery_ids=[first['delivery_id'], first['delivery_id']])
            self.assertEqual(status, 400)

    def test_settlement_survives_production_shutdown_and_restart(self):
        with TemporaryDirectory() as directory:
            accept_db = Path(directory) / 'accept.sqlite3'
            field_db = Path(directory) / 'field.sqlite3'
            with LoopPair(accept_db=accept_db, field_db=field_db) as pair:
                ready = pair.prepare(loop_id='loop-persist')
                pair.install(ready['opened']['installation'])
                _, receipt = pair.play('loop-persist', ready['first']['delivery_id'])
                pair.capture('loop-persist', ready['capture'])
                # Close the production session before the last material arrives.
                pair.live.runtime.close_source()
                status, settled = pair.confirm('loop-persist', receipt)
                self.assertEqual(status, 200)
                self.assertEqual(settled['receipt_order'], 2)
            # Reopen the acceptance service from its database; facts survive.
            with LoopPair(accept_db=accept_db, field_db=field_db) as reopened:
                audio = reopened.live.audio(2)
                self.assertEqual(audio['samples'], [60])
                self.assertEqual(audio['loop_check'],
                                 {'loop_id': 'loop-persist',
                                  'delivery_id': ready['first']['delivery_id']})
                # Re-confirming the same loop re-issues the original formal result.
                status, again = reopened.confirm('loop-persist', receipt)
                self.assertEqual(status, 200)
                self.assertEqual(again['receipt_order'], 2)

    def test_installation_must_originate_from_acceptance_service(self):
        with LoopPair() as pair:
            ready = pair.prepare(loop_id='loop-origin')
            installation = ready['opened']['installation']
            # Drop the signature entirely.
            status, body = pair.field.call(
                'loop-check/install', installation={'payload': installation['payload']})
            self.assertEqual(status, 400)
            # Installing on the acceptance service route is not a site operation.
            status, body = http_call(pair.live.server.server_port,
                                     'loop-check/install', installation=installation)
            self.assertEqual(status, 404)

    def test_frame_one_monitor_deliveries_remain_replayable(self):
        with LoopPair() as pair:
            ready = pair.prepare(loop_id='loop-replay')
            first, second = ready['first'], ready['second']
            pair.install(ready['opened']['installation'])
            _, receipt = pair.play('loop-replay', first['delivery_id'])
            pair.capture('loop-replay', ready['capture'])
            pair.confirm('loop-replay', receipt)
            # Historical deliveries keep their original numbers and PCM.
            self.assertEqual(pair.live.replay(first), first)
            self.assertEqual(pair.live.replay(second), second)


if __name__ == '__main__':
    unittest.main()
