"""Run with -B. No imports from the simulator. All amounts in integer microdollars."""
import csv
import hashlib
import io
import json
import math
import struct
from collections import Counter
from datetime import datetime, timezone
from fractions import Fraction as Q
from pathlib import Path

DEST = Path(__file__).resolve().parent
BASE = DEST.parents[2]
RUN = BASE / 'run01'
START = 8_000_000
SCENARIOS = {'standard':(20,3100), 'lower':(10,310), 'stress':(50,6200)}
STOP = Q(17,20)

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def write(name, data):
    path = DEST / name
    assert path.resolve().parent == DEST and not path.is_symlink()
    path.write_bytes(data.encode('utf-8'))
    return sha(path)

def ts(ym):
    return int(datetime.fromisoformat(ym + '-01T00:00:00+00:00').timestamp())

def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()

def ticket(cash, fee):
    # Exhaustively search descending legal whole-cent amounts.
    return next((s for s in range(620000,419999,-10000)
                 if s + 2*fee <= 820000 and 10*(s + 2*fee) <= cash), 0)

def pnl(size, fraction, bp, fee):
    return (size * fraction.numerator * (10000-bp)**2 //
            (fraction.denominator * 100000000)) - size - 2*fee

def breakeven(size, bp, fee):
    gross = Q((size+2*fee)*100000000, size*(10000-bp)**2)
    return round(100*float(gross-1),8)

def fixed_ticket_conditions(ratios, bp, require_without_best):
    # Same observed trade sequence, 62 cents every time. Verify sizing separately.
    values = [pnl(620000, r, bp, 0) for r in ratios]
    if require_without_best:
        values.remove(max(values))
    return (sum(values)-1)//(2*len(values))

