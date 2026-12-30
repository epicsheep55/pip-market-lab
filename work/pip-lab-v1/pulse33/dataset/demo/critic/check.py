"""No requests. Check retained documentation, demo receipts and synthetic projections."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re


# The same immutable contents were consulted for different questions.
_PROOFS = (
    ('https://eodhd.com/llms.txt',32927,
     'fc101586c78ac3ce2e5e52563500444ca67168b8b9e10d4b89c470a0863b0d23',
     {'eodhd-index':('165629','165630'), 'eodhd-terms-links':('165638','165639')}),
    ('https://eodhd.com/llms-full.txt',123128,
     'd99e8db7e39b3b097417d5a95e78518b2569947bc20245dc3dc02ee2eb05c8d9',
     {'eodhd-full':('165647','165648'), 'eodhd-evidence':('165702','165704')}),
    ('https://twelvedata.com/llms.txt',10760,
     '10cc88bcebba194aca21032d061bc201bb86ea1b29f7cd360eb4f874a3a53e20',
     {'twelve-index':('165630','165631')}),
    ('https://twelvedata.com/docs/llms/market-data.md',896,
     '642f05b531611eb3aaedd5696b60f56781de07019c5c6b9821902fe5d6a1ab59',
     {'twelve-markets':('165639','165639')}),
    ('https://twelvedata.com/docs/llms/market-data/quote.md',8755,
     '9e4d3ca1c525f5cdb72477f745ca4aae0d12bebca8f15261428b506116110b88',
     {'twelve-quote':('165648','165648'), 'twelve-clock':('165704','165704')}),
)


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError('duplicate_key')
    return dict(pairs)


def _instant(hms):
    return '2026-12-30T'+hms[:2]+':'+hms[2:4]+':'+hms[4:]+'Z'


def _inventory():
    documents = set()
    reads = 0
    for url,size,digest,stamps in _PROOFS:
        mime = 'text/markdown' if url.endswith('.md') else 'text/plain'
        if 'twelvedata.com/' in url:
            mime += '; charset=utf-8' if url.endswith('.md') else '; charset=UTF-8'
        for name,(start,end) in stamps.items():
            path = Path(__file__).resolve().parents[1]/'docs'/(name+'.json')
            item = json.loads(path.read_bytes(),object_pairs_hook=_unique)
            expected = dict(bytes=size,content_type=mime,http=200,observed_utc=_instant(end),
                            sha256=digest,started_utc=_instant(start),url=url)
            if (item != expected or type(item['bytes']) is not int or type(item['http']) is not int
                    or item['started_utc']>item['observed_utc']):
                raise ValueError('receipt_mismatch')
            reads += 1
            documents.add((item['url'],item['sha256']))
    return dict(document_reads=reads,distinct_documents=len(documents),
                duplicate_reads=reads-len(documents))


# These witnesses are invented for the test. They do not describe a vendor schema.
_SCOPE = ('test_source','sample_quote','SYN','demo_only')
_NY = timezone(timedelta(hours=-5))


def _review(scope, epoch, role, local, zone):
    if scope != _SCOPE:
        return 'outside_scope'
    if role != 'price_event':
        return 'no_event'
    if type(epoch) is not int or not 0 < epoch < 10**10:
        return 'bad_unit'
    if (zone != 'America/New_York' or type(local) is not str
            or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}',local)):
        return 'ambiguous'
    event = datetime.fromtimestamp(epoch,timezone.utc).astimezone(_NY)
    if event.isoformat(' ',timespec='seconds')[:19] != local:
        return 'time_conflict'
    return 'demo_consistent'


def _challenge():
    # A one-hour misinterpretation can leave *both* UTC candidates inside the session.
    stamp = int(datetime(2026,12,30,16,30,tzinfo=timezone.utc).timestamp())
    local = '2026-12-30 11:30:00'
    base = dict(scope=_SCOPE, epoch=stamp, role='price_event',local=local,zone='America/New_York')
    cases = [
        ({},'demo_consistent'),
        (dict(local='2026-12-30 12:30:00'),'time_conflict'),
        (dict(epoch=stamp-1),'time_conflict'),
        (dict(epoch=stamp*1000),'bad_unit'),
        (dict(epoch=float(stamp)),'bad_unit'),
        (dict(zone=None),'ambiguous'),
        (dict(local='2026-12-30'),'ambiguous'),
    ]
    for role in ('bar_start','previous_close','server_time','retrieval',None):
        cases.append((dict(role=role),'no_event'))
    for index,change in enumerate(('other_source','other_endpoint','ALT','subscription')):
        cases.append((dict(scope=_SCOPE[:index]+(change,)+_SCOPE[index+1:]),'outside_scope'))
    for fields,expected in cases:
        if _review(**(base|fields)) != expected:
            raise AssertionError(expected)
    return dict(synthetic=len(cases),consistent_demo_only=1,contradictions=len(cases)-1)


_FOLDER = Path(__file__).resolve().parents[1]
_REGISTERED = '67f42ccd58f461d5384b711c3c2ae5eae0c6d5e6778519cdd4acc6b5de280c6f'
_SYMBOLS = {'eodhd': ['AAPL','MSFT'], 'twelve_data': ['AAPL']}
_OPEN = datetime.fromisoformat('2026-12-30T14:30:00Z')
_CLOSE = datetime.fromisoformat('2026-12-30T21:00:00Z')


def _require(test, code):
    if not test:
        raise ValueError(code)


def _read(path, digest):
    data = path.read_bytes()
    _require(sha256(data).hexdigest()==digest,'file_pin')
    return json.loads(data,object_pairs_hook=_unique)


def _clock(value):
    _require(type(value) is str and re.fullmatch(
        r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z',
        value),'clock_shape')
    return datetime.fromisoformat(value)


def _registration():
    reg = _read(_FOLDER/'Registration.json',_REGISTERED)
    placed = _clock(reg['registered_utc'])
    for filename,key in (('Plan.md','plan'),('Endpoints.md','supplement')):
        _require(sha256((_FOLDER/filename).read_bytes()).hexdigest()==reg[key], 'plan')
    distinct = set()
    for name,digest in reg['docs'].items():
        doc = _read(_FOLDER/'docs'/name,digest)
        _require(_clock(doc['started_utc'])<=_clock(doc['observed_utc'])<=placed, 'docs_order')
        distinct.add((doc['url'],doc['sha256']))
    _require(len(reg['docs'])==8 and len(distinct)==5, 'document_count')
    return placed


def _timing(source, first, last, received):
    # The first field of the Twelve Data quote is the opening of its period.
    # It cannot serve as a fallback if the last minute candle is absent.
    if source=='eodhd':
        _require(last is None, 'extra_clock')
        when, low, high = first, 900, 1200
    else:
        _require(source=='twelve_data', 'source')
        when, low, high = last, 0, 120
        if first is not None and last is not None:
            _require(first<=last,'period_order')
    if when is None:
        return 'missing'
    if when>received:
        return 'future'
    if not _OPEN<=when<_CLOSE or not _OPEN<=received<_CLOSE:
        return 'outside_session'
    if received-when < timedelta(seconds=low):
        return 'too_recent'
    if received-when > timedelta(seconds=high):
        return 'too_old'
    return 'range_only' if source=='eodhd' else 'minute_only'


_PIN = {'eodhd':'04cbd318b2947031ab0b0bbd0c47824c6c35af1ec5e5ccac3d6187abc7b1afe5',
        'twelve_data':'bc1983997c2c87628dc1c3666ce63796e04fcf5bf6e956cb2eb588bcd71d6577'}
_ISSUERS = {'AAPL':'sec:cik:0000320193','MSFT':'sec:cik:0000789019'}


def _receipt(source, data, placed, supplement):
    eod = source=='eodhd'
    root = 'https://eodhd.com/api/real-time/AAPL.US?' if eod else 'https://api.twelvedata.com/quote?'
    _require(source==data['source'] and data['url'].startswith(root)
             and (' '+data['url']+' ') in supplement, 'endpoint')
    _require(data['demo_only'] is True and type(data['accepted']) is int
             and data['accepted']==0, 'promotion')
    _require(type(data['calls']) is int and data['calls']==1 and data['http']==200
             and type(data['bytes']) is int and 0<data['bytes']<=65536
             and re.fullmatch('[0-9a-f]{64}',data['response_sha256']), 'response')
    begin, received, finish = (_clock(data[key]) for key in
                                ('started_utc','received_utc','finished_utc'))
    _require(placed<=begin<=received<=finish and finish-begin<=timedelta(seconds=18),'order')
    _require(data['symbols']==_SYMBOLS[source] and
             sorted(row['symbol'] for row in data['rows'])==_SYMBOLS[source], 'symbols')
    _require(data['status']==('demo_only' if eod else 'fields_hold'), 'status')
    ages = []
    for row in data['rows']:
        _require(row['issuer_id']==_ISSUERS[row['symbol']] and row['price_ok'] is True
                 and row['identity_ok'] is eod, 'retained_flags')
        first = _clock(row['timestamp_utc'])
        last = row['last_quote_at_utc']
        if last is not None:
            last = _clock(last)
        classification = _timing(source,first,last,received)
        _require(classification==('range_only' if eod else 'minute_only'), 'events')
        _require(row['timing']==('inside_delay_range' if eod else 'recent_minute_label'),
                 'timing')
        age = received-(first if eod else last)
        _require(type(row['age_seconds']) is int and age==timedelta(seconds=row['age_seconds']),
                 'age')
        ages.append(row['age_seconds'])
        if not eod:
            _require(first==_OPEN and last.second==last.microsecond==0
                     and received-first==timedelta(seconds=8952), 'period')
    _require(ages==([971,971] if eod else [12]), 'age_anchor')


def _evidence():
    placed = _registration()
    supplement = (_FOLDER/'Endpoints.md').read_text(encoding='utf-8')
    rejected = 0
    observed = {}
    for source,digest in _PIN.items():
        data = _read(_FOLDER/source/'Receipt.json',digest)
        _receipt(source,data,placed,supplement)
        observed[source] = data
        row = data['rows'][0]
        changes = [
            dict(accepted=1),dict(accepted=False),dict(demo_only=False),dict(calls=2),
            dict(started_utc=data['finished_utc'],received_utc=data['started_utc']),
            dict(source='twelve_data' if source=='eodhd' else 'eodhd'),
            dict(status='live'),
        ]
        for alter in (dict(price_ok=False),dict(identity_ok=not row['identity_ok']),
                      dict(timing='realtime'),dict(age_seconds=0),dict(issuer_id=_ISSUERS['MSFT'])):
            changes.append(dict(rows=[row|alter]+data['rows'][1:]))
        if source=='eodhd':
            changes.extend([dict(rows=[row,row]),dict(rows=[row|dict(timing='delay_900')]+data['rows'][1:])])
        else:
            changes.extend([dict(rows=[row|dict(last_quote_at_utc=None)]),
                            dict(rows=[row|dict(timestamp_utc=row['last_quote_at_utc'])]),
                            dict(status='demo_only',rows=[row|dict(identity_ok=True)])])
        for change in changes:
            try:
                _receipt(source,data|change,placed,supplement)
            except ValueError:
                rejected += 1
            else:
                raise AssertionError('receipt_mutation')
    rows = [r for d in observed.values() for r in d['rows']]
    delayed = observed['eodhd']['rows']
    td = observed['twelve_data']
    candle = td['rows'][0]
    opening_age = _clock(td['received_utc'])-_clock(candle['timestamp_utc'])
    return dict(attempts=sum(d['calls'] for d in observed.values()),retained_rows=len(rows),
                range_only=len(delayed),range_age_s=delayed[0]['age_seconds'],
                recent_minute_only=len(td['rows']),minute_age_s=candle['age_seconds'],
                opening_age_s=int(opening_age.total_seconds()),
                held_identity=sum(r['identity_ok'] is False for r in rows),
                accepted=sum(d['accepted'] for d in observed.values()),mutations_rejected=rejected)


def check():
    return _inventory() | _challenge() | dict(receipts=_evidence(),live_claims=0)
