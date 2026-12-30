"""Offline checks for one nominal US session. All examples are synthetic."""
from collections import Counter
from datetime import datetime, timedelta, timezone
import re


_FIELDS = {'symbol', 'price', 'currency', 'quote_utc', 'received_utc', 'mode', 'delay_seconds'}
_TIME = re.compile(r'2026-12-30T([0-9]{2}):([0-9]{2}):([0-9]{2})Z')
_DECIMAL = re.compile(r'(?:0|[1-9][0-9]*)(?:\.[0-9]+)?')
_WINDOWS = {('realtime',0):(0,120), ('delayed',900):(900,1020), ('delayed',1200):(1200,1320)}


def _session_second(value):
    clock = _TIME.fullmatch(value)
    if clock is None:
        return None
    h, m, s = map(int, clock.groups())
    if m >= 60 or s >= 60:
        return None
    second = h*3600 + m*60 + s
    return second if 52200 <= second < 75600 else None


def check(record, expected_symbol):
    """Structural and timing eligibility only. The caller supplies an independent symbol."""
    if type(record) is not dict or any(type(k) is not str for k in record):
        return False
    if record.keys() != _FIELDS or type(expected_symbol) is not str:
        return False
    if any(type(v) is not (int if k=='delay_seconds' else str) for k,v in record.items()):
        return False
    if (record['symbol'] != expected_symbol or record['currency'] != 'USD'
            or not re.fullmatch(r'[A-Z0-9]+(?:[.-][A-Z0-9]+)*', expected_symbol)):
        return False
    price = record['price']
    if not _DECIMAL.fullmatch(price) or not re.search('[1-9]', price):
        return False
    window = _WINDOWS.get((record['mode'], record['delay_seconds']))
    if window is None:
        return False
    quote = _session_second(record['quote_utc'])
    receipt = _session_second(record['received_utc'])
    if quote is None or receipt is None:
        return False
    return window[0] <= receipt-quote <= window[1]


# Expectations use fixed Eastern wall time and timedelta arithmetic independently
# of the integer seconds, UTC date pattern and age windows used above.
_ET = timezone(timedelta(hours=-5))
_OPEN = datetime(2026,12,30,9,30,tzinfo=_ET)
_END = datetime(2026,12,30,16,0,tzinfo=_ET)


def _utc(when):
    return when.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')


def _sample(quote, age=30, delay=0):
    return dict(symbol='SYN',price='12.50',currency='USD',quote_utc=_utc(quote),
                received_utc=_utc(quote+timedelta(seconds=age)),
                mode='delayed' if delay else 'realtime',delay_seconds=delay)


def _clock_cases():
    for delay in (0,900,1200):
        for offset in (-1,0,1,119,120,121):
            age = delay+offset
            # Shift around both the opening of quote eligibility and cutoff on receipt.
            for when in (_OPEN-timedelta(seconds=1), _OPEN, _OPEN+timedelta(hours=2),
                         _END-timedelta(seconds=age+1), _END-timedelta(seconds=age),
                         _END-timedelta(seconds=age-1)):
                received = when+timedelta(seconds=age)
                ok = _OPEN<=when<_END and _OPEN<=received<_END and 0<=offset<=120
                yield 'age_and_session', _sample(when,age,delay), 'SYN', ok
    for delay in (0,900,1200):
        current = _OPEN + timedelta(hours=1)
        for days in (-1,1):
            yield 'stale_session', _sample(current+timedelta(days=days),delay+1,delay),'SYN',False
    template = _sample(_OPEN + timedelta(hours=1))
    for field in ('quote_utc','received_utc'):
        for bad in (None, '', 0, '2026-12-30', '2026-12-30T15:30Z', '2026-12-30T15:30:00.0Z',
                    '2026-12-30T15:30:00+00:00','2026-12-30T15:30:00z', '2026-12-30T15:30:00Z\n',
                    '2026-12-30T15:29:60Z', '2026-12-30T14:90:00Z', '2026-12-30T24:00:00Z',
                    '2026-12-30T15:３０:00Z','2026-02-30T15:30:00Z','2025-12-30T15:30:00Z'):
            yield 'clock_form', dict(template,**{field:bad}), 'SYN', False


def _record_cases():
    standard = _sample(_OPEN+timedelta(hours=1))
    for field in sorted(standard):
        yield 'missing_field', {k:v for k,v in standard.items() if k!=field}, 'SYN',False
    for bad in (None,[],True,'',dict(standard,observed_at=standard['received_utc'])):
        yield 'shape',bad,'SYN',False
    for field,bad_values in (
        ('mode',(None,'','real-time','Realtime','current','unknown','DELAYED','delayed',0)),
        ('delay_seconds',(None,False,0.0,'0',-1,1,900,1200)),
        ('symbol',('syn','SYN ','OTHER',None,'SYN.A')),
        ('currency',('usd','ILS','',None)),
        ('price',('0','0.000','-1','+1','.01','1.','1,002.10','1e3','NaN','Infinity',
                  ' 10','10\n','１２.５０','',None,0,10,True,0.01))):
        for bad in bad_values:
            yield 'invalid_'+field,dict(standard,**{field:bad}),'SYN',False
    for symbol in ('OTHER', 'syn', 'SYN.A', None):
        yield 'independent_symbol',standard,symbol,False
    for price in ('1','0.01','10.000','0.000000001'):
        yield 'positive_decimal',dict(standard,price=price),'SYN',True


def _follow_up():
    # A plausible pair of timestamps still cannot identify an unlabeled feed.
    # Preserve the two times while altering only a declaration or the independent symbol.
    for delay in (900,1200):
        item = _sample(_OPEN,delay,delay)
        for mode,seconds,expected in (('delayed',delay,True),('realtime',0,False),
                                    ('delayed',2100-delay,False), ('delayed',delay*1.0,False),
                                    ('realtime',delay,False), ('unknown',delay,False)):
            yield 'same_clocks',dict(item,mode=mode,delay_seconds=seconds),'SYN',expected
        # Moving both stamps one second later preserves age and advertised lag but
        # moves the observed receipt from the final valid second to the session close.
        for drift in (0,1):
            item = _sample(_END-timedelta(seconds=delay+1-drift),delay,delay)
            yield 'same_age',item,'SYN',not drift


def challenge(candidate=check):
    counts = Counter()
    groups = Counter()
    for stream in (_clock_cases, _record_cases, _follow_up):
        for category,item,symbol,expected in stream():
            groups[category] += 1
            if candidate(item,symbol) is not expected:
                raise AssertionError(category+'_'+str(groups[category]))
            counts['accepted' if expected else 'rejected']+=1
    return dict(synthetic_cases=sum(counts.values()), accepted=counts['accepted'],
                rejected=counts['rejected'], same_clocks=groups['same_clocks'],
                same_age=groups['same_age'], observations=0)

