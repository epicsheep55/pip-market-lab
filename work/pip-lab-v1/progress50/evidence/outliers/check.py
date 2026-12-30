"""Attribute the existing full-window simulated ledger. No selection or replacement."""
import csv, hashlib, json, sys
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal as D, getcontext
from pathlib import Path

assert __debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
getcontext().prec = 50
lab = Path(__file__).resolve().parents[3]
old, margin = lab / 'teams/quantity_hold', lab / 'runs/brief29/margin'

def proven(path, digest):
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == digest
    return json.loads(raw) if path.suffix == '.json' else csv.DictReader(raw.decode('ascii').splitlines())

summary = proven(margin/'Summary.json', '7e280940147d4a9eb04e93465fb05ef018fd767c2675f8f671aab4ddaa2e578a')
lots = proven(margin/'Lots.json', summary['log'])
rules = proven(old/'Rules.json', summary['inputs']['teams/quantity_hold/Rules.json'])
sales = proven(old/'Sales.csv', summary['inputs']['teams/quantity_hold/Sales.csv'])
baseline = [r for r in sales if r['case'] == 'all/10/lot']
assert len(baseline) == 266

def audit(cost):
    rows, reference = lots[cost]['active'], summary['costs'][cost]
    cash, extra, last = D(8), D(cost)/1_000_000, datetime.fromisoformat('2025-07-31T23:00Z')
    nets, by_asset, counts = [], Counter(), Counter()
    assert len(rows) == reference['sales'] == len(baseline)
    for item, original in zip(rows, baseline, strict=True):
        _, symbol, _, _, reason = item[:5]
        assert item[:5] == [original[k] for k in ('decision_utc','symbol','entry_utc','exit_utc','reason')]
        d, e, s = (datetime.fromisoformat(item[i]) for i in (0, 2, 3))
        assert last < d and e == d + timedelta(hours=1) and e <= s < datetime.fromisoformat('2026-12-28T00:00Z')
        assert (s-e == timedelta(hours=24)) if reason == 'time' else (reason == 'stop' and s-e < timedelta(hours=24))
        last = s
        units, buy, sell = map(D, item[5:8])
        assert [buy, sell] == [D(original[k]) for k in ('buy', 'sale')]
        rule = {k: D(v) for k, v in rules[symbol].items()}
        cap, step = min(D('.62'), cash/10), rule['step']
        assert rule['minimum'] <= units <= rule['maximum'] and units % step == 0
        assert buy % rule['tick'] == sell % rule['tick'] == 0
        principal, resale = units*buy, units*sell
        assert principal >= D('.42') and max(rule['quote_min'], rule['min_funds']) <= resale <= rule['quote_max']
        debit, credit = principal*D('1.001') + extra, resale*D('.999') - extra
        assert debit <= cap < debit + step*buy*D('1.001')
        gain = credit - debit
        cash += gain
        assert [debit, credit, gain, cash] == list(map(D, item[8:]))
        if cost == '0':
            assert [units, gain, cash] == [D(original[k]) for k in ('units', 'net', 'settled')]
        by_asset[symbol] += gain
        counts[symbol] += 1
        nets.append((gain, symbol, item[3]))
    ranked = sorted(nets, key=lambda t: -t[0])
    best = ranked[0][0]
    leader = min(by_asset, key=lambda k: (-by_asset[k], k))
    positive = sum(g for g, *_ in nets if g > 0)
    losses = sum(g for g, *_ in nets if g < 0)
    assert cash == 8 + positive + losses == 8 + sum(by_asset.values()) == D(reference['cash'])
    assert cash - best == D(reference['less_best']) and best == D(reference['best'])
    assert sum(g > 0 for g, *_ in nets) == reference['positive']
    assert cash - by_asset[leader] == 8 + sum(g for g, sym, _ in nets if sym != leader)
    swing = Counter()
    for i, (gain, symbol, _) in enumerate(nets):
        omitted = 8 + sum(v[0] for j, v in enumerate(nets) if j != i)
        assert omitted == cash - gain
        if cash > 8 >= omitted:
            swing[symbol] += 1
    return dict(sales=len(nets), wins=reference['positive'], gains=positive, losses=losses,
                cash=cash, passive=D(reference['passive']), best_five=ranked[:5],
                best_pct_of_gains=round(100*best/positive, 2), without_best=cash-best,
                without_best_and_worst=cash-best-ranked[-1][0],
                without_top_three=cash-sum(t[0] for t in ranked[:3]),
                individual_gains_erasing_profit=swing if cash > 8 else None,
                counts=counts, contribution=by_asset, strongest=leader, without_strongest=cash-by_asset[leader])

print(json.dumps({cost: audit(cost) for cost in ('0','200')}, default=str, indent=2))
