"""Synthetic time in hours and invented signed cents only. No historical inputs."""
import json
import sys

assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert sys.version_info[:2] == (3, 12)


def trace(picks, fixtures, start=0, until=72, end=1200):
    """One invented feed, independent pending pairs per symbol, sale-hour events deferred."""
    pending, events, settled = {}, [], []
    decisions, attempts = {}, []
    for d in range(start, until+1, 6):
        # Delivery is strict: even a stop labeled d cannot have affected the review at d.
        for stamp, name, amounts in sorted(events, key=lambda e: e[0]):
            if stamp < d:
                pending.pop(name)
                if amounts is not None:
                    settled.append((stamp, name, amounts))
        events = [event for event in events if event[0] >= d]
        sym = picks.get(d)
        visible = [(t, pair) for t, s, pair in settled if s == sym and d-672 <= t < d]
        accept = bool(visible) and all(sum(pair[j] for _, pair in visible) > 0 for j in (0, 1))
        decisions[d] = (accept, tuple(t for t, _ in visible))
        if not sym or sym in pending or d+25 >= end:
            continue
        # Only now can the original nomination start a new observation.
        attempts.append(d)
        arms = fixtures[d]
        if len(arms) != 2 or any(a is None for a in arms):
            raise ValueError('unresolved appointment')
        if 'close' in arms:
            continue
        pending[sym] = d
        if 'open' in arms:
            events.append((d+1, sym, None))
            continue
        assert all(d+1 <= sale <= d+25 for sale, _ in arms)
        events.append((max(pair[0] for pair in arms), sym, tuple(pair[1] for pair in arms)))
    return decisions, attempts


def run():
    tests = []
    def verify(label, condition):
        if not condition:
            raise AssertionError(label)
        tests.append(label)

    old = ((25, 2), (25, 1))
    loss = ((36, -3), (36, -3))
    gain = ((55, 3), (55, 2))
    picks = {d:'A' for d in (0, 30, 36, 42)}
    path, attempts = trace(picks, {0:old, 30:loss, 42:((67, 1), (67, 1))}, until=42)
    other, other_attempts = trace(picks, {0:old, 30:gain}, until=42)
    verify('empty history still starts an observation', path[0] == (False, ()) and attempts[0] == 0)
    verify('first prior pair can qualify immediately', path[30] == (True, (25,)))
    verify('stop at review remains private', path[36] == (True, (25,)))
    verify('pending blocks only a second observation', 36 not in attempts and path[36][0])
    verify('unseen future invariant through hour 36',
           all(path[d] == other[d] for d in range(0, 37, 6)) and attempts[:2] == other_attempts == [0, 30])
    verify('inclusive upper bound wrongly flips decision',
           path[36][0] and not all(old[j][1]+loss[j][1] > 0 for j in (0, 1)))
    verify('later review finally sees stop', path[42] == (False, (25, 36)) and other[42][0])
    verify('observation resumes after sale', attempts == [0, 30, 42])
    split, _ = trace({0:'A', 6:'A', 12:'A'}, {0:((5, -1), (6, -1)), 12:('close', 'close')}, until=12)
    verify('wait for later arm', split[6][1] == () and split[12][1] == (6,))
    floor, _ = trace({0:'A', 678:'A'}, {0:((5, -1), (6, -1)), 678:('close', 'close')}, until=678)
    verify('lower boundary by last sale, not nomination', floor[678][1] == (6,))
    gone, _ = trace({0:'A', 678:'A'}, {0:((5, -1), (5, -1)), 678:('close', 'close')}, until=678)
    verify('one hour too old', gone[678][1] == ())
    cut, visits = trace({24:'A', 30:'A', 702:'A'},
                        {24:((49, 2), (49, 1)), 702:('close', 'close')}, until=702)
    verify('do not reconstruct appointments from moving cutoff', visits == [24, 702] and cut[702][1] == (49,))
    reset, visits = trace({-6:'A', 18:'A'}, {18:('close', 'close')}, start=0, until=18)
    verify('reset excludes prestart attempts even if settling later', visits == [18] and reset[18][1] == ())
    refused, visits = trace({0:'A', 6:'A', 12:'A'},
                            {0:('close', (25, 4)), 6:((31, 2), 'open'), 12:old}, until=12)
    verify('either fee refusal cancels both', visits == [0, 6, 12] and refused[12][1] == ())
    cross, visits = trace({0:'A', 6:'B', 30:'B'},
                          {0:old, 6:((31, 2), (31, 2))}, until=30)
    verify('different assets can overlap without sharing results', visits == [0, 6] and cross[30][1] == ())
    ties, _ = trace({0:'A', 30:'A'}, {0:((25, 2), (25, 0)), 30:('close', 'close')}, until=30)
    verify('one fee ties', ties[30] == (False, (25,)))
    _, visits = trace({0:'A'}, {}, until=0, end=25)
    verify('exclusive horizon excludes whole appointment', visits == [])
    try:
        trace({0:'A'}, {0:(None, (25, 1))}, until=0)
    except ValueError:
        verify('missing is not a refusal or a zero return', True)
    else:
        raise AssertionError('missing arm accepted')
    return tests


if __name__ == '__main__':
    checks = run()
    print(json.dumps({'passed':len(checks), 'synthetic_only':True, 'checks':checks}, indent=2))
