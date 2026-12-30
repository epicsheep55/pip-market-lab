"""PIP-168. Test the lead engine against independent boundary and failure examples."""
import csv
import json
import sys
from datetime import date, timedelta
from fractions import Fraction as Q
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[0:0] = [str(HERE), str(HERE.parent)]
import fixtures as fg
import replay as tested


def synthetic(s):
    start = date.fromisoformat(s['first'])
    bars = [tested.Bar(str(start - timedelta(days=i)), *([Q(10000)]*4))
            for i in range(61,1,-1)]
    bars.extend(tested.Bar(r[0], *map(Q,r[1:])) for r in [s['warmup_last'],*s['bars']])
    days, trades = tested.simulate(bars,s['case'],s['rule'],s['delay'])
    trade, = trades
    assert (trade['exit_date'], trade['reason'], Q(trade['exit_price']), trade['net']) == (
        s['exit_date'],s['reason'], Q(s['price']), s['net']), (s['name'],trade)
    start_day = 1 if s['name'] == 'today_close_cannot_buy_today' else 0
    assert trade['entry_date'] == days[start_day]['date']
    assert sum(d['entry'] for d in days)==1
    assert days[-1]['free_cash'] == days[-1]['equity'] == fg.CAPITAL + s['net']
    for d, row in zip(days,s['bars'],strict=True):
        held = trade['entry_date'] <= d['date'] < trade['exit_date']
        settled = fg.CAPITAL + (s['net'] if d['date'] >= trade['exit_date'] else 0)
        mark = fg.ledger(trade['entry_price'],row[-1],s['case'])['net'] if held else 0
        assert d['settled'] == settled and d['equity'] == settled + mark
        assert d['free_cash'] == settled - (fg.PRINCIPAL + fg.COSTS[s['case']][1])*held
        assert d['held_at_close'] == int(held)
    assert days[-1]['request_at_close'] == 0
    if trade['reason'] == 'protect':
        idx = next(i for i,d in enumerate(days) if d['date'] == trade['exit_date'])
        assert days[idx-s['delay']]['request_at_close'] == 1
        assert days[idx]['pending_at_open'] == 1
        assert sum(d['request_at_close'] for d in days)==1
    if s['name'].startswith('falling_cross_pending'):
        assert days[-1]['pending_at_open']==1 and days[-1]['signal']=='down'
    if s['name'] == 'year_boundary':
        assert days[0]['settled']==fg.CAPITAL and days[0]['equity']==fg.CAPITAL+62000
        assert days[1]['settled']==fg.CAPITAL and days[1]['equity']==fg.CAPITAL+31000
    if s['name'].startswith(('below_arm','stress_ignores')):
        assert sum(d['request_at_close'] for d in days)==0
    return dict(name=s['name'], result=trade['reason'], sale=trade['exit_date'], net=trade['net'])


def bad_prices():
    # Removing the one scheduled open must invalidate the record rather than result
    # in a sale at the following open. Validate the configured end independently.
    original = list(csv.reader((HERE/'../../vibe_cross/Prices.csv').open(encoding='utf-8')))
    i = next(i for i,r in enumerate(original) if r[0] == '2025-01-06')
    cases = dict(missing_sale=original[:i]+original[i+1:],
                 duplicate=original[:i]+original[i-1:],
                 missing_first=original[:1]+original[2:],
                 missing_last=original[:-1],
                 wrong_header=original[1:])
    for name, field, bad in [('negative',3,'-1'),('zero',3,'0'),('outside',2,'3'),
                             ('absent',1,''),('nan',1,'NaN'),('infinite',1,'Infinity'),
                             ('wrong_date',0,'2025-05-06')]:
        damaged = [r[:] for r in original]
        damaged[i][field] = bad
        cases[name] = damaged
    observed = []
    with TemporaryDirectory(dir=HERE) as folder:
        tmp = Path(folder)/'Test.csv'
        def emit(rows):
            with tmp.open('w', encoding='utf-8',newline='') as f:
                csv.writer(f).writerows(rows)
        emit(original)
        bars = tested.read_prices(tmp)
        assert len(bars)==1126
        for name, damaged in cases.items():
            emit(damaged)
            try:
                tested.read_prices(tmp)
            except ValueError:
                observed.append(name)
            else:
                raise AssertionError('Did not reject '+name)
    try:
        tested.simulate([b for b in bars if b.date!='2025-01-06'],'standard','half')
    except ValueError:
        observed.append('missing_day_in_engine')
    else:
        raise AssertionError('Skipped missing day inside engine')
    return observed


