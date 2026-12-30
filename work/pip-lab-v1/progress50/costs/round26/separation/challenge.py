"""Synthetic adapter challenge. The caller supplies adapt and a fresh sample factory."""
from datetime import datetime, timezone


def challenge(adapt, sample):
    checked = set()
    errors = []

    def utc(second):
        return datetime.fromtimestamp(second, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

    def fixture():
        packet = sample()
        buy, sale, refund = packet['events']
        assert packet['synthetic'] is True and packet['role'] == 'timed'
        assert buy['principal'] == 500_000 and sale['at'] == buy['at'] + packet['rule']['hold_seconds']
        assert refund['at'] == sale['at'] <= packet['as_of']
        buy['units'] = sale['units'] = 123_457
        buy['fees'] = dict(network=7, priority=11, setup=13, other=17)
        sale['fees'] = dict(network=19, priority=23, setup=0, other=29)
        buy['rent'] = refund['amount'] = 1_009
        sale['minimum'] = 531_017
        return packet

    # Independent cash control, all quantities in micro-USDC.
    # 8,000,000 - 500,000 - 48 - 1,009 = 7,498,943
    # 7,498,943 + 531,017 - 71 = 8,029,889 before reimbursement
    # 8,029,889 + 1,009 = 8,030,898 after reimbursement
    def verify(label, packet, status='held', *, required=False, cash=None, reserve=None):
        assert label not in checked
        checked.add(label)
        buy = packet['events'][0]
        target = dict(status=status, signal=utc(packet['signal']['at']), entry=utc(buy['at']),
                      exit=utc(packet['events'][1]['at']) if status == 'closed' else None,
                      stop_at=utc(packet['stop_at']) if packet['stop_at'] is not None else None,
                      before=8_000_000, after_entry=7_498_943, after=cash)
        try:
            output = adapt(packet)
        except ValueError as exc:
            if required or status != 'held':
                errors.append((label, 'unexpected refusal', str(exc)))
            return
        try:
            assert output['synthetic'] is True and output['live_authority'] is False
            assert type(output['verified_trades']) is int and output['verified_trades'] == 0
            assert output['status'] == status, ('status', output['status'], status)
            for key, amount in (('cash', cash), ('reserved', reserve)):
                if amount is not None:
                    assert type(output[key]) is int and output[key] == amount, (key, output[key], amount)
            if status == 'held':
                assert output['case'] is None, 'held case exposed'
            else:
                case = output['case']['rows'][0]
                for key, value in target.items():
                    assert case[key] == value and type(case[key]) is type(value), (key, case[key], value)
        except (AssertionError, KeyError, TypeError) as exc:
            errors.append((label, str(exc)))

    def shift_sale(packet, at):
        packet['events'][1]['at'] = packet['events'][2]['at'] = at
        packet['as_of'] = max(packet['as_of'], at)
        return packet

    def stop(seconds=3_601):
        packet = fixture()
        packet['role'] = 'stop'
        packet['stop_at'] = packet['events'][0]['at'] + seconds
        return shift_sale(packet, packet['stop_at'])

    verify('timed sale and immediate rent return', fixture(), 'closed', cash=8_030_898, reserve=0)
    verify('exact earlier stop controls sale', stop(), 'closed', cash=8_030_898, reserve=0)
    p = fixture()
    p['events'][1]['minimum'] += 1
    verify('one micro-USDC affects proceeds', p, 'closed', cash=8_030_899, reserve=0)

    p = fixture()
    buy, sale, refund = p['events']
    p['role'] = 'missing'
    p['events'] = [buy, dict(id=sale['id'], kind='missing', at=sale['at'], asset=buy['asset'])]
    verify('missing sale leaves unspent reserve and debit', p, 'open', cash=7_498_943, reserve=1_009)
    p = fixture()
    p['events'].pop()
    verify('unpaid rent retains post-sale cash only', p, required=True, cash=8_029_889, reserve=1_009)
    p = fixture()
    p['events'][2]['at'] += 1
    p['as_of'] = p['events'][2]['at']
    verify('late rent cannot authorize a closed case', p)

    p = fixture()
    p['role'] = 'indicative'
    verify('indicative minimum at the due instant', p)
    for delta in (-1, 1):
        p = fixture()
        verify(f'timed sale offset {delta}', shift_sale(p, p['events'][1]['at'] + delta))
        p = stop()
        verify(f'stop offset {delta}', shift_sale(p, p['stop_at'] + delta))
    p = fixture()
    p['as_of'] = p['events'][1]['at'] - 1
    verify('sale after observation horizon', p)
    p = fixture()
    p['stop_at'] = p['events'][0]['at'] + 3_601
    verify('ordinary sale cannot replace earlier stop', p)
    p = fixture()
    p['role'] = 'stop'
    verify('stop role without stop evidence', p)
    verify('stop simultaneous with purchase', stop(0))
    p = stop()
    p['role'] = 'timed'
    verify('early stop labelled as timed sale', p)

    for delta in (-1, 1):
        p = fixture()
        p['events'][1]['units'] += delta
        verify(f'raw unit mismatch {delta}', p)
    for name in ('signal', 'sale'):
        p = fixture()
        target = p['signal'] if name == 'signal' else p['events'][1]
        target['asset'] = 'BTC' if target['asset'] != 'BTC' else 'ETH'
        verify(name + ' asset mismatch', p)
    p = fixture()
    p['signal']['at'] = p['events'][0]['at']
    verify('signal must precede purchase', p)
    p = fixture()
    p['signal']['at'] = int(datetime.fromisoformat(p['rule']['start']).timestamp()) - 1
    verify('signal before frozen start', p)
    p = fixture()
    p['signal']['rule'] = '0' * 64
    verify('signal points to unrelated rule', p)
    p = fixture()
    p['rule']['costs'] += '-altered'
    verify('stale rule digest after costs change', p)

    assert not errors, errors
    return len(checked)
