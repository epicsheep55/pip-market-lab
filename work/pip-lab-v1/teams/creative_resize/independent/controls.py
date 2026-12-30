"""Independent source checks, matched-lot accounting and holding controls."""
from collections import Counter, defaultdict
from datetime import date
import json
from panel import (HERE, ORIGINAL, TEAM, DAY, digest, panel, verified, rows, encode, require, emit, as_csv)
from replay import rerun, preseal, KEYS, FEES, WINDOWS, credit, INITIAL


def reproduce():
    result = rerun()
    require(encode(preseal(result)) == (HERE/'Sealed.json').read_bytes(), 'changed pre-comparison answer')
    require(as_csv(result['accounts']) == (HERE/'Independent.csv').read_bytes(), 'changed independent accounts')
    return result


def identity(row):
    return tuple(row[k] for k in KEYS)


def groups(items):
    by_key = defaultdict(list)
    for item in items:
        by_key[identity(item)].append(item)
    return by_key


def validate_original(out):
    manifest = json.loads(verified('Computed.json', ORIGINAL))
    original = {name:verified(name,stamp) for name,stamp in manifest.items()}
    def as_keep(r):
        return {**{k:v for k,v in r.items() if k != 'haircut'}, 'mode':'Keep'}
    def fixed(r):
        return r['mode'] == 'Fixed62' and not r['haircut']
    checks = {}
    n = 0
    failures = []
    for field in ('sales','daily','declined','decisions'):
        source = [r for r in rows(original[field.capitalize()+'.csv']) if r['mode']=='Keep']
        derived = [as_keep(r) for r in out[field] if fixed(r)]
        cols = list(source[0])
        def normalize(records):
            return Counter(tuple(str(r[c]) for c in cols) for r in records)
        a,b = normalize(source),normalize(derived)
        if a != b:
            failures.append(dict(table=field,missing=list((a-b).elements())[:4],extra=list((b-a).elements())[:4]))
        checks[field] = dict(rows=len(source),columns=len(cols))
        n += len(source)*len(cols)
    parts = {identity(r):r for r in out['parts']}
    sold = groups(out['sales'])
    published = {(r['window'],r['cost'],r['excluded']):r for r in json.loads(original['Accounts.json'])
                 if r['mode']=='Keep'}
    for r in out['accounts']:
        if not fixed(r):
            continue
        key = identity(r)
        known = published[r['window'],r['cost'],r['excluded']]
        other = parts[key]
        derived = as_keep(r)
        derived.update(per_year=other['years'],per_asset=other['assets'],
                       best=as_keep(sold[key][other['best']-1]))
        for name, reference in known.items():
            n += 1
            if reference != derived[name]:
                failures.append(dict(table='accounts',key=key,name=name,published=reference,derived=derived[name]))
    checks['accounts'] = dict(rows=len(published),columns=len(next(iter(published.values()))))
    if failures:
        emit('SourceDifferences.json',encode(failures))
        raise ValueError('original differs, see SourceDifferences.json')
    return dict(tables=checks,checked_fields=n,differences=0)


def lot_key(r):
    return tuple(r[k] for k in ('ticker','entry','exit','reason'))


def paired(out):
    trade_groups = groups(out['sales'])
    by_case = {identity(r):r for r in out['accounts']}
    pairs = []
    for (window,cost,mode,excluded,hc), trades in trade_groups.items():
        for original in {'Fixed62':(), 'Fixed42':('Fixed62',),'Flexible':('Fixed62','Fixed42')}[mode]:
            prior_key = window,cost,original,excluded,hc
            tested_key = window,cost,mode,excluded,hc
            pair = dict(window=window,cost=cost,mode=mode,baseline=original,excluded=excluded,haircut=hc)
            base = {lot_key(r):r for r in trade_groups[prior_key]}
            new = {lot_key(r):r for r in trades}
            require(len(base)==len(trade_groups[prior_key]) and len(new)==len(trades),'duplicate matched lot')
            combined = Counter()
            for label, identifiers in [('shared',base.keys() & new.keys()),('extra',new.keys()-base.keys()),
                                       ('missing',base.keys()-new.keys())]:
                pair[label] = len(identifiers)
                sums = Counter()
                for k in identifiers:
                    for book,sign in [(base,-1),(new,1)]:
                        if k in book:
                            for field in ('gross','fixed','net'):
                                sums[field] += sign * book[k][field]
                sums['remaining_drag'] = sums['gross'] - sums['fixed'] - sums['net']
                for field in ('gross','fixed','remaining_drag','net'):
                    pair[f'{label}_{field}'] = sums[field]
                    combined[field] += sums[field]
            require(all(combined[k] == by_case[tested_key][k] - by_case[prior_key][k]
                        for k in ('gross','net','fixed')), 'paired result cannot reconcile')
            pair['delta'] = combined['net']
            pairs.append(pair)
    return pairs


def diagnostics(out):
    prices = panel()
    lots = groups(out['sales'])
    lookup = {identity(a):a for a in out['accounts']}
    rows_out = []
    for key,account in lookup.items():
        window,cost,mode,omitted,hc = key
        beg, last = WINDOWS[window]
        monday = beg + DAY*((-beg.weekday())%7)
        size = 420000 if mode == 'Fixed42' else 620000
        bp,fee = FEES[cost]
        hold = INITIAL + sum(credit(size,prices[s][last].close,prices[s][monday].opening,bp,hc)-size-fee
                             for s in ('BTC','ETH','BNB'))
        def revalue(trades):
            pnl = 0
            for r in trades:
                symbol,entry,exit_day = r['ticker'],date.fromisoformat(r['entry']),date.fromisoformat(r['exit'])
                first = prices[symbol][entry].opening
                end = prices[symbol][exit_day]
                if r['reason'] == 'stop':
                    top,bottom = 17,20
                else:
                    top,bottom = (end.close if r['reason']=='end' else end.opening),first
                pnl += credit(r['stake'],top,bottom,bp,hc)-r['stake']-fee
            return INITIAL+pnl
        require(revalue(lots[key]) == account['final'], 'same-price revaluation')
        original = (window,'stress' if cost=='standard' else 'standard',mode,omitted,hc)
        before = (window,cost,mode,omitted,0)
        other = revalue(lots[original])
        no_hc_schedule = revalue(lots[before])
        rows_out.append(dict(zip(KEYS,key)) | dict(
            hold_three=hold, other_cost_schedule_repriced=other, other_cost_feedback=account['final']-other,
            no_haircut_schedule_repriced=no_hc_schedule,
            incremental_sale_cost=no_hc_schedule-lookup[before]['final'],
            haircut_feedback=account['final']-no_hc_schedule))
    return rows_out


if __name__ == '__main__':
    output = reproduce()
    control = validate_original(output)
    matched = paired(output)
    offsets = diagnostics(output)
    emit('Pairs.csv', as_csv(matched))
    emit('Diagnostics.csv', as_csv(offsets))
    emit('Original.json', encode(dict(**control,paired=len(matched),diagnostics=len(offsets),
                                      hashes={f:digest((HERE/f).read_bytes()) for f in
                                      ['Sealed.json','controls.py','Pairs.csv','Diagnostics.csv']})))
    print(control)