def repeated_loss():
    # Nine isolated crosses with 99.99% raw gap losses after each accepted buy.
    raw = [(10000,10000)]*60
    for _ in range(9):
        raw.extend([(10000,10001),(10000,10000),(1,10000)]+[(10000,10000)]*56)
    start = date(2023,11,1)
    bars = [tested.Bar(str(start+timedelta(days=n)),Q(o),Q(max(o,c)),Q(min(o,c)),Q(c))
            for n,(o,c) in enumerate(raw)]
    rows = {}
    for case,(_,fixed) in fg.COSTS.items():
        days,trades = tested.simulate(bars,case,'half')
        loss = fg.ledger(10000,1,case)['net']
        initial = fg.CAPITAL
        expected = 0
        while (fg.PRINCIPAL+fixed)*10 <= initial:
            initial += loss
            expected += 1
        assert len(trades)==expected and all(t['reason']=='gap' for t in trades)
        assert sum(d['denied'] for d in days)==9-expected
        assert days[-1]['free_cash']==initial and not days[-1]['held_at_close']
        rows[case] = {"executed":expected,"denied":9-expected,"ending":initial}
    return rows


def edges():
    arming = 0
    for rule, fraction in [('half',Q(1,2)), ('three_quarters',Q(3,4))]:
        for peak in [61999,62000,62001,62002,62003,75001,999999]:
            floor = int(peak*fraction)
            for mark in [-10000,0,floor-1,floor,floor+1,peak]:
                expected = peak>=62000 and mark<=peak*fraction
                assert tested.trigger(rule,peak,mark)==expected
                arming += 1
    amounts = 0
    for case in fg.COSTS:
        for target in [0,1,30999,31000,31001,46499,46500,46501,61999,62000,62001,123457]:
            for step in [-1,0,1]:
                price = fg.quote(target,case) + Q(step,100)
                assert tested.money(Q(10000),price,case)==fg.ledger(10000,price,case)
                amounts += 1
    return dict(inequalities=arming,fields_of_money=amounts*5,monetary_examples=amounts)


def concentration():
    def lots(nets):
        return [dict(case='standard',rule='half',delay=1, entry_date=str(i),
                     entry_price=1, exit_date='x', reason='end', net=v, exposed_days=1)
                for i,v in enumerate(nets)]
    tests = [([99,-3,-3],[1,1,1],90,-8), ([-2,-4],[0,-1],-5,-5),
             ([99,99,-9],[50,50,-9],98,49), ([1,2],[1,2],0,0)]
    for a,b,delta,remaining in tests:
        _,r = tested.compare_entries(lots(a),lots(b))
        assert r['incremental_net']==delta and r['improvement_without_best']==remaining
    _,r = tested.compare_entries(lots([1,2]),lots([1,2,3]))
    assert r['unmatched']==['2']
    return len(tests)+1


def main():
    assert sys.version_info[:2] == (3,12) and __debug__
    source = HERE/'Fixtures.json'
    assert source.read_text(encoding='utf-8')==fg.serialize(fg.fixtures())
    out = {'unit':'integer microdollars','fixtures':[synthetic(t) for t in fg.fixtures()],
           'rejected_inputs':bad_prices(),'loss_limits':repeated_loss(),
           'boundary_checks':edges(),'concentration_checks':concentration(),
           'sha256':{str(s):fg.digest(HERE/s) for s in
                     ['fixtures.py','Fixtures.json','challenge.py','../replay.py','../Freeze.json']}}
    f = HERE/'Adverse.json'
    value=json.dumps(out,indent=2)+'\n'
    if f.exists():
        assert f.read_text(encoding='utf-8')==value
    else:
        f.write_text(value,encoding='utf-8',newline='\n')
    print(len(out['fixtures']),len(out['rejected_inputs']),out['loss_limits'],out['boundary_checks'])


if __name__ == '__main__':
    main()
