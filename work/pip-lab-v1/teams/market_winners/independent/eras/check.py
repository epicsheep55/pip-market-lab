"""PIP-291 independent calendar check with direct dollar accounting."""
from decimal import Decimal as D
from statistics import median
from pathlib import Path
from datetime import datetime, timezone
import json,sys
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from rebuild import read, label, seq, FIRST, LAST, START, PAY, digest


def receipts():
    return {name:digest((HERE/name).read_bytes()) for name in ['Plan.md','check.py','../Rebuilt.json']}


def account(data, charge, d):
    multiplier = [(1+x/100)*(1-d) for x in data]
    costs = START*(1-charge)/(1+charge)
    ends, spend, paid_paths = [], [], []
    full = low = full_below = retained = above = joint = losses = 0
    for start in range(len(data)-125):
        capital = costs
        for m in multiplier[start:start+126]:
            capital *= m
        ends.append(capital)
        if start+186 > len(data):
            continue
        save = bottom = capital
        n = 0
        for m in multiplier[start+126:start+186]:
            if capital >= START + PAY:
                capital -= PAY
                assert capital >= START
                n += 1
            capital *= m
            bottom = min(capital,bottom)
        spend.append(capital)
        paid_paths.append(n)
        low += capital < START
        losses += capital + n*PAY < save
        if n == 60:
            full += 1
            full_below += capital < START
            retained += capital >= save
            above += bottom >= START
            joint += capital >= save and bottom >= START
    check = {
        'median':float(median(ends)),'losses':sum(v < START for v in ends),
        'hits':sum(v >= START+126*PAY for v in ends),
        'spending':{'n':len(spend),'all_paid':full,'end_below_launch':low,'full_below_launch':full_below,
           'all_paid_keep_savings':retained,'all_paid_always_above':above,'joint':joint,
           'loss_during_spending':losses,'median_payments':float(median(paid_paths)),
           'misses':60*len(spend)-sum(paid_paths),'median_end':float(median(spend))}
    }
    return ends,check


def compare(rows, tier):
    c, d1,d2 = (D('.002'),D('.001'),D('.0002')) if tier == 'base' else (D('.005'),D('.005'),D('.0005'))
    a,leader = account([v[9] for v in rows],c,d1)
    b,control = account([sum(v)/10 for v in rows],c,d2)
    return {'n':len(a),'top_beats_blend':sum(x>y for x,y in zip(a,b)),
            'top':leader, 'blend':control}


def audit(reference,data,table,tier):
    assert reference['pairs'][table][tier]['126'] == data['top_beats_blend']
    for group in ['top','blend']:
        case = reference['cases']['/'.join([table,tier,group])]
        new = data[group]
        assert data['n'] == case['126']['n']
        for k in ['median','losses','hits']:
            assert abs(case['126'][k]-new[k]) < 1e-5
        for k,v in new['spending'].items():
            if k in ['loss_during_spending','full_below_launch']:
                continue
            assert abs(case['spend_126'][k]-v) < 1e-5
        assert new['spending']['full_below_launch'] == case['spend_126']['all_paid'] - case['spend_126']['all_paid_keep_launch']


if sys.argv[1:] == ['seal']:
    with (HERE/'Seal.json').open('x',encoding='utf-8') as f:
        json.dump({'utc':datetime.now(timezone.utc).isoformat(),'hashes':receipts()},f,indent=2)
else:
    assert json.loads((HERE/'Seal.json').read_text())['hashes'] == receipts()
    prior = json.loads((HERE.parent/'Rebuilt.json').read_text()) 
    groups,_ = read(sys.argv[1])
    bounds = [FIRST,seq(195001),seq(197501),seq(200001),LAST+1]
    results = {}
    for table in ['VW','EW']:
        for tier in ['base','stress']:
            audit(prior,compare(list(groups[table].values()),tier),table,tier)
            for lo,hi in zip(bounds,bounds[1:]):
                data = [groups[table][t] for t in range(lo,hi)]
                result = compare(data,tier)
                assert result['n'] == hi-lo-125
                for group in ['top','blend']:
                    assert result[group]['spending']['n'] == hi-lo-185
                key = f'{label(lo)} to {label(hi-1)}'
                results.setdefault(key,{})[f'{table}/{tier}'] = result
    out = {'utc':datetime.now(timezone.utc).isoformat(), 'full_sample_checks':'passed','periods':results}
    with (HERE/'Result.json').open('x',encoding='utf-8') as f:
        json.dump(out,f,indent=2)
    print(json.dumps(results['2000-01 to 2026-10'],indent=2))
