import json
import sys
from pathlib import Path

from tests.support import LiveFixture, submission


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def main() -> int:
    sample = Path(__file__).resolve().parent / 'samples' / 'shift.json'
    shift = json.loads(sample.read_text(encoding='utf-8'))
    program_id = shift['program']['program_id']
    headset_id = shift['headset_id']
    with LiveFixture() as live:
        require(live.ok('program', **shift['program']) == shift['program'], 'program changed on publication')
        receipts = {}
        for frame in shift['frames']:
            sealed = live.ok('seal', program_id=program_id, **frame)
            receipt = live.accept(sealed)
            require(receipt['frame_no'] == frame['frame_no'] and receipt['program_id'] == program_id,
                    'point of receipt returned a different frame')
            receipts[frame['frame_no']] = receipt['receipt_order']

        live.runtime.close_source()
        status, rejected = live.call('seal', **submission(99, [(0, 0, 0)], program_id))
        require(status == 503 and rejected.get('error') == 'SOURCE_OFFLINE' and 'packet' not in rejected,
                'production is still available')

        public = {number: live.audio(number, program_id) for number in receipts}
        require(live.bind('a', program_id, headset_id)['reader_id'] == 'a', 'binding a failed')
        monitor_a = {number: live.audio(number, program_id, headset_id) for number in receipts}
        require(live.bind('b', program_id, headset_id)['reader_id'] == 'b', 'binding b failed')
        monitor_b = live.audio(1, program_id, headset_id)
        previous = live.replay(monitor_a[1])

        issued = []
        for number in receipts:
            listener = public[number]
            reader = monitor_a[number]
            issued.extend((listener, reader))
            require(listener['channel'] == {'kind': 'public'}, 'incorrect public channel')
            require(reader['channel'] == {'kind': 'monitor', 'reader_id': 'a',
                                          'microphone_id': 'mic-a', 'headset_id': headset_id},
                    'incorrect channel for reader a')
            for item in (listener, reader):
                provenance = item['provenance']
                require(provenance['program_id'] == program_id and provenance['frame_no'] == number
                        and item['receipt_order'] == receipts[number], 'incorrect receipt provenance')
            require(reader['provenance'] == listener['provenance'], 'channels disagree on frame provenance')

        require(monitor_b['channel'] == {'kind': 'monitor', 'reader_id': 'b',
                                         'microphone_id': 'mic-b', 'headset_id': headset_id},
                'incorrect channel after rebind')
        require(monitor_b['provenance'] == public[1]['provenance']
                and monitor_b['receipt_order'] == receipts[1], 'rebind changed the frame')
        issued.append(monitor_b)
        require(len({item['delivery_id'] for item in issued}) == len(issued), 'delivery id reused')
        require(previous == monitor_a[1], 'replay changed the first delivery')

    expected = {'public': {'1': [127], '2': [127]}, 'monitor_a': {'1': [110], '2': [100]}}
    actual = {
        'public': {str(number): item['samples'] for number, item in public.items()},
        'monitor_a': {str(number): item['samples'] for number, item in monitor_a.items()},
    }
    downstream_expected = {
        'monitor_b': [127],
        'replay': {'samples': [110], 'frame_no': 1, 'reader_id': 'a'},
    }
    downstream_actual = {
        'monitor_b': monitor_b['samples'],
        'replay': {'samples': previous['samples'], 'frame_no': previous['provenance']['frame_no'],
                   'reader_id': previous['channel']['reader_id']},
    }
    require(actual['public'] == expected['public'], f"public PCM mismatch: {actual['public']}")
    if actual['monitor_a'] != expected['monitor_a'] or downstream_actual != downstream_expected:
        print('RETURN_PCM_MISMATCH ' + json.dumps({
            'expected': expected,
            'actual': actual,
            'downstream_expected': downstream_expected,
            'downstream_actual': downstream_actual,
        }, sort_keys=True), file=sys.stderr)
        return 1
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': 'V6.indistinguishable_public',
        'input': shift,
        'expected': expected,
        'actual': actual,
        'downstream_expected': downstream_expected,
        'downstream_actual': downstream_actual,
        'code_paths': ['production/mix.py', 'production/seal.py', 'production/source.py',
                       'receipt/accept.py', 'receipt/catalog.py', 'headset/lookup.py',
                       'delivery/take.py', 'delivery/monitor.py', 'delivery/replay.py'],
        'oracle': 'Hand sums: 80+70+30 and 70+70+30 both clip to 127. '
                  'a hears 80+30 and 70+30. b hears 80+70 clipped to 127. '
                  'Replay retains the first a delivery for frame 1.',
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
