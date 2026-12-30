"""Count decision times separately from coin-time changes for one feed and fee."""


CAPS = (62, 80, 82)


def _group(records):
    clocks = {}
    for row in records:
        t, coin = row['decision'], row['symbol']
        if type(t) is not int or type(coin) is not str or not coin:
            raise ValueError('Invalid decision or coin')
        if type(row['nominated']) is not bool or any(type(row[f'fit{x}']) is not bool for x in CAPS):
            raise ValueError('Expected boolean nomination and fit flags')
        if t not in clocks:
            clocks[t] = dict(symbols=set(), nominee=None, fits={cap: set() for cap in CAPS})
        clock = clocks[t]
        if coin in clock['symbols']:
            raise ValueError('Duplicate coin at a decision')
        clock['symbols'].add(coin)
        if row['nominated']:
            if clock['nominee'] is not None:
                raise ValueError('Multiple nominees at one decision')
            clock['nominee'] = coin
        for cap in CAPS:
            if row[f'fit{cap}']:
                clock['fits'][cap].add(coin)
    if not clocks:
        raise ValueError('No decision clocks')
    universe = next(iter(clocks.values()))['symbols']
    if len(universe) != 7 or any(c['symbols'] != universe for c in clocks.values()):
        raise ValueError('Expected the same seven coins at every decision')
    return clocks


def _compare(clocks, low, high):
    counts = dict(clocks=len(clocks), nominated_clocks=0,
                  added_cases=0, lost_cases=0, gained_clocks=0, lost_clocks=0,
                  multiple_added_clocks=0, gained_and_lost_clocks=0,
                  all_seven_before=0, all_seven_after=0, new_all_seven_clocks=0,
                  blocked_nominee_before=0, blocked_nominee_after=0,
                  nominee_gained_clocks=0, nominee_lost_clocks=0,
                  only_other_gains_clocks=0, blocked_nominee_only_other_clocks=0,
                  blank_gain_clocks=0)
    for clock in clocks.values():
        before, after = clock['fits'][low], clock['fits'][high]
        new, lost = after - before, before - after
        counts['added_cases'] += len(new)
        counts['lost_cases'] += len(lost)
        counts['gained_clocks'] += bool(new)
        counts['lost_clocks'] += bool(lost)
        counts['multiple_added_clocks'] += len(new) > 1
        counts['gained_and_lost_clocks'] += bool(new and lost)
        counts['all_seven_before'] += len(before) == 7
        counts['all_seven_after'] += len(after) == 7
        counts['new_all_seven_clocks'] += len(before) < 7 and len(after) == 7

        nominee = clock['nominee']
        if nominee is None:
            counts['blank_gain_clocks'] += bool(new)
            continue
        counts['nominated_clocks'] += 1
        counts['blocked_nominee_before'] += nominee not in before
        counts['blocked_nominee_after'] += nominee not in after
        counts['nominee_gained_clocks'] += nominee in new
        counts['nominee_lost_clocks'] += nominee in lost
        # A clock with new alternatives does not become a success for a blocked
        # nominee. A blank nomination also stays outside this subgroup.
        if new and nominee not in new:
            counts['only_other_gains_clocks'] += 1
            counts['blocked_nominee_only_other_clocks'] += nominee not in before

    assert counts['gained_clocks'] == (counts['nominee_gained_clocks']
                                       + counts['only_other_gains_clocks']
                                       + counts['blank_gain_clocks'])
    assert counts['blocked_nominee_after'] == (counts['blocked_nominee_before']
                                               - counts['nominee_gained_clocks']
                                               + counts['nominee_lost_clocks'])
    return counts


def summarize(records):
    clocks = _group(records)
    return {f'{low}_to_{high}': _compare(clocks, low, high)
            for low, high in ((62, 80), (62, 82), (80, 82))}


def tests():
    def rows(t, nominee, at62, at80, at82):
        return [dict(decision=t, symbol=s, nominated=s == nominee, fit62=s in at62,
                     fit80=s in at80, fit82=s in at82) for s in 'ABCDEFG']

    sample = (rows(1, 'G', 'ABCDEF', 'ABCDEFG', 'ABCDEFG')
              + rows(2, 'F', 'AC', 'ABCD', 'ABCDF')
              + rows(3, 'A', 'AB', 'BC', 'BCD')
              + rows(4, None, '', 'AE', 'A')
              + rows(5, 'B', 'ABCDEFG', 'ABCDEFG', 'ABCDEFG')
              + rows(6, 'B', 'A', 'ABC', 'ABCDE'))
    original = [r.copy() for r in sample]
    actual = summarize(sample)
    assert sample == original and summarize(sample[::-1]) == actual
    count = 1
    # Hand-counted clocks include simultaneous gains, losses and a blank signal.
    for key, cases, nominee, all_seven in (
        ('62_to_80', (8, 1, 5, 1, 3, 1), (3, 2, 2, 1, 2, 1, 1), (1, 2, 1)),
        ('62_to_82', (11, 1, 5, 1, 3, 1), (3, 1, 3, 1, 1, 0, 1), (1, 2, 1)),
        ('80_to_82', (4, 1, 3, 1, 1, 0), (2, 1, 1, 0, 2, 1, 0), (2, 2, 0)),
    ):
        x = actual[key]
        assert (x['clocks'], x['nominated_clocks']) == (6, 5)
        assert (x['added_cases'], x['lost_cases'], x['gained_clocks'], x['lost_clocks'],
                x['multiple_added_clocks'], x['gained_and_lost_clocks']) == cases
        assert (x['blocked_nominee_before'], x['blocked_nominee_after'], x['nominee_gained_clocks'],
                x['nominee_lost_clocks'], x['only_other_gains_clocks'],
                x['blocked_nominee_only_other_clocks'], x['blank_gain_clocks']) == nominee
        assert (x['all_seven_before'], x['all_seven_after'], x['new_all_seven_clocks']) == all_seven
        count += 4
    all_at_once = summarize(rows(1, None, '', '', 'ABCDEFG'))['62_to_82']
    assert (all_at_once['added_cases'], all_at_once['gained_clocks'],
            all_at_once['nominee_gained_clocks'], all_at_once['blank_gain_clocks']) == (7, 1, 0, 1)
    count += 1
    for invalid in (sample + [sample[0]], [dict(sample[0], nominated=True)] + sample[1:],
                    sample[:-1], sample[:-1] + [dict(sample[-1], symbol='H')],
                    [dict(sample[0], fit62=1)] + sample[1:], []):
        try:
            summarize(invalid)
        except ValueError:
            count += 1
        else:
            raise AssertionError('Invalid calendar accepted')
    return count
