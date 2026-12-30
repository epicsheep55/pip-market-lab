"""PIP-246 prior-close sensitivity. Adjusted quantities for sells, fixed dollars for buys."""
import datetime as dt
import json
import math
import sys
from pathlib import Path
DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR.parent))
from compare import verified, records, EXPECTED
from study import NAMED, PAIRS, load_engine, read, pack, freeze, require, sha, csv_bytes

LOCK = DIR / 'Seal.json'


def inputs():
    verified()
    return {f: sha(read(DIR/f)) for f in ('Plan.md', 'lag.py')} | {'main': EXPECTED}


def account(spans, targets, start, length, fee):
    flat, rate = fee
    settled = peak = 40000.
    reserved = drawdown = fees = turnover = 0.
    buys = sales = full = 0
    held = {}
    for k in range(start, start+length):
        block = spans[k+13]
        previous, last = spans[k+12][-1]
        target = targets[k]
        require(previous < block[0][0] and reserved == 0., 'calendar')
        value = settled + math.fsum(q*last[s] for s,q in held.items())
        dispose = {}
        for s,q in held.items():
            want = value*target.get(s,0.)
            excess = q*last[s]-want
            if want <= 1.e-6:
                dispose[s] = q
            elif excess >= 25.:
                dispose[s] = excess/last[s]
        buy_at = 3 if dispose else 0
        for j,(date,p) in enumerate(block):
            if j == 0:
                for s,q in sorted(dispose.items()):
                    require(0 < q <= held[s], 'sale quantity')
                    gross = q*p[s]
                    charge = flat+gross*rate
                    reserved += gross-charge
                    held[s] -= q
                    turnover += gross
                    fees += charge
                    sales += 1
                    if held[s] == 0.:
                        del held[s]
                        full += 1
            if j == buy_at:
                if j == 3:
                    settled += reserved
                    reserved = 0.
                    markdate, mark = block[2]
                else:
                    markdate, mark = previous, last
                require(markdate < date and settled >= -1.e-6 and not reserved, 'unsettled')
                cash_value = settled + math.fsum(q*mark[s] for s,q in held.items())
                gaps = {s: cash_value*v - held.get(s,0.)*mark[s] for s,v in target.items()}
                ask = {s:g for s,g in gaps.items() if g>=25.}
                if ask and settled>flat*len(ask):
                    scale = min(1.,(settled-flat*len(ask))/((1.+rate)*math.fsum(ask.values())))
                    for s,gap in sorted(ask.items()):
                        dollars = gap*scale
                        charge = flat+rate*dollars
                        settled -= dollars+charge
                        fees += charge
                        turnover += dollars
                        held[s] = held.get(s,0.) + dollars/p[s]
                        buys += 1
                    require(settled>=-1.e-6, 'overdraft')
                    if abs(settled)<1.e-9:
                        settled = 0.
            liquidation = settled + reserved + math.fsum(v*p[s]*(1.-rate)-flat for s,v in held.items())
            require(liquidation>=0 and math.isfinite(liquidation), 'missing mark')
            peak = max(peak,liquidation)
            drawdown = max(drawdown,1-liquidation/peak)
    for s,q in held.items():
        value = q*p[s]
        charge = flat+rate*value
        fees += charge
        turnover += value
        sales += 1
        full += 1
        reserved += value-charge
    require(abs((settled+reserved)-liquidation)<1.e-6, 'final liquidation')
    return dict(cash=settled+reserved, drawdown=drawdown, fees=fees, turnover=turnover,
                sales=sales, buys=buys, closures=full)


def score(digest):
    require(sha(read(LOCK)) == digest and json.loads(read(LOCK))['inputs'] == inputs(), 'lock')
    engine = load_engine()
    months,spans,symbols = engine.price_history()
    plans = {}
    for target in records('Weights'):
        key = target['key']
        if key.startswith('shift_'):
            continue
        path = plans.setdefault(key, [])
        require(target['month'] == months[13+len(path)], 'target date')
        path.append({s:float(target[s]) for s in symbols if float(target[s])>0})
    require(len(plans)==49 and all(len(p)==126 for p in plans.values()), 'scope')
    rows = []
    summary = {}
    for cost in ('standard','stress'):
        for key,path in plans.items():
            for start, length in [(0,126)] + [(i,12) for i in range(115)]:
                row = account(spans, path, start, length, engine.COST[cost])
                rows.append(dict(key=key,cost=cost,start=months[start+13],months=length,**row))
        whole = {r['key']:r['cash'] for r in rows if r['cost']==cost and r['months']==126}
        annual = [r for r in rows if r['cost']==cost and r['months']==12]
        ranked = sorted(PAIRS, key=lambda s:-whole[s])
        summary[cost] = dict(continuous=whole, pair_ranking=ranked, mean=math.fsum(whole[p] for p in PAIRS)/28,
                             best_annual=max(annual,key=lambda r:r['cash']), annual_count=len(annual),
                             hits=sum(r['cash']>=88000 for r in annual))
        print(cost, ranked[:7], summary[cost]['mean'], {k:whole[k] for k in (NAMED,'spy','qqq','blend','equal','prior')},
              summary[cost]['hits'], summary[cost]['best_annual'])
    require(len(rows)==49*116*2 and json.loads(read(LOCK))['inputs']==inputs(), 'outcomes')
    result = dict(lock=digest, rows=len(rows),paths=freeze(DIR/'Paths.csv',csv_bytes(rows)), summary=summary)
    print('sizing',freeze(DIR/'Evidence.json',pack(result)))


if __name__ == '__main__':
    require(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,
            '3.12 -B -I -S')
    if sys.argv[1:]==['seal']:
        require(not LOCK.exists(), 'sealed')
        print(freeze(LOCK,pack(dict(inputs=inputs(),utc=dt.datetime.now(dt.timezone.utc).isoformat()))))
    elif len(sys.argv)==3 and sys.argv[1]=='score':
        score(sys.argv[2])
    else:
        raise SystemExit('seal or score with seal digest')
