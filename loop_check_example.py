"""Prepare the two historical deliveries for the loop-check example."""

import json

from tests.support import LiveFixture, submission


def prepare(live):
    live.configure()
    live.stock(1, [(80, 70, 30)])
    live.bind('a')
    first = live.audio(1, headset_id='H')
    live.bind('b')
    second = live.audio(1, headset_id='H')
    capture = submission(2, [(40, 120, 10)])
    ordinary_packet = live.ok('seal', **capture)
    return first, second, capture, ordinary_packet


def main():
    with LiveFixture() as live:
        first, second, capture, ordinary_packet = prepare(live)
        live.runtime.close_source()
        status, pending = live.call('audio', program_id='river', frame_no=2)
        actual = {
            'candidate_pcm': [first['samples'], second['samples']],
            'candidate_ids': [first['delivery_id'], second['delivery_id']],
            'target_before_accept': [status, pending.get('error')],
            'target_tracks': capture['tracks'],
        }
        accepted = live.accept(ordinary_packet)
        audio = live.audio(2)
        actual['ordinary_public_pcm'] = audio['samples']
        actual['ordinary_receipt_order'] = audio['receipt_order']
        if (actual['candidate_pcm'] != [[110], [127]]
                or actual['target_before_accept'] != [404, 'FRAME_NOT_RECEIVED']
                or actual['ordinary_public_pcm'] != [127]
                or actual['ordinary_receipt_order'] != accepted['receipt_order']
                or live.replay(first) != first):
            raise RuntimeError(f'unexpected ordinary delivery in loop-check example: {actual}')
        print(json.dumps(actual, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
