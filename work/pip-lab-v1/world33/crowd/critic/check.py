"""Offline independent Form C review. Only sanitized local evidence is accepted."""
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re

_SCOPE = {'C', 'C/A', 'C-W', 'C/A-W'}
_FIELDS = {'accession','form','filed','cik','group','issuer','security_type','description'}


def _need(test, code):
    if not test:
        raise ValueError(code)


def _read(data):
    def unique(items):
        _need(len(dict(items)) == len(items), 'duplicate_field')
        return dict(items)
    def bad_number(_):
        raise ValueError('bad_number')
    return json.loads(data, object_pairs_hook=unique, parse_constant=bad_number)


def _parts(records):
    """Index by accession first. A filing-agent prefix is never the issuer key."""
    by_accession = {}
    groups = defaultdict(list)
    for row in records:
        _need(type(row) is dict and row.keys() == _FIELDS, 'projected_fields')
        key = row['accession']
        _need(type(key) is str and re.fullmatch('[0-9]{10}-[0-9]{2}-[0-9]{6}', key),
              'accession_format')
        _need(key not in by_accession, 'accession_reused')
        _need(type(row['group']) is int and row['group'] > 0 and type(row['cik']) is str
              and re.fullmatch('[0-9]{10}', row['cik']) and int(row['cik']) > 0, 'group_key')
        stamp = row['filed']
        _need(type(stamp) is str and re.fullmatch('[0-9]{4}-[0-9]{2}-[0-9]{2}', stamp)
              and date.fromisoformat(stamp).isoformat() == stamp, 'filing_day')
        _need(row['form'] in _SCOPE, 'outside_scope')
        if row['form'] != 'C':
            _need(all(row[field] is None for field in ('issuer','security_type','description')),
                  'event_leakage')
        by_accession[key] = row
        groups[row['cik'],row['group']].append(row)
    return by_accession, groups


def _series(group):
    originals = [r for r in group if r['form'] == 'C']
    if not originals:
        return [], False
    day = min(r['filed'] for r in originals)
    first = [r for r in originals if r['filed'] == day]
    versions = {(r['issuer'],r['security_type'],r['description']) for r in first}
    return first, len(versions) > 1


def _warning(events):
    offered = {r['filed'] for r in events if r['form'] in ('C','C/A')}
    withdrawn = {r['filed'] for r in events if r['form'] == 'C-W'}
    if not withdrawn:
        return 'no_cw_in_projection'
    latest = max(withdrawn)
    if any(day > latest for day in offered):
        return 'later_statement_or_amendment'
    if latest in offered:
        return 'same_day_order_unknown'
    return 'no_later_statement_in_projection'


def _scope(records):
    _, groups = _parts(records)
    originals, held = {}, 0
    counts = Counter(r['form'] for r in records)
    for identity, events in groups.items():
        first, conflict = _series(events)
        if conflict:
            held += 1
        elif first:
            originals[identity] = {r['accession'] for r in first}
    with_original = [group for group in groups.values() if any(r['form']=='C' for r in group)]
    warnings = Counter(_warning(group) for group in with_original)
    return dict(projected=len(records), by_form=dict(sorted(counts.items())),
                original_groups=len(with_original), groups_without_original=len(groups)-len(with_original),
                same_day_conflicts=held, reviewable=len(originals),
                repeated_originals=counts['C']-len(with_original),
                original_groups_with_amendment=sum(any(r['form']=='C/A' for r in group)
                                                   for group in with_original),
                amendment_withdrawal_groups=sum(any(r['form']=='C/A-W' for r in group)
                                               for group in with_original),
                statement_withdrawal_warnings=dict(sorted(warnings.items())))


