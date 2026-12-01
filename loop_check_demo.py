"""End-to-end loop-check demonstration across two independent loopback services.

The point-of-receipt service and the site service use separate SQLite databases
and communicate only through signed HTTP artifacts, exactly as described in
LOOP_CHECK.md. Run with:

    python3 -B loop_check_demo.py
"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.loop_support import LoopPair


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def main() -> int:
    with TemporaryDirectory() as directory:
        accept_db = Path(directory) / 'acceptance.sqlite3'
        field_db = Path(directory) / 'field.sqlite3'
        with LoopPair(accept_db=accept_db, field_db=field_db) as pair:
            live, field = pair.live, pair.field

            # Historical frame: H is bound to reader 甲 then 乙, yielding 110 and 127.
            ready = pair.prepare(loop_id='river-loop')
            delivery_110, delivery_127 = ready['first'], ready['second']
            require(delivery_110['samples'] == [110]
                    and delivery_127['samples'] == [127],
                    'historical monitor deliveries differ from the worked example')

            report = {
                'candidate_deliveries': {
                    delivery_110['delivery_id']: delivery_110['samples'],
                    delivery_127['delivery_id']: delivery_127['samples'],
                },
                'policy': ready['opened']['policy'],
            }

            # While pending, ordinary entrances refuse the target frame.
            status, pending = live.call('audio', program_id='river', frame_no=2)
            require(status == 202 and pending['missing'] == ['capture', 'receipt'],
                    'pending /audio must return 202 with both missing items')
            status, rejected = live.call('accept', **ready['ordinary_packet'])
            require(status == 409 and rejected['error'] == 'LOOP_PENDING',
                    'ordinary /accept on a pending target must return 409')

            # The site installs the signed object and performs one real playback.
            require(field.ok('loop-check/install',
                             installation=ready['opened']['installation'])
                    == {'loop_id': 'river-loop'}, 'installation failed')
            status, receipt = field.call('loop-check/play', loop_id='river-loop',
                                         delivery_id=delivery_110['delivery_id'])
            require(status == 200, 'first playback failed')
            playback_id = receipt['payload']['playback_id']
            require(receipt['payload']['samples'] == [110], 'site played the wrong PCM')

            # A dropped response followed by a re-issue returns the same playback.
            status, replayed = field.call('loop-check/play', loop_id='river-loop',
                                          delivery_id=delivery_110['delivery_id'])
            require(replayed['payload']['playback_id'] == playback_id,
                    're-issuing a playback must not create a second audible output')
            # Switching choice after the first audible output is rejected.
            status, switched = field.call('loop-check/play', loop_id='river-loop',
                                          delivery_id=delivery_127['delivery_id'])
            require(status == 409 and switched['error'] == 'LOOP_CONFLICT',
                    'site_first must keep the first actual playback')

            # Materials may arrive in either order; here capture leads.
            status, body = pair.capture('river-loop', ready['capture'])
            require(status == 202 and body['missing'] == ['receipt'],
                    'capture alone must stay pending for the receipt')
            status, settled = pair.confirm('river-loop', receipt)
            require(status == 200, 'settlement failed once both materials arrived')
            report['settlement'] = settled

            # Dry voice 120 - 110 = 10, then public 40 + 10 + 10 = 60.
            public = live.audio(2)
            live.bind('a')
            monitor_a = live.audio(2, headset_id='H')
            live.bind('b')
            monitor_b = live.audio(2, headset_id='H')
            require(public['samples'] == [60], 'public PCM after feedback removal is wrong')
            require(monitor_a['samples'] == [50] and monitor_b['samples'] == [50],
                    'monitor PCM after feedback removal is wrong')
            for delivery in (public, monitor_a, monitor_b):
                require(delivery['loop_check'] ==
                        {'loop_id': 'river-loop',
                         'delivery_id': delivery_110['delivery_id']},
                        'deliveries must carry the loop-check reference')
                require(delivery['receipt_order'] == settled['receipt_order'],
                        'the target frame must occupy one receipt slot')
            report['formal_takes'] = {
                'public': {'samples': public['samples'],
                           'receipt_order': public['receipt_order'],
                           'loop_check': public['loop_check']},
                'monitor_a': {'samples': monitor_a['samples'],
                              'receipt_order': monitor_a['receipt_order'],
                              'loop_check': monitor_a['loop_check']},
                'monitor_b': {'samples': monitor_b['samples'],
                              'receipt_order': monitor_b['receipt_order'],
                              'loop_check': monitor_b['loop_check']},
            }

            # Replay keeps the original delivery and the loop-check reference.
            replayed_delivery = live.replay(public)
            require(replayed_delivery['samples'] == [60]
                    and replayed_delivery['loop_check'] == public['loop_check'],
                    'replay must retain the original delivery')
            # The frame-1 monitor deliveries remain available under their old ids.
            require(live.replay(delivery_110) == delivery_110
                    and live.replay(delivery_127) == delivery_127,
                    'historical deliveries must remain replayable')

            # Idempotent re-confirmation returns the same formal result.
            status, again = pair.confirm('river-loop', receipt)
            require(status == 200 and again == settled,
                    're-confirmation must return the original formal result')

        print('LOOP_CHECK_SCENARIO ' + json.dumps(report, ensure_ascii=False,
                                                  sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
