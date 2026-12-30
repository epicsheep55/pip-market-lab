"""Bounded counterexamples. Source evidence below is stipulated for synthetic tests only."""
from collections import Counter
from datetime import datetime, timedelta
from typing import NamedTuple


class _Witness(NamedTuple):
    # These fields are provided separately from the proposed seven-field record.
    provider: str | None = 'test_fixture'
    kind: str = 'quote'
    event: str | None = '2026-12-30T15:30:00Z'
    publication: str = '2026-12-30T15:30:00Z'
    receipt: str = '2026-12-30T15:30:30Z'
    mode: str | None = 'realtime'
    seconds: int | None = 0
    symbol: str = 'SYN'
    currency: str = 'USD'
    price: str = '12.50'


def _category(candidate, row, witness):
    # A test oracle for the bounded witnesses below, never a provider authenticator.
    if witness is None or witness.provider != 'test_fixture':
        return 'unverified_source'
    if witness.kind == 'prior_close':
        return 'historical_reference'
    if witness.kind != 'quote' or witness.event is None:
        return 'unknown_event_time'
    if (witness.mode, witness.seconds) not in (
            ('realtime', 0), ('delayed', 900), ('delayed', 1200)):
        return 'unverified_mode'
    event, published, received = map(datetime.fromisoformat, (
        witness.event, witness.publication, witness.receipt))
    if not event <= published <= received:
        return 'clock_conflict'
    if received-event > timedelta(seconds=120+witness.seconds):
        return 'stale_quote'
    if any(row[key] != value for key, value in (
            ('quote_utc', witness.event), ('received_utc', witness.receipt),
            ('mode', witness.mode), ('delay_seconds', witness.seconds),
            ('symbol', witness.symbol), ('currency', witness.currency),
            ('price', witness.price))):
        return 'source_mismatch'
    if candidate(row,'SYN') is not True:
        return 'failed_gate'
    return 'declared_' + witness.mode


def _cases():
    # Failed approach retained here. Treat a publication timestamp as a quote
    # event and infer a mode. This same seven-field row fits incompatible stories.
    row = dict(symbol='SYN', price='12.50', currency='USD',
               quote_utc='2026-12-30T15:30:00Z', received_utc='2026-12-30T15:30:30Z',
               mode='realtime', delay_seconds=0)
    first = _Witness(kind='prior_close',event='2026-12-29T21:00:00Z',mode=None,seconds=None)
    yield row,first,'historical_reference'
    yield row,_Witness(event='2026-12-30T15:28:29Z'),'stale_quote'
    yield row,_Witness(event='2026-12-30T15:28:30Z'),'source_mismatch'
    yield row,_Witness(event=None),'unknown_event_time'
    yield row,_Witness(event='2026-12-30T15:30:01Z'),'clock_conflict'
    yield row,_Witness(publication='2026-12-30T15:30:31Z'),'clock_conflict'
    yield row,_Witness(mode=None,seconds=None),'unverified_mode'
    yield row,_Witness(mode='delayed',seconds=900),'source_mismatch'
    for change in (dict(symbol='OTHER'),dict(currency='EUR'),dict(price='12.51'),
                   dict(receipt='2026-12-30T15:30:31Z')):
        yield row,_Witness(**change),'source_mismatch'
    yield row,_Witness(),'declared_realtime'
    for lag, stamp, old in (
            (900,'2026-12-30T15:15:30Z','2026-12-30T15:13:29Z'),
            (1200,'2026-12-30T15:10:30Z','2026-12-30T15:08:29Z')):
        delayed = dict(row,mode='delayed',delay_seconds=lag,quote_utc=stamp)
        source = _Witness(mode='delayed',seconds=lag,event=stamp,publication=row['received_utc'])
        yield delayed,None,'unverified_source'
        yield delayed,source._replace(provider=None),'unverified_source'
        yield delayed,source._replace(mode=None,seconds=None),'unverified_mode'
        yield delayed,source._replace(event=old),'stale_quote'
        yield delayed,source,'declared_delayed'


def challenge(candidate):
    counts = Counter()
    for i,(row,witness,expected) in enumerate(_cases(),1):
        if candidate(row.copy(),'SYN') is not True:
            raise AssertionError('structure_'+str(i))
        actual = _category(candidate,row.copy(),witness)
        if actual != expected:
            raise AssertionError('witness_'+str(i))
        counts[actual] += 1
    supported = counts['declared_realtime'] + counts['declared_delayed']
    return dict(structural_pass=counts.total(), unsupported=counts.total()-supported,
                supported=supported, categories=dict(counts), observations=0)
