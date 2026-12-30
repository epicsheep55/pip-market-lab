"""Offline adversarial controls. The caller supplies synthetic bytes and a reader only."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json


def _encode(value):
    return (json.dumps(value, ensure_ascii=True, indent=1, sort_keys=True,
                       allow_nan=False) + '\n').encode('ascii')


def _rebuild(data):
    """Mirror all duplicated rows, requests and applicable stops before rejection tests."""
    detail = data['Detail.json']
    cycles = data['Observations.json']['cycles']
    previous = sha256(_encode(data['Research.json'])).hexdigest()
    # Change the synthetic appointment in both copies. Never copy a later attempt
    # into a cut. Keep the round and original-cut chains separate.
    prior_cut = previous
    for pin in detail.get('cuts', []):
        p = pin['position']
        cut = data[f'Cut{p:02d}.json']
        cycle = cycles[p - 1]
        cut['previous'] = prior_cut
        for key in ('assigned_slots', 'enrolled_us', 'enrolled_ns', 'screen_us', 'screen_ns'):
            cut[key] = cycle[key]
        snapshot, = cut['original']
        row, = cycle['rows']
        dx = detail['diagnostics'][p - 1]
        for key in snapshot['original']:
            if key != 'attempt':
                snapshot['original'][key] = row[key]
        for key in snapshot['inputs']:
            snapshot['inputs'][key] = dx[key]
        prior_cut = sha256(_encode(cut)).hexdigest()
        pin['digest'] = prior_cut
    for n in range(1, 4):
        end = 4 * n
        stop = detail['halt']
        block = data[f'Round{n}.json']
        block.update(previous=previous, cycles=cycles[end - 4:end],
                     requests=[r for r in detail['requests'] if end - 4 < r['position'] <= end],
                     halt=stop if stop and stop['position'] <= end else None)
        previous = sha256(_encode(block)).hexdigest()
    detail['terminal'] = previous
    return {name: _encode(value) for name, value in data.items()}


def _trial(data, p=12):
    detail = data['Detail.json']
    cycle = data['Observations.json']['cycles'][p - 1]
    price, entry, sale = [r for r in detail['requests'] if r['position'] == p]
    return (cycle, cycle['rows'][0], _lock(data, p),
            detail['diagnostics'][p - 1], detail['details'][p - 1], price, entry, sale)


def _lock(data, p):
    cycle = data['Observations.json']['cycles'][p - 1]
    # First.txt used the same fields on screens.
    return cycle if 'assigned_slots' in cycle else data['Detail.json']['screens'][p - 1]


def _status(detail, req, new):
    # Preserve per-kind totals even when testing a transport failure.
    kind = req['kind']
    statuses = detail['statuses']
    statuses[kind + '_200'] -= 1
    if new is not None:
        label = kind + '_' + str(new)
        statuses[label] = statuses.get(label, 0) + 1
    req['status'] = new


def _variants(source):
    def amend(index, **fields):
        data = deepcopy(source)
        _trial(data)[index].update(fields)
        return data

    # Only the last original is changed. No downstream ordinal gap can cause rejection.
    yield 'identity', 'same_pool', amend(1, coin=1, pool=1)
    yield 'identity', 'fresh_pool', amend(1, coin=1)
    yield 'identity', 'omitted_coin', amend(1, coin=None)
    yield 'identity', 'unidentified_pool', amend(1, pool=None)
    yield 'identity', 'unannounced_slot', amend(6, slot=2)
    yield 'identity', 'wrong_reverse_slot', amend(7, slot=2)
    yield 'identity', 'wrong_detail_slot', amend(4, slot=2)
    yield 'identity', 'wrong_diagnostic_slot', amend(3, slot=2)

    for value in (False, None, 1):
        yield 'nomination', f'preflight_{value}', amend(1, preflight=value)
    for value in ([], [True], [1, 1], [2]):
        yield 'nomination', f'assigned_slots_{value}', amend(2, assigned_slots=value)
        yield 'price', f'price_scope_{value}', amend(5, slots=value)
        yield 'price', f'recipients_{value}', amend(5, recipient_slots=value)
    yield 'nomination', 'held', amend(3, reason='common_preflight')
    yield 'nomination', 'refilled', amend(3, reason='repeat')
    yield 'nomination', 'counterfactual', amend(3, target_10=600000)
    yield 'nomination', 'reference', amend(3, target_8=750000)
    yield 'price', 'price_bound_to_slot', amend(5, slot=1)
    yield 'price', 'rate_after_cancellation', amend(5, status=None)

    cycle, row, screen, diag, info, price, entry, sale = _trial(source)
    for axis in ('us', 'ns'):
        enrollment = 'enrolled_' + axis
        accepted = 'entry_ok_' + axis
        receipt = info['measures']['entry']['receipt_' + axis]
        yield 'sequence', 'late_nomination_' + axis, amend(2, **{enrollment: entry[axis] + 1})
        yield 'sequence', 'nomination_before_rate_' + axis, amend(2, **{enrollment: price[axis] - 1})
        yield 'sequence', 'unclocked_nomination_' + axis, amend(2, **{enrollment: None})
        yield 'sequence', 'lot_before_receipt_' + axis, amend(4, **{accepted: receipt - 1})
        yield 'sequence', 'late_lot_' + axis, amend(4, **{accepted: sale[axis] + 1})
        yield 'sequence', 'unclocked_lot_' + axis, amend(4, **{accepted: None})
        for i, req in enumerate((price, entry, sale), start=5):
            if 'send_' + axis in req:
                for delay in (-1, 20_000 if axis == 'us' else 20_000_000):
                    early = amend(i, **{'send_' + axis: req[axis] + delay})
                    if axis == 'us' and 'send_wall_ns' in req:
                        _trial(early)[i]['send_wall_ns'] = (req[axis] + delay) * 1000
                    yield 'sequence', f'send_{i}_{axis}_{delay}', early
    for i, req in enumerate((price, entry, sale), start=5):
        if 'send_wall_ns' in req:
            for shift in (-1, 1000):
                data = amend(i, send_wall_ns=req['send_us'] * 1000 + shift)
                yield 'sequence', f'wall_send_{i}_{shift}', data
    for invalid in (True, 1, 3):
        yield 'sequence', f'prepared_{invalid}', amend(4, prepared_starts=invalid)

    for index, leg in ((6, 'entry'), (7, 'sale')):
        yield 'route', 'alternate_' + leg, amend(index, method='build', bps=75)
        yield 'route', 'nonstandard_bps_' + leg, amend(index, bps=75)
        yield 'route', 'alternate_size_' + leg, amend(index, amount=750000)
        data = deepcopy(source)
        d = data['Detail.json']
        repeated = deepcopy(_trial(data)[index])
        d['requests'].insert(-1 if leg == 'entry' else len(d['requests']), repeated)
        d['counts'][leg] += 1
        d['statuses'][leg + '_200'] += 1
        d['details'][-1]['dispatches'] += 1
        yield 'route', 'retry_' + leg, data
        for value in (True, '200', 200.0, 99, 600, None):
            yield 'status', leg + '_' + repr(value), amend(index, status=value)
    for index, name in ((5, 'price'), (6, 'entry'), (7, 'sale')):
        for value in (429, 503, None):
            data = deepcopy(source)
            _status(data['Detail.json'], _trial(data, 2)[index], value)
            yield 'status', name + '_complete_despite_' + str(value), data

    data = deepcopy(source)
    _, original, _, _, detail, _, buy, reverse = _trial(data)
    for obj in (original['attempt'], buy, reverse):
        obj.update(method='build', bps=75)
    if 'method' in _trial(data)[3]:
        _trial(data)[3].update(method='build', bps=75)
    yield 'route', 'coherent_alternate', data

    for size, reference in ((400000, 500000), (800000, 1000000), (750000, 750000)):
        data = deepcopy(source)
        _, original, _, dx, detail, _, buy, _ = _trial(data)
        dx.update(target_8=size, target_10=reference)
        for obj in (original, original['attempt'], detail['measures']['entry'], buy):
            obj['amount'] = size
        if 'amounts' in detail:
            detail['amounts']['entry'][0] = size
        yield 'route', 'coherent_size_' + str(size), data

    for label, amount in (('nominal', info['measures']['entry']['nominal']),
                          ('short', info['entry_minimum'] - 1),
                          ('over', info['entry_minimum'] + 1)):
        data = amend(7, amount=amount)
        _trial(data)[4]['measures']['sale']['amount'] = amount
        if 'amounts' in _trial(data)[4]:
            _trial(data)[4]['amounts']['sale'][0] = amount
        yield 'lot', 'coherent_sale_' + label, data
    yield 'lot', 'missing_acceptance', amend(4, entry_minimum=None)
    yield 'lot', 'disagreeing_acceptance', amend(4, entry_minimum=info['entry_minimum'] + 1)

    data = deepcopy(source)
    data['Detail.json']['halt'] = {'position': 2, 'reason': 'guard_closed'}
    yield 'stop', 'requests_after_stop', data
    data = deepcopy(source)
    data['Detail.json']['authorization'] = True
    yield 'nomination', 'authorized', data


def _partial(source, sends, p=12):
    """Keep the appointment and all actual starts for a non-pair."""
    data = deepcopy(source)
    d = data['Detail.json']
    _, row, _, _, detail, _, entry, sale = _trial(data, p)
    for req in (entry, sale)[sends:]:
        d['requests'].remove(req)
        d['counts'][req['kind']] -= 1
        d['statuses'][req['kind'] + '_200'] -= 1
    if 'amounts' in detail:
        observed = detail['amounts']
        detail.update(amounts={'entry': observed['entry']} if sends == 2 else {},
                      fresh_all=False, sale_bps=None, entry_bps=74 if sends == 2 else None)
    else:
        for key in ('sale_bps', 'entry_bps'):
            detail.pop(key)
    if sends < 2:
        for key in ('entry_minimum', 'entry_ok_us', 'entry_ok_ns'):
            detail.pop(key)
    detail.update(measures=None, dispatches=sends)
    if 'prepared_starts' in detail:
        detail['prepared_starts'] = sends
    event, reason = [('invalid', 'reader_error'), ('entry_refused', 'entry_impact'),
                     ('sale_refused', 'exit_wrong_pool')][sends]
    row['attempt'] = dict(method='order', bps=74, amount=600000, event=event, reason=reason)
    return data


def _cancelled_price(source, p=12):
    data = _partial(source, 0, p)
    detail = data['Detail.json']
    price = next(r for r in detail['requests'] if r['position'] == p)
    _status(detail, price, None)
    _lock(data, p)['assigned_slots'] = []
    diagnostic = detail['diagnostics'][p - 1]
    diagnostic['reason'] = 'rate_missing'
    if 'method' in diagnostic:
        diagnostic.update(method=None, bps=None)
    diagnostic['flags'].update(rate=False, tape_checked=False)
    detail['details'][p - 1] = dict(position=p, slot=1, measures=None, dispatches=0)
    row = data['Observations.json']['cycles'][p - 1]['rows'][0]
    row.update(preflight=False, attempt=None)
    return data


def _failure_variants(source):
    for sends in (0, 1, 2):
        data = _partial(source, sends)
        _lock(data, 12)['assigned_slots'] = []
        yield 'nomination', f'dropped_after_{sends}', data

    data = _partial(source, 1, 1)
    _trial(data)[1]['coin'] = 1
    yield 'identity', 'reused_refusal_with_fresh_pool', data
    data = _cancelled_price(source, 1)
    _trial(data)[1]['coin'] = 1
    yield 'identity', 'reused_hold_with_fresh_pool', data
    data = _cancelled_price(source)
    data['Detail.json']['requests'][-1]['recipient_slots'] = [2]
    yield 'price', 'cancelled_wrong_recipient', data
    data = _cancelled_price(source)
    data['Detail.json']['requests'][-1]['status'] = 'opaque-synthetic-marker'
    yield 'status', 'cancelled_unknown_label', data
    # Identical counts and final status histogram. Only the attribution changes.
    for index, sends in enumerate((0, 1, 2)):
        data = _partial(source, sends) if sends else _cancelled_price(source)
        d = data['Detail.json']
        if sends:
            data['Observations.json']['cycles'][-1]['rows'][0]['attempt'].update(
                event='timeout', reason='timeout')
            _status(d, d['requests'][-1], None)
        earlier, later = d['requests'][index], d['requests'][-1]
        if earlier['kind'] != later['kind']:
            raise AssertionError('synthetic_request_kind')
        earlier['status'], later['status'] = later['status'], earlier['status']
        yield 'status', 'relocated_cancellation_' + str(index), data
    data = _partial(source, 2)
    _trial(data)[1]['attempt'].update(event='entry_refused', reason='entry_impact')
    yield 'sequence', 'sale_after_entry_refusal', data

    data = _partial(source, 2)
    _trial(data)[7]['amount'] += 1
    yield 'lot', 'failed_sale_debit', data
    data = _partial(source, 2)
    _trial(data)[7].update(method='build', bps=75)
    yield 'route', 'alternate_after_entry', data
    data = _partial(source, 1)
    data['Detail.json']['requests'][-1]['amount'] += 1
    yield 'route', 'failed_entry_debit', data
    data = _partial(source, 2)
    del _trial(data)[4]['entry_minimum']
    yield 'lot', 'failed_sale_missing_lot', data
    for axis in ('us', 'ns'):
        data = _partial(source, 2)
        _trial(data)[4]['entry_ok_' + axis] = _trial(data)[7][axis] + 1
        yield 'sequence', 'failed_sale_after_late_lot_' + axis, data

    for sends in (1, 2):
        data = _partial(source, sends, p=2)
        d = data['Detail.json']
        failed = [r for r in d['requests'] if r['position'] == 2][-1]
        _status(d, failed, 429)
        data['Observations.json']['cycles'][1]['rows'][0]['attempt'].update(
            event='invalid', reason='reader_error')
        yield 'stop', 'continued_after_block_' + str(sends), data


def _first_failures(source):
    """Every variant passed the retained First.txt despite no supporting response."""
    for sends, event, reason in (
        (0, 'entry_refused', 'entry_impact'),
        (0, 'expired', 'pair_elapsed'),
        (0, 'timeout', 'entry_impact'),
        (1, 'sale_refused', 'exit_wrong_pool'),
    ):
        data = _partial(source, sends)
        data['Observations.json']['cycles'][-1]['rows'][0]['attempt'].update(
            event=event, reason=reason)
        yield 'attribution', event + '_without_reply', data
    for sends in (1, 2):
        for code in (None, 400, 503):
            data = _partial(source, sends)
            detail = data['Detail.json']
            req = detail['requests'][-1]
            _status(detail, req, code)
            yield 'attribution', req['kind'] + '_route_after_' + str(code), data


def replay_first(legacy_audit, fixture):
    """Reproduce the discovery with First.txt injected and the six-file schema."""
    files, release = fixture()
    source = {name: json.loads(raw) for name, raw in files.items()}
    d = source['Detail.json']
    if 'cuts' in d:
        del d['cuts']
        for i, cycle in enumerate(source['Observations.json']['cycles']):
            source.pop(f'Cut{i + 1:02d}.json')
            for key in ('batch_review', 'batch_publish'):
                cycle.pop(key)
            for key in ('enrolled_ns', 'enrolled_us', 'assigned_slots'):
                d['screens'][i][key] = cycle.pop(key)
            for key in ('amounts', 'fresh_all', 'begin_us', 'prepared_starts'):
                d['details'][i].pop(key, None)
            for key in ('bps', 'method', 'features', 'gas_micro'):
                d['diagnostics'][i].pop(key)
        for req in d['requests']:
            req.pop('send_us')
            req.pop('send_ns')
            req.pop('send_wall_ns', None)
    count = 0
    for _, name, data in _first_failures(source):
        if legacy_audit(_rebuild(data), deepcopy(release)).get('ok') is not True:
            raise AssertionError(name)
        count += 1
    return {'contradictions_accepted': count}


def _retained_entry(source):
    # Receiving a numerical response precedes route validation. It does not clear a sale.
    data = _partial(source, 1)
    before = _trial(source)[4]
    current = data['Detail.json']['details'][-1]
    current.update(entry_bps=74, entry_minimum=before['entry_minimum'],
                   amounts={'entry': deepcopy(before['amounts']['entry'])})
    return data


def _expiry(source, cause, allowed):
    data = _partial(source, 2)
    cycle, row, _, _, detail, _, entry, _ = _trial(data)
    row['attempt'].update(event='expired', reason=cause)
    if allowed:
        # Shift only the final result and review. Both clocks move in lockstep.
        end = (entry['us'] + 12_000_001 if cause == 'pair_elapsed'
               else detail['begin_us'] + 20_000_000)
        delta = end - detail['finish_us']
        detail['finish_us'] += delta
        detail['finish_ns'] += 1000 * delta
        detail['review_ns'] += 1000 * delta
        cycle['review_us'] += delta
        cycle['review_ns'] += 1000 * delta
        for key in ('batch_review', 'batch_publish'):
            cycle[key] = [stamp + 1000 * delta for stamp in cycle[key]]
    return data


def _observations(source):
    for cause in ('pair_elapsed', 'batch_elapsed'):
        yield 'attribution', 'premature_' + cause, _expiry(source, cause, False)
    for code in (None, 503):
        data = _retained_entry(source)
        detail = data['Detail.json']
        _status(detail, detail['requests'][-1], code)
        data['Observations.json']['cycles'][-1]['rows'][0]['attempt'].update(
            event='invalid', reason='reader_error')
        yield 'status', 'numeric_entry_after_' + str(code), data
    for field, wrong in (('amounts', {}), ('entry_bps', 75), ('entry_bps', None)):
        data = _partial(source, 2)
        _trial(data)[4][field] = wrong
        yield 'lot', f'no_valid_entry_{field}_{wrong}', data
    for leg in ('entry', 'sale'):
        data = deepcopy(source)
        _trial(data)[4][leg + '_bps'] = 75
        yield 'route', leg + '_observed_bps', data
        data = deepcopy(source)
        _trial(data)[4]['amounts'][leg][1] += 1
        yield 'lot', leg + '_observed_nominal', data


def _positive(source):
    yield 'complete', source
    if 'send_wall_ns' in _trial(source)[5]:
        data = deepcopy(source)
        for req in data['Detail.json']['requests']:
            req['send_wall_ns'] = req['send_us'] * 1000 + 999
        yield 'submicrosecond', data
    for sends in range(3):
        yield f'partial_{sends}', _partial(source, sends)
    data = _partial(source, 2)
    d = data['Detail.json']
    _status(d, d['requests'][-1], 429)
    _trial(data)[1]['attempt'].update(event='invalid', reason='reader_error')
    d['halt'] = dict(position=12, reason='guard_closed')
    yield 'blocked_last', data
    data = _partial(source, 1)
    d = data['Detail.json']
    _status(d, d['requests'][-1], None)
    data['Observations.json']['cycles'][-1]['rows'][0]['attempt'].update(
        event='timeout', reason='timeout')
    yield 'cancelled_entry', data
    yield 'cancelled_price', _cancelled_price(source)
    for sends in (1, 2):
        data = _partial(source, sends)
        d = data['Detail.json']
        req = d['requests'][-1]
        _status(d, req, None)
        d['statuses'][req['kind'] + '_transport'] = 1
        d['problems'][req['kind'] + '_timeout'] = 1
        data['Observations.json']['cycles'][-1]['rows'][0]['attempt'].update(
            event='timeout', reason='timeout')
        yield 'caught_' + req['kind'] + '_timeout', data
    yield 'retained_entry', _retained_entry(source)
    for cause in ('pair_elapsed', 'batch_elapsed'):
        yield cause, _expiry(source, cause, True)


def check(audit, fixture):
    files, release = fixture()
    source = {name: json.loads(raw) for name, raw in files.items()}
    if _rebuild(deepcopy(source)) != files:
        raise AssertionError('framing')
    accepted = 0
    rejected = Counter()
    # Counts shown in dispatch order. An intended rate recipient is not an appointment.
    fields = ('assignments', 'assigned_without_dispatch', 'price', 'entry',
              'sale', 'pair_records', 'failures', 'interrupted_assignments')
    expected = {
        'complete': (12, 0, 12, 12, 12, 12, 0, 0),
        'submicrosecond': (12, 0, 12, 12, 12, 12, 0, 0),
        'partial_0': (12, 1, 12, 11, 11, 11, 1, 0),
        'partial_1': (12, 0, 12, 12, 11, 11, 1, 0),
        'partial_2': (12, 0, 12, 12, 12, 11, 1, 0),
        'blocked_last': (12, 0, 12, 12, 12, 11, 1, 0),
        'cancelled_entry': (12, 0, 12, 12, 11, 11, 1, 0),
        'cancelled_price': (11, 0, 12, 11, 11, 11, 0, 0),
        'caught_entry_timeout': (12, 0, 12, 12, 11, 11, 1, 0),
        'caught_sale_timeout': (12, 0, 12, 12, 12, 11, 1, 0),
        'retained_entry': (12, 0, 12, 12, 11, 11, 1, 0),
        'pair_elapsed': (12, 0, 12, 12, 12, 11, 1, 0),
        'batch_elapsed': (12, 0, 12, 12, 12, 11, 1, 0),
    }
    for name, data in _positive(source):
        response = audit(_rebuild(data), deepcopy(release))
        if response.get('ok') is not True or response.get('errors'):
            raise AssertionError(name)
        if tuple(response['counts'].get(k) for k in fields) != expected[name]:
            raise AssertionError('appointment_counts')
        complete = not name.startswith(('blocked_', 'cancelled_', 'caught_'))
        if response.get('complete') is not complete:
            raise AssertionError('completion')
        accepted += 1
    for stream in (_variants, _failure_variants, _first_failures, _observations):
        for category, name, data in stream(source):
            response = audit(_rebuild(data), deepcopy(release))
            if response.get('ok') is not False or not response.get('errors'):
                raise AssertionError(name)
            if 'opaque-synthetic-marker' in json.dumps(response):
                raise AssertionError('input_echo')
            rejected[category] += 1
    return dict(accepted=accepted, rejected=sum(rejected.values()),
                rejections=dict(sorted(rejected.items())))

