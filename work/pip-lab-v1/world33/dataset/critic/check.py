"""Independent offline reconciliation of two US directory formats. No collector imports."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from decimal import Decimal
import re


def _require(condition, label):
    if not condition:
        raise ValueError(label)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, 'duplicate_json_key')
        result[key] = value
    return result


def _loads(raw):
    def reject_constant(_):
        raise ValueError('nonfinite')
    return json.loads(raw, object_pairs_hook=_unique, parse_constant=reject_constant)


def _nasdaq(raw):
    lines = raw.decode('utf-8-sig').splitlines()
    header = ('Symbol|Security Name|Market Category|Test Issue|Financial Status|'
              'Round Lot Size|ETF|NextShares')
    _require(len(lines) >= 3 and lines[0] == header, 'nasdaq_header')
    trailer = lines[-1].split('|')
    _require(trailer[0].startswith('File Creation Time:') and not any(trailer[1:]),
             'nasdaq_footer')
    symbols, tests = {}, set()
    for index, line in enumerate(lines[1:-1], 2):
        parts = line.split('|')
        _require(len(parts) == 8, 'nasdaq_width')
        ticker, label, market, test, status, lot, etf, managed = parts
        _require(ticker and ticker == ticker.strip() and ticker not in symbols
                 and ticker not in tests, 'nasdaq_duplicate_or_blank')
        _require(test in ('Y', 'N'), 'nasdaq_test_marker')
        if test == 'Y':
            tests.add(ticker)
            continue
        symbols[ticker] = (label.strip(), etf, managed, status, index)
    return symbols, tests


def _sec(raw):
    obj = _loads(raw)
    _require(set(obj['fields']) == {'cik', 'name', 'ticker', 'exchange'}
             and len(obj['fields']) == 4, 'sec_header')
    groups = defaultdict(set)
    for index, record in enumerate(obj['data'], 1):
        _require(type(record) is list and len(record) == 4, 'sec_width')
        item = dict(zip(obj['fields'], record, strict=True))
        groups[item['exchange'], item['ticker']].add((item['cik'], item['name'], index))
    return groups


_OTHER = ('NYSE', 'CBOE', 'TXSE')


def _directory(nasdaq, sec):
    listed, tests = _nasdaq(nasdaq) if nasdaq else ({}, set())
    pairs = _sec(sec) if sec else {}
    eligible = {}
    for ticker, (name, etf, managed, status, index) in listed.items():
        candidates = pairs.get(('Nasdaq', ticker), set())
        link = next(iter(candidates)) if len(candidates) == 1 else None
        eligible['XNAS', ticker] = 'nasdaq', name, index, etf, link
    excluded = Counter()
    for (venue, ticker), candidates in pairs.items():
        if venue == 'Nasdaq' and nasdaq:
            if ticker not in listed:
                excluded['sec_only_nasdaq'] += 1
            continue
        if venue not in (*_OTHER, 'Nasdaq'):
            excluded['otc' if venue == 'OTC' else 'other_or_blank'] += len(candidates)
            continue
        if len(candidates) != 1:
            excluded['ambiguous'] += len(candidates)
            continue
        cik, label, index = next(iter(candidates))
        key = ('XNAS' if venue == 'Nasdaq' else venue, ticker)
        eligible[key] = 'sec', label, index, None, (cik, label, index)
    return eligible, dict(excluded, test_issues=len(tests))


def _words(text):
    return ' '.join(text.split())


def _tokens(label):
    abbreviations = dict(incorporated='inc', corporation='corp', limited='ltd',
                         company='co', holdings='hldgs', holding='hldg',
                         international='intl', technologies='techs')
    abbreviations['and'] = '&'
    clean = label.lower().replace("'", '').replace('\u2019', '')
    return tuple(abbreviations.get(x,x) for x in re.findall('[a-z0-9]+|&', clean))


def _issuer(label):
    return _tokens(re.sub(r'/[A-Z]{2}/?$', '', label.partition(' - ')[0]).strip())


def _proper_class(name, etf, kind):
    # The noun describing the security outranks the underlying instrument.
    if etf == 'Y':
        if re.search(r'\bTrust$', name, re.I) and kind == 'other':
            return
        note = re.search(r'\bETNs?\s+due\b', name, re.I)
        _require(kind in ('other', 'unknown') if note else kind == 'fund', 'etp_class')
        return
    issue = name.rsplit(' - ', 1)[-1].strip()
    if re.search(r'\b(warrants?|rights?|notes?|debentures?|units?)\b', issue, re.I):
        _require(kind in ('other', 'unknown'), 'derivative_or_debt')
    elif re.match(r'American Deposit[ao]ry\b', issue, re.I):
        _require(kind in ('adr', 'unknown'), 'depositary')
    elif re.search(r'\bpreferred\b', issue, re.I):
        _require(kind in ('preferred', 'unknown'), 'preferred')
    elif re.fullmatch(r'(Class [A-Z] )?(Common Stock|Ordinary Shares?)\.?', issue, re.I):
        _require(kind in ('common', 'reit', 'unknown'), 'equity')


def _row(row, expected):
    _require(row['country'] == 'US' and row['price_kind'] == 'none', 'directory_scope')
    _require(all(row[x] is None for x in ('price', 'prior', 'volume', 'asof'))
             and row.get('prior_asof') is None, 'directory_value')
    key = row['venue'], row['symbol']
    _require(key in expected, 'outside_inventory')
    provider, name, index, etf, link = expected[key]
    _require(row['provider'] == provider and row['line'] == index and
             _words(row['name']) == _words(name) and row['etf_flag'] == etf, 'source_row')
    if provider == 'nasdaq':
        _proper_class(name, etf, row['kind'])
        issuer = _tokens(name.partition(' - ')[0])
        valid = link is not None and sum(map(len,issuer)) >= 4 and issuer == _tokens(
            re.sub(r'/[A-Z]{2}/?$', '', link[1]))
        if row['issuer_id'] is None:
            _require(not valid and row.get('sec_line') is None, 'missing_or_unbound_link')
        elif link is not None:
            _require(valid, 'mismatched_name')
    else:
        _require(row['kind'] == 'unknown', 'issuer_only_kind')
    if provider == 'sec' or row['issuer_id'] is not None:
        _require(link is not None, 'unsupported_link')
        cik, issuer, sec_line = link
        _require(type(cik) is int and cik > 0 and row['issuer_id'] == f'sec:cik:{cik:010d}'
                 and row['sec_line'] == sec_line, 'issuer_binding')
    return key


def _inventory(rows, expected):
    keys = Counter(_row(row, expected) for row in rows)
    _require(all(n == 1 for n in keys.values()), 'duplicate_output')
    _require(keys.keys() == expected.keys(), 'omitted_listing')
    _require(all(r['source']=='us_directory' and r['currency'] is None for r in rows),
             'unsupported_units')
    return dict(rows=len(rows), venues=dict(sorted(Counter(v for v,t in keys).items())),
                known_nasdaq_status_exceptions=sum(r['provider']=='nasdaq' and
                    r['financial_status'] != 'N' for r in rows),
                punctuated=sum(not t.isalnum() for v,t in keys),
                secondary_links=sum(r['issuer_id'] is not None and r['provider']=='nasdaq'
                                    for r in rows), prices=0)




# This is the frozen second half of November 2026. The settlement dates are
# observed. Previous US sessions, including the gap over Thanksgiving, are inferred.
_SESSIONS = tuple(f'2026-11-{day}' for day in (13, 16, 17, 18, 19, 20, 23, 24, 25, 27, 30))
_PREVIOUS = dict(zip(_SESSIONS[1:], _SESSIONS[:-1], strict=True))


def _amount(text):
    if text in (None, '.', ''):
        return None
    _require(type(text) is str and re.fullmatch(r'-?[0-9]+(?:\.[0-9]+)?', text),
             'malformed_price')
    return Decimal(text) if Decimal(text) > Decimal('0.01') else None


def _panel(records):
    symbols, ordinals, timeline = defaultdict(set), defaultdict(set), defaultdict(dict)
    for index, (line, date, ordinal, symbol, label, price) in enumerate(records, 2):
        _require(type(line) is type(ordinal) is int and line == index and ordinal > 0,
                 'projection_identity')
        day = f'{date[:4]}-{date[4:6]}-{date[6:]}'
        _require(day in _PREVIOUS and type(symbol) is str and symbol and label, 'projection_shape')
        symbols[symbol].add(ordinal)
        ordinals[ordinal].add(symbol)
        _require(day not in timeline[symbol], 'multiple_daily_marks')
        timeline[symbol][day] = line, ordinal, _amount(price)
    clear = {}
    for symbol, by_day in timeline.items():
        end = max(by_day)
        line, ordinal, value = by_day[end]
        if len(symbols[symbol]) != 1 or len(ordinals[ordinal]) != 1:
            continue
        before = by_day.get(_PREVIOUS[end])
        if value is None or before is None or before[2] is None:
            before = None
        clear[symbol] = end, line, ordinal, value, before
    return clear, dict(records=len(records), distinct_symbols=len(symbols),
                       multiple_ordinals=sum(len(g)>1 for g in symbols.values()),
                       multiple_symbols=sum(len(g)>1 for g in ordinals.values()),
                       missing_prices=sum(_amount(v[-1]) is None for v in records))


def _history_row(row, clear):
    symbol = row['symbol']
    _require(symbol in clear, 'ambiguous_history')
    end, line, ordinal, price, before = clear[symbol]
    _require(row['source'] == 'sec_ftd' and row['country'] == 'US'
             and row['volume'] is None, 'history_scope')
    _require(row['settlement_date'] == end and row['input_line'] == line
             and row['security_ordinal'] == ordinal, 'history_pointer')
    if price is None:
        _require(row['price'] is None and row['price_kind'] == 'none' and row['asof'] is None, 'backfill')
    else:
        _require(row['price_kind'] == 'reference' and row['currency'] == 'USD'
                 and row['asof'] == _PREVIOUS[end] and _amount(row['price']) == price,
                 'reference_mismatch')
    if before is None:
        _require(row['prior'] is None and row['prior_asof'] is None
                 and row['prior_input_line'] is None, 'spurious_prior')
    else:
        _require(row['prior_input_line'] == before[0] and
                 row['prior_asof'] == _PREVIOUS[_PREVIOUS[end]]
                 and _amount(row['prior']) == before[2], 'prior_mismatch')
    return symbol


def _historical_identity(directory_row, description):
    issuer = _issuer(directory_row['name'])
    other = _tokens(description)
    if sum(map(len,issuer)) < 4 or other[:len(issuer)] != issuer:
        return False
    tail = other[len(issuer):]
    descriptors = ('com common cl class shs sh usd ord ordinary new sponsored wt warrant '
                   'warrants ads adr spon spons rt right rights dep american unit units '
                   'pfd preferred').split()
    if tail and tail[0] not in descriptors:
        return False
    def classes(tokens):
        return set(re.findall(r'\bcl(?:ass)? ([a-z0-9])\b', ' '.join(tokens)))
    a, b = classes(_tokens(directory_row['name'])), classes(other)
    if a and b and a != b:
        return False
    indicators = dict(warrant='wts? | warrants?', right='rts? | rights?', unit='units?',
                      preferred='pfd | preferred | pref', adr='ads | adrs? | spon | sponsored',
                      debt='notes? | debenture | debt')
    found = {kind for kind, pattern in indicators.items()
             if any(re.fullmatch(pattern.replace(' ',''), word) for word in tail)}
    main = directory_row['kind']
    category = directory_row['subtype'] if main == 'other' else main
    return found == ({category} if category in indicators else set())


def _history(directory, main):
    raw = (directory/'projection.jsonl').read_bytes()
    _require(sha256(raw).hexdigest() == '57ecac887c60f528b4f24b124ac5961a96c141f0aa3025323599176c9b753927',
             'projection_changed')
    records = [_loads(line) for line in raw.splitlines()]
    clear, counts = _panel(records)
    read = lambda file: [_loads(x) for x in (directory/file).read_bytes().splitlines()]
    rows = read('rows.jsonl')
    omissions = read('dispositions.jsonl')
    names, days = defaultdict(set), defaultdict(set)
    for _, date, _, symbol, label, _ in records:
        names[symbol].add(label)
        days[symbol].add(date)
    originals = {(r['venue'],r['symbol']): r for r in main}
    by_symbol = Counter(t for _,t in originals)
    admitted = {(v,t) for (v,t),r in originals.items()
                if t in clear and by_symbol[t]==1 and len(names[t])==1 and
                _historical_identity(r, next(iter(names[t])))}
    actual, held = ({(r['venue'],r['symbol']) for r in batch} for batch in (rows,omissions))
    _require(len(actual) == len(rows) and len(held) == len(omissions), 'duplicate_history')
    _require(actual == admitted and held == originals.keys()-admitted, 'history_scope_mismatch')
    for row in omissions:
        _require(row['records'] == len(days[row['symbol']]), 'wrong_omission_count')
    for row in rows:
        symbol = _history_row(row, clear)
        original = originals[row['venue'],symbol]
        _require(row['directory_line'] == original['line'] and row['venue_source'] == original['provider']
                 and row['sec_description'] in names[symbol] and all(row[k] == original[k]
                     for k in ('name','kind','subtype','issuer_id','isin','sector')), 'historical_link')
        prior_day = _PREVIOUS[row['settlement_date']]
        _require(row['prior_settlement_date'] == (prior_day if row['prior'] else None)
                 and row['date_basis'] == 'inferred_previous_us_session', 'inferred_date')
        if row['price'] is None:
            expected = 'current_missing'
        elif prior_day not in _PREVIOUS:
            expected = 'outside_window'
        elif prior_day.replace('-','') not in days[symbol]:
            expected = 'no_adjacent_record'
        else:
            expected = 'present' if row['prior'] else 'price_unavailable'
        _require(expected == row['prior_status'], 'prior_status')
    # These ambiguous descriptions are retained solely to reproduce the first panel.
    cautions = {'BBAR': (40851, ('spons',)), 'SUPV': (54090, ('spons','ad')),
                'DUKB': (47575, ('new','jr','sub','de'))}
    flagged = {row['symbol']: (row['input_line'], _tokens(row['sec_description'])[
                len(_issuer(row['name'])):]) for row in rows
                if row['symbol'] in cautions and row['kind']=='unknown'}
    _require(flagged == cautions, 'changed_first_panel_cautions')
    counts.update(rows=len(rows), references=sum(r['price'] is not None for r in rows),
                  previous_sessions=sum(r['prior'] is not None for r in rows),
                  unknown_kind=sum(r['kind']=='unknown' for r in rows),
                  unknown_kind_with_prior=sum(r['kind']=='unknown' and r['prior'] is not None
                                              for r in rows), caution_flags=len(flagged),
                  held=len(omissions), prior_status=dict(Counter(r['prior_status'] for r in rows)))
    return counts


def _controls():
    """Separate synthetic contradictions. No output rows or observations are created."""
    raw = (b'Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares\n'
           b'ZZ.T|Synthetic test|G|Y|N|100|N|N\n'
           b'XEND|Synthetic - Common Stock|Q|N|D|100|N|N\n'
           b'File Creation Time: 1230202610:01|||||||\n')
    data = json.dumps(dict(fields=['cik','name','ticker','exchange'], data=[
        [10,'Synthetic','XEND','Nasdaq'],[11,'Conflict','XEND','Nasdaq'],
        [12,'Two classes','MK-A','NYSE'],[12,'Two classes','MK-B','NYSE'],
        [13,'One','CLASH','NYSE'],[14,'Two','CLASH','NYSE'],
        [15,'OTC','HOLD','OTC'],[16,'Blank','OMIT',None],
        [17,'Unconfirmed','SECONLY','Nasdaq']])).encode()
    expected, _ = _directory(raw, data)
    _require(set(expected) == {('XNAS','XEND'),('NYSE','MK-A'),('NYSE','MK-B')}
             and expected['XNAS','XEND'][-1] is None, 'conflict_filter')
    fallback, _ = _directory(None, data)
    _require(('XNAS','SECONLY') in fallback and ('XNAS','XEND') not in fallback,
             'fallback_conflict')
    def rejected(code, fn, *args):
        try:
            fn(*args)
        except ValueError as exc:
            if str(exc) == code:
                return 1
            raise
        raise AssertionError('missed_' + code)

    template = dict(country='US', venue='XNAS', symbol='XEND', name='Synthetic - Common Stock',
                    line=3, issuer_id=None, provider='nasdaq', etf_flag='N', kind='common',
                    price_kind='none', price=None, prior=None, volume=None, asof=None)
    _row(template, expected)
    bad = 0
    for code, change in (('unsupported_link',dict(issuer_id='sec:cik:0000000010',sec_line=1)),
                         ('outside_inventory',dict(symbol='ZZ.T')),('outside_inventory',dict(venue='NYSE')),
                         ('directory_value',dict(price='1')),('directory_value',dict(volume=100))):
        bad += rejected(code, _row, dict(template,**change), expected)
    bad += rejected('duplicate_output', _inventory, [template,template], expected)
    bad += rejected('omitted_listing', _inventory, [template], expected)
    for code, name, flag, wrong in (
            ('etp_class','Synthetic ETNs due 2050','Y','fund'),
            ('derivative_or_debt','Common Stock Purchase Warrants','N','common'),
            ('depositary','American Depositary Shares representing common shares','N','common'),
            ('preferred','Depositary shares of preferred stock','N','adr')):
        bad += rejected(code, _proper_class, name, flag, wrong)
    # Older valid observations cannot substitute for the missing latest close.
    samples = [[2,'20261116',1,'X','Synthetic','1'],[3,'20261118',1,'X','Synthetic','2'],
               [4,'20261116',2,'Y','Synthetic','1'],[5,'20261117',2,'Y','Synthetic','.'],
               [6,'20261116',3,'Z','Synthetic','1'],[7,'20261117',4,'Z','Synthetic','2'],
               [8,'20261116',5,'OLD','Synthetic','1'],[9,'20261117',5,'NEW','Synthetic','2']]
    clear, _ = _panel(samples)
    _require(set(clear) == {'X','Y'} and clear['X'][-1] is None and
             clear['Y'][-2:] == (None,None) and _amount('0.01') is None, 'history_filter')
    valid = dict(source='sec_ftd', country='US', symbol='X', settlement_date='2026-11-18',
                 input_line=3, security_ordinal=1, volume=None, price_kind='reference',
                 price='2', currency='USD', asof='2026-11-17', prior=None, prior_input_line=None,
                 prior_asof=None)
    _history_row(valid, clear)
    for code, change in (
            ('spurious_prior',dict(prior='1',prior_input_line=2,prior_asof='2026-11-13')),
            ('history_scope',dict(volume=1)),('reference_mismatch',dict(asof='2026-11-18')),
            ('reference_mismatch',dict(price_kind='close')),('history_pointer',dict(input_line=2)),
            ('ambiguous_history',dict(symbol='Z')),('ambiguous_history',dict(symbol='NEW')),
            ('backfill',dict(symbol='Y', settlement_date='2026-11-17',
                             security_ordinal=2,input_line=5,price='1'))):
        bad += rejected(code, _history_row, dict(valid,**change), clear)
    return {'rejected_mutations': bad}


def check(directory):
    root = Path(directory)
    raw = (root/'inputs/nasdaq.txt').read_bytes()
    sec = (root/'inputs/sec.json').read_bytes()
    _require(sha256(raw).hexdigest() == '8a5f9fe98c6ec5f78ca99d127f34d9df4041474c6ab9c6704ad9129d9c315948'
             and sha256(sec).hexdigest() == 'e9e87a6f8a8a678a7072636fa0c0f67db8a77d603ccf74402ac339bbf151cf33',
             'directory_changed')
    expected, excluded = _directory(raw, sec)
    rows = [_loads(line) for line in (root/'rows.jsonl').read_bytes().splitlines()]
    result = _inventory(rows, expected)
    lines = raw.decode('utf-8-sig').splitlines()
    for row in rows:
        if row['provider'] == 'nasdaq':
            _, _, category, test, status, lot, _, managed = lines[row['line']-1].split('|')
            _require((category, test, status, int(lot), managed) ==
                     (row['market_category'], 'N', row['financial_status'],
                      row['round_lot'], row['nextshares']), 'directory_flags')
    receipt = _loads((root/'source.json').read_bytes())
    _require(receipt['rows'] == len(rows) and receipt['status'] in ('ok','partial'),
             'directory_receipt')
    path = root.parent/'history'
    history = _history(path, rows)
    hist_receipt = _loads((path/'source.json').read_bytes())
    _require(hist_receipt['rows'] == history['rows'] and hist_receipt['source']=='sec_ftd'
             and hist_receipt['asof'] is None, 'history_receipt')
    for folder, info in ((root,receipt), (path,hist_receipt)):
        for file in ('rows.jsonl','dispositions.jsonl'):
            _require(sha256((folder/file).read_bytes()).hexdigest() == info['hashes'][file],
                     'changed_output')
    return dict(directory=result, excluded=excluded, history=history, synthetic=_controls())