plan = json.loads((BASE/'protocol.json').read_bytes())['data']
receipt = json.loads((RUN/'receipt.json').read_bytes())
assert receipt['plan'] == sha(BASE/'protocol.json')
assert receipt['digest'] == sha(RUN/'outcomes.json')
assert plan['spec'] == sha(BASE/'Study.md')
assert plan['rules']['sim.py'] == sha(BASE/'engine'/'sim.py')
assert START == plan['start'] and SCENARIOS == {s:(b,f) for s,b,f in plan['scenarios']}
table = json.loads((RUN/'outcomes.json').read_bytes())
stats = Counter()
errors = []
precision = []
cases = []
examples = []
impact = []
focus = {}
binding = []
supp = {}
risks = {}
for group in ['majors','solana']:
    raw = (BASE/'inputs'/(group+'.bin')).read_bytes()
    mdfile = BASE/'inputs'/(group+'.json')
    md = json.loads(mdfile.read_bytes())
    assert sha(mdfile) == plan['sources'][group]['json']
    assert hashlib.sha256(raw).hexdigest() == md['sha'] == plan['sources'][group]['bin']
    assert len(raw) == md['hours']*7*56
    def price(sym,stamp):
        n,rem = divmod(stamp-md['start'],3600)
        assert rem == 0 and 0 <= n < md['hours']
        p = struct.unpack_from('<d',raw,56*(md['symbols'].index(sym)*md['hours']+n))[0]
        assert p>0
        return p
    sol = next(s for s in md['symbols'] if s.startswith('SOLUS'))
    for wr in receipt['records']:
        arm = wr['worker']
        log = RUN / f'arm-{arm:02d}.json'
        assert sha(log) == wr['sha']
        file = json.loads(log.read_bytes())
        assert file['plan'] == receipt['plan'] and arm == file['arm']
        book = file['books'][group]
        assert book['label'] == plan['arms'][arm-1]
        for path in book['outcomes']:
            obs = path['trades']
            assert {k:v for k,v in path.items() if k!='trades'} in table
            phase, sc = path['phase'], path['scenario']
            key = f'{group}-{arm:02d}-{phase}-{sc}'
            bp,fee = SCENARIOS[sc]
            assert (bp,fee) == (path['bps'],path['fee'])
            assert group == path['group'] and arm == path['id']
            assert len(obs) == path['n']
            stats['case_count'] += 1
            stats['closed_line_checks_including_repeated_scenarios'] += len(obs)
            opening = price(sol,ts(path['start'])+3600)
            closing = price(sol,ts(path['end'])-3600)
            hold = pnl(620000,Q(str(closing))/Q(str(opening)),bp,fee)
            if path['hold_sol'] != hold:
                errors.append((key, 'SOL ticket mismatch', hold, path['hold_sol']))
            prev = peak = independent_cash = START
            draw = drag = gross = ledgerdrag = 0
            profits = []
            ratios = []
            sizes = []
            for index, (decision,asset,entry,exit_,reason,size,rounded,booked,after) in enumerate(obs, 1):
                p, q = price(asset,entry), price(asset,exit_)
                ratio = Q(str(q))/Q(str(p))
                br = q/p
                if reason=='stop':
                    ratio = min(ratio, STOP)
                    br = min(br,.85)
                else:
                    assert reason=='time'
                assert round(br,12)==rounded
                ratios.append(ratio)
                sizes.append(size)
                expected_size = ticket(prev, fee)
                if size != expected_size or size == 0:
                    errors.append((key,index,'ticket',expected_size,size))
                maxrisk = Q(size+2*fee,prev)
                if sc not in risks or maxrisk > risks[sc][0]:
                    risks[sc] = (maxrisk,key,index,prev,size)
                exact = pnl(size,ratio,bp,fee)
                exact_gross = pnl(size,ratio,0,0)
                binary = math.floor(size*((10000-bp)/10000)**2 * br)-size-2*fee
                recorded_gross = math.floor(size*rounded)-size
                if binary != booked or prev+booked!=after:
                    errors.append((key,index,'binary or balance',binary,booked,prev,after))
                if exact!=booked or exact_gross!=recorded_gross:
                    precision.append(dict(case=key, line=index, symbol=asset, entry=iso(entry), exit=iso(exit_),
                                          open=p, close=q, ratio=str(ratio), size=size,
                                          booked=booked, rational_net=exact, stored_gross=recorded_gross,
                                          rational_gross=exact_gross))
                # Also propagate rational results, using the independently sized ticket each time.
                sz = ticket(independent_cash,fee)
                if sz!=size:
                    errors.append((key,index,'exact replay size',sz,size))
                independent_cash += pnl(sz,ratio,bp,fee)
                gross += exact_gross
                drag += exact_gross-exact
                ledgerdrag += recorded_gross-booked
                profits.append(booked)
                peak = max(peak,after)
                draw = max(draw,peak-after)
                prev = after
            unresolved = path['unresolved']
            if unresolved:
                stats['unresolved_scenarios'] += 1
                if ticket(prev,fee) != unresolved['size']:
                    errors.append((key,'open stake',ticket(prev,fee),unresolved['size']))
                if prev>START:
                    examples.append((key,prev-START,unresolved['size']))
            if path['audit'].get('too_small'):
                assert not ticket(prev,fee)
                binding.append(dict(case=key,ending_cash=prev,minimum=10*(420000+2*fee),
                                    count=path['audit']['too_small']))
            assert ledgerdrag == path['cost_total']
            assert prev-START == path['closed_net']
            assert (None if unresolved else prev-START)==path['net']
            assert sum(x>0 for x in profits)==path['wins'] and profits.count(0)==path['flat']
            assert draw==path['draw']
            assert (sum(profits)-max(profits) if len(profits)>1 else None)==path['without_best']
            assert gross-drag == independent_cash-START
            cases.append(dict(case=key,n=len(obs),unresolved=bool(unresolved),
                              min_ticket=min(sizes),max_ticket=max(sizes),below_max=sum(s<620000 for s in sizes),
                              exact_gross=gross,fixed_round_trips=2*fee*len(obs),variable_and_floor=drag-2*fee*len(obs),
                              total_cost_exact=drag,total_cost_stored=ledgerdrag,exact_closed=independent_cash-START,
                              reported_closed=prev-START,reported_final=path['net'],hold_sol=hold))
            supp[group,arm,phase,sc] = path
            if phase!='explore' and group=='majors' and arm in (1,7,10,11) and sc=='standard':
                assert min(sizes)==620000 and not unresolved
                info=dict(n=len(obs),gross=gross,standard=path['net'],without_best=path['without_best'],
                          best=max(profits),example=obs[profits.index(max(profits))],
                          fixed=2*fee*len(obs),variable_and_floor=drag-2*fee*len(obs))
                for b in (10,20,50):
                    for excluding in (False, True):
                        maxfee = fixed_ticket_conditions(ratios,b,excluding)
                        if maxfee >= 0:
                            cash = START
                            for r in ratios:
                                assert ticket(cash,maxfee)==620000
                                cash += pnl(620000,r,b,maxfee)
                        info[f'max_fee_per_leg_positive_{b}bp'+('_exbest' if excluding else '')]=maxfee if maxfee>=0 else None
                focus[key] = info