def _controls():
    def sample(number, group=1, form='C', day=1, label='Revenue sharing note', cik='0000000007'):
        return dict(accession=f'9999999999-26-{number:06}', form=form,
                    filed=f'2026-09-{day:02}', cik=cik, group=group,
                    issuer='Synthetic issuer' if form=='C' else None,
                    security_type='Other' if form=='C' else None,
                    description=label if form=='C' else None)
    # The earliest original has the lexically greatest accession in this group.
    data = [sample(21), sample(2,form='C/A',day=2), sample(3,form='C-W',day=3),
            sample(4,day=4,label='Ordinary debt'),
            sample(5,group=2,day=2), sample(6,group=2,day=2,label='Equity'),
            sample(7,group=3,form='C/A',day=3), sample(8,group=4),
            sample(9,group=4,form='C/A-W'), sample(10,group=5),
            sample(11,group=5,form='C-W'), sample(12,group=6),
            sample(13,group=6,form='C-W',day=2), sample(14,cik='0000000008')]
    result = _scope(data)
    _need(result == _scope(data[::-1]), 'record_order_dependency')
    _, groups = _parts(data)
    first, conflict = _series(groups['0000000007',1])
    _need(first == data[:1] and not conflict, 'accession_sort')
    _need(result['original_groups']==6 and result['groups_without_original']==1
          and result['reviewable']==5 and result['same_day_conflicts']==1
          and result['repeated_originals']==2 and result['amendment_withdrawal_groups']==1
          and result['statement_withdrawal_warnings']=={
              'later_statement_or_amendment':1,'same_day_order_unknown':1,
              'no_later_statement_in_projection':1,'no_cw_in_projection':3}, 'scope_controls')
    mutations = [
        ('accession_reused', dict(sample(21),group=9)),
        ('accession_format',dict(sample(17),accession='999999999926000017')),
        ('accession_format',dict(sample(17),accession='9999999999-26-17')),
        ('group_key',dict(sample(17),group=True)), ('group_key',dict(sample(17),cik='7')),
        ('event_leakage',dict(sample(17,form='C/A'),description='Revenue share')),
        ('event_leakage',dict(sample(17,form='C-W'),security_type='Debt')),
    ]
    for form in ('C-U', 'C-U/A', 'C-U-W', 'C-AR', 'C-AR/A', 'C-AR-W', 'C-AR/A-W',
                 'C-TR', 'C-TR-W', 'C/A '):
        mutations.append(('outside_scope',sample(17,form=form)))
    for error, change in mutations:
        try:
            _parts(data+[change])
        except ValueError as exc:
            _need(str(exc)==error, 'unrelated_failure')
        else:
            raise AssertionError(error)
    return dict(rejected_mutations=len(mutations), same_day_conflicts=1,
                grouped_before_count=True, economic_counterexamples=_counterexamples())


def _counterexamples():
    """Two incompatible contracts can yield exactly the same projected columns."""
    def disclosure(description):
        return dict(security_type='Other',description=description,
                    issuer_sales='100000',intermediary_compensation='5%',
                    target='10000',offering_maximum='50000')
    cases = [
        ('Revenue sharing note', ('2% of gross receipts','1.25x principal','monthly'),
         ('4% of eligible net sales','2x principal','annually')),
        ('Debt', ('fixed interest','no contractual revenue share'),
         ('revenue-based payment','cap in an exhibit')),
        ('SAFE', ('valuation cap','no cash payment term'),
         ('discount only','no cash payment term')),
    ]
    for desc, left, right in cases:
        versions = [dict(disclosure(desc),exhibit_terms=terms) for terms in (left,right)]
        stripped = [{k:v for k,v in x.items() if k != 'exhibit_terms'} for x in versions]
        _need(stripped[0]==stripped[1] and left!=right, 'economic_alias')
    return len(cases)


def _language(row):
    text = (row['description'] or '').casefold()
    def hit(pattern):
        return bool(re.search(r'\b(?:' + pattern + r')\b', text))
    return dict(revenue_share=hit('revenue[ -]+(?:share|sharing|participation)'),
                royalty=hit('royalt(?:y|ies)'),
                payment_cap=hit('(?:payment|repayment|payout)[ -]+cap'),
                valuation_cap=hit('valuation[ -]+cap'),
                safe=hit('safe|simple agreement for future equity'),
                preferred_unit=hit('preferred units?'),
                preferred_stock=(row['security_type']=='Preferred Stock' or hit('preferred stock')),
                profit_participation=hit('profit participation'),
                film_financing=hit('film financing'))


def _chronology(original, events):
    if not events:
        return 'none'
    if original['filed'] is None or any(r['filed'] is None for r in events):
        return 'date_missing'
    days = {r['filed'] for r in events}
    when = original['filed']
    if min(days) < when < max(days):
        return 'earlier_and_later'
    if when in days:
        return 'same_day_and_later' if max(days)>when else 'same_day'
    return 'earlier_only' if max(days)<when else 'later_only'


def _admitted(records):
    _, groups = _parts(records)
    selected = {}
    for group in groups.values():
        first, conflict = _series(group)
        if not first or conflict:
            continue
        original = min(first, key=lambda r:r['accession'])
        events = [r for r in group if r['form'] != 'C']
        selected[original['accession']] = original, events
    return selected


def _binding(row, selected):
    key = row['accession']
    _need(key in selected, 'ineligible_filing')
    original, events = selected[key]
    _need(all(type(row[k]) is type(original[k]) and row[k]==original[k] for k in _FIELDS),
          'original_changed')
    number = int(original['cik'])
    accession = key.replace('-','')
    expected = f'https://www.sec.gov/Archives/edgar/data/{number}/{accession}/'
    _need(row['accession_url']==expected, 'accession_link')
    counts = Counter(e['form'] for e in events)
    warnings = row['warnings']
    _need(type(warnings) is dict and warnings.keys()==_SCOPE-{'C'}
          and all(type(n) is int and n==counts[k] for k,n in warnings.items()), 'warning_counts')
    _need(row['chronology']==_chronology(original, events),'chronology')
    words = _language(original)
    return words


def _evidence(folder):
    data = (folder/'projected.jsonl').read_bytes()
    meta = _read((folder/'projection.json').read_bytes())
    _need(sha256(data).hexdigest() == meta['projection_sha256'] ==
          '2d38cfbea01c5566727c3c5b176d33b55eceed5215fe6cf9b2b5484c6cf1ce82', 'projection')
    records = [_read(line) for line in data.splitlines()]
    counts = _scope(records)
    forms = meta['forms']
    originals = [r for r in records if r['form']=='C']
    issuer_count = len({r['cik'] for r in originals})
    _need(all(type(n) is int and n>=0 for n in forms.values())
          and sum(forms.values())==meta['submissions']
          and all(forms.get(k,0)==counts['by_form'].get(k,0) for k in _SCOPE)
          and len(records)==meta['projected'] and len(originals)==meta['original']
          and issuer_count==meta['original_issuers']
          and counts['original_groups']==meta['original_groups'], 'reported_scope')
    counts.update(reported_submissions=meta['submissions'], original_issuers=issuer_count,
                  outside_projection=sum(n for k,n in forms.items() if k not in _SCOPE),
                  original_prefix_differs=sum(r['cik']!=r['accession'][:10] for r in originals))
    return records, counts, forms


def _mutations():
    def case(n,form,day):
        return dict(issuer='Synthetic' if form=='C' else None, filed=f'2026-07-{day:02}',
                    security_type='Other' if form=='C' else None,
                    description='Revenue share agreement' if form=='C' else None,
                    accession=f'9999999999-26-{n:06}', form=form, group=1, cik='0000000042')
    base = case(50,'C',1)
    equivalent = case(51,'C',1)
    change = case(1,'C/A',1)
    cw = case(2,'C-W',2)
    selected = _admitted([equivalent,cw,change,base])
    _need(list(selected)==[base['accession']], 'equivalent_tie')
    record = dict(base, warnings={'C/A':1,'C-W':1,'C/A-W':0}, chronology='same_day_and_later',
                  accession_url='https://www.sec.gov/Archives/edgar/data/42/999999999926000050/')
    _binding(record,selected)
    alterations = [('ineligible_filing',dict(accession=change['accession'])),
                   ('original_changed',dict(group=True)), ('original_changed',dict(form='C/A')),
                   ('original_changed',dict(description='Royalty')),
                   ('accession_link',dict(accession_url=record['accession_url'].replace('/42/','/9999999999/'))),
                   ('warning_counts',dict(warnings={'C/A':1,'C-W':0,'C/A-W':1})),
                   ('warning_counts',dict(warnings={'C/A':True,'C-W':1,'C/A-W':0})),
                   ('chronology',dict(chronology='later_only'))]
    for code, delta in alterations:
        try:
            _binding(dict(record,**delta),selected)
        except ValueError as exc:
            _need(str(exc)==code, 'unrelated_failure')
        else:
            raise AssertionError(code)
    for text, labels in [
         ('Revenue-share agreement with repayment cap', {'revenue_share','payment_cap'}),
         ('SAFE with a valuation cap', {'safe','valuation_cap'}),
         ('Profit participation agreement', {'profit_participation'}),
         ('Royalty interest', {'royalty'}), ('Revenue growth forecast', set()),
         ('Payment terms in exhibit', set()), ('SAFE + Revenue Share', {'safe','revenue_share'})]:
        flags = _language(dict(base,description=text))
        _need({k for k,v in flags.items() if v} == labels, 'term_controls')
    return len(alterations)