assert stats['case_count'] == len(table) == len({x['case'] for x in cases}) == 216
for g in ('majors','solana'):
    for phase in ('validation','later'):
        for sc in SCENARIOS:
            rows = [supp[g,i,phase,sc] for i in range(1,13)]
            impact.append(dict(group=g,phase=phase,scenario=sc,
                unresolved=[r['id'] for r in rows if r['net'] is None],
                positive=[r['id'] for r in rows if r['net'] is not None and r['net']>0],
                positive_exbest_100=[r['id'] for r in rows if r['net'] is not None and r['net']>0
                                     and r['n']>=100 and r['without_best']>0]))

examples_by_cost = {}
for label,(bp,fee) in SCENARIOS.items():
    examples_by_cost[label] = {
        'minimum_equity_for_42c': 10*(420000+2*fee),
        'minimum_equity_for_62c': 10*(620000+2*fee),
        'flat_price_pnl_62c': pnl(620000,Q(1),bp,fee),
        'flat_price_pnl_42c': pnl(420000,Q(1),bp,fee),
        'break_even_move_pct_62c': breakeven(620000,bp,fee),
        'break_even_move_pct_42c': breakeven(420000,bp,fee),
        '15pct_stop_pnl_62c': pnl(620000,STOP,bp,fee),
        '15pct_stop_pnl_42c': pnl(420000,STOP,bp,fee),
        'worst_committed_pct': 100*float(risks[label][0]),
        'worst_committed_case_line_cash_size': list(risks[label][1:])}

buf = io.StringIO(newline='')
writer = csv.DictWriter(buf,fieldnames=list(cases[0]),lineterminator='\n')
writer.writeheader()
writer.writerows(cases)
csvhash = write('reconciliation.csv',buf.getvalue())
report = dict(protocol_sha256=receipt['plan'],outcomes_sha256=receipt['digest'],
              script_sha256=sha(Path(__file__)),reconciliation_sha256=csvhash,
              units='All financial quantities are integer microdollars except explicit percent fields.',
              method='Validate logged executions against tape opens. Use exact rational arithmetic on shortest round-trip decimal prices, with exact 17/20 stop, two proportional factors and two fixed fees. Independently check binary arithmetic and all whole-cent sizes. Decisions, timestamps and exit reasons are taken as given.',
              scope='Line counts are mechanical checks across dependent scenarios. An unresolved case has closed totals only, excluding its open trade. Gross uses the same observed sizes before deductions. Fixed-fee bounds are descriptive for the observed constant 62-cent schedules, excluding the best booked profit where marked. No new strategy chosen.',
              stats=dict(stats),errors=errors,precision_differences=precision,
              exact_net_differences=sum(r['booked']!=r['rational_net'] for r in precision),
              exact_gross_differences=sum(r['stored_gross']!=r['rational_gross'] for r in precision),
              affected_cost_totals=sum(c['total_cost_exact']!=c['total_cost_stored'] for c in cases),
              maximum_cost_total_difference=max(abs(c['total_cost_exact']-c['total_cost_stored']) for c in cases),
              examples=examples_by_cost,binding_minimum=binding,unresolved_positive_closed=examples,
              cost_conditions=impact,diagnostics=focus)
print(write('receipt.json',json.dumps(report,indent=2,sort_keys=True)+'\n'))
print(stats,'errors',errors[:5], 'net/gross differences',report['exact_net_differences'],report['exact_gross_differences'])
print('examples',examples_by_cost)
print('precision',precision[:4])
print('diagnostics',json.dumps(focus,indent=2))
assert not errors