_FLAGS = ('revenue_share','royalty','payment_cap','valuation_cap')


def _terms(row, words):
    description = (row['description'] or '').lower()
    structured = {'Common Stock':'equity_common','Preferred Stock':'equity_preferred',
                  'Debt':'debt','Other':'other'}[row['security_type']]
    base = structured
    if words['safe']:
        base = 'safe'
    elif words['preferred_stock'] or words['preferred_unit']:
        base = 'equity_preferred'
    elif 'common stock' in description:
        base = 'equity_common'
    elif 'convertible' in description:
        base = 'convertible'
    elif 'membership' in description or 'llc interests' in description:
        base = 'equity_other'
    kind = base
    instrument = {'equity_common':'common_stock','equity_preferred':'preferred_stock'}.get(base,base)
    if words['revenue_share']:
        kind = 'mixed' if words['safe'] else 'revenue_share'
        instrument = 'safe_plus_revenue_share' if words['safe'] else 'revenue_share'
    elif words['preferred_unit']:
        instrument = 'preferred_units'
    elif words['profit_participation']:
        instrument = 'profit_participation'
    elif words['film_financing']:
        instrument = 'film_financing'
    elif kind=='other' and 'units' in description:
        instrument = 'unspecified_units'
    _need((row['structured_kind'],row['base_kind'],row['kind'],row['instrument']) ==
          (structured,base,kind,instrument), 'instrument_label')
    _need(all(row[k] is words[k] for k in _FLAGS), 'wrong_payment_signal')


def check(folder):
    folder = Path(folder)
    records, scope, forms = _evidence(folder)
    selected = _admitted(records)
    output = [_read(x) for x in (folder/'rows.jsonl').read_bytes().splitlines()]
    source = _read((folder/'source.json').read_bytes())
    _need(Counter(row['accession'] for row in output)==Counter(selected.keys()), 'output_keys')
    _need(source['forms']==forms and source['submissions']==scope['reported_submissions']
          and source['rows']==len(output) and source['issuer_count']==scope['original_issuers'],
          'source_counts')
    terms, group_counts, events, timing = Counter(), Counter(), Counter(), Counter()
    issuers = set()
    amended = withdrawn = hybrids = 0
    expected = _FIELDS | set(_FLAGS) | {'chronology','accession_url','instrument','warnings',
                                       'structured_kind','kind','base_kind'}
    for row in output:
        _need(row.keys()==expected, 'unexpected_output')
        words = _binding(row, selected)
        _terms(row,words)
        terms.update(k for k,v in words.items() if v)
        group_counts.update(k for k,n in row['warnings'].items() if n)
        events.update(row['warnings'])
        timing[row['chronology']]+=1
        if words['revenue_share']:
            issuers.add(row['cik'])
            amended += row['warnings']['C/A']>0
            withdrawn += row['warnings']['C-W']>0
            hybrids += words['safe']
    _need(source['groups_with_warnings']==dict(group_counts) and source['warning_events']==dict(events)
          and source['flags']=={k:terms[k] for k in _FLAGS} and
          source['no_matching_warnings']==timing['none'], 'reported_warnings')
    _need((source['revenue_issuers'],source['revenue_amended'],source['revenue_hybrids'],
           source['revenue_withdrawal_warnings'])==(len(issuers),amended,hybrids,withdrawn),
          'reported_revenue')
    for key in ('chronology','instrument','kind','security_type','structured_kind'):
        _need(source['categories'][key]==dict(Counter(row[key] for row in output)), 'category_count')
    for filename in ('projection.json','projected.jsonl','rows.jsonl'):
        _need(sha256((folder/filename).read_bytes()).hexdigest()==source['hashes'][filename],
              'source_hash')
    controls = _controls()
    controls['rejected_mutations'] += _mutations()
    return dict(scope=scope, warning_events=dict(events), chronology=dict(timing),
                terms={key:terms[key] for key in sorted(set(_FLAGS)|terms.keys())},
                revenue_issuers=len(issuers), revenue_amendments=amended,
                revenue_withdrawal_warnings=withdrawn, hybrid_safe=hybrids, synthetic=controls)



