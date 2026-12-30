"""Deterministic read-only reproduction using local public source and inert inputs."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
FILES = ('Plan.md','Review.md','Handoffs.md','Owners.json','stage.py','experiment.py',
         'verify.py','reversal/planner.py','reversal/edge.py','reversal/Source.md',
         'critic/challenge.py','critic/join.py','critic/Source.md','Result.json')


def pack(data):
    return (json.dumps(data,indent=2,sort_keys=True,allow_nan=False)+'\n').encode('ascii')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load(name):
    return run_path(str(HERE/(name+'.py')))


def challenge(rows):
    check = load('critic/join')['tests']
    assert check(rows) == 24
    for kind in ('duplicate','lot','fee','estimate','vote'):
        bad = deepcopy(rows)
        if kind == 'duplicate':
            bad[-1] = bad[0]
        elif kind == 'lot':
            bad[0]['pair']['sell_in'] += 1
        elif kind == 'fee':
            bad[0]['reference']['gas'] -= 1
        elif kind == 'estimate':
            bad[0]['ceiling']['estimate'] = False
        else:
            bad[0]['reference']['risk'] = True
        try:
            check(bad)
        except ValueError:
            continue
        raise AssertionError('Unexpected acceptance of altered ' + kind)
    return dict(rebuilt=24, rejected_batches=5)


def summarize(rows):
    def count(group):
        return dict(cases=len(group), risk_ref=sum(v['reference']['risk'] for v in group),
                    risk_ceiling=sum(v['ceiling']['risk'] for v in group),
                    no_to_yes=sum(not v['reference']['risk'] and v['ceiling']['risk'] for v in group),
                    estimate_ref=sum(v['reference']['estimate'] for v in group),
                    estimate_ceiling=sum(v['ceiling']['estimate'] for v in group))
    raw = set()
    unique = {}
    for x in rows:
        raw.add((x['p'],tuple(sorted(x['pair'].items()))))
        key = x['p'],x['bumped'],x['shape']
        if key in unique:
            for field in ('pair','reference','ceiling','estimate_limit'):
                assert unique[key][field] == x[field]
        unique[key] = x
    summary = {f:count([x for x in rows if x['frame']==f]) for f in ('eight','reference')}
    summary.update(all_rows=count(rows), distinct_cost_cases=count(list(unique.values())),
                   distinct_raw_pairs=len(raw))
    assert len(raw)==15 and len(unique)==21
    assert summary['eight']['no_to_yes']==9 and summary['reference']['no_to_yes']==8
    assert summary['distinct_cost_cases']['no_to_yes']==16
    assert summary['all_rows']==dict(cases=24, risk_ref=7, risk_ceiling=24, no_to_yes=17,
                                     estimate_ref=0, estimate_ceiling=24)
    return summary


def build():
    assert digest(HERE/'Plan.md') == '4017611812dad24f68a7e733a8871879aca7161b5a7932f880b60abef50d86fc'
    assert digest(HERE.parent/'model.py') == 'ddbb9f6f589d600b121820b7816daafa10645767e7b6e9510cb8cf4907104389'
    m=load('experiment')
    rows=m['rows']()
    results=dict(planner=load('reversal/planner')['tests'](),
                 edges=load('reversal/edge')['tests'](m['thresholds']),
                 veto=load('critic/challenge')['tests'](), independent=challenge(rows),
                 adverse=m['controls']())
    assert (results['planner']['checks'],results['edges'],results['veto']['checks'],
            results['adverse']) == (24,13,18,27)
    bound=m['boundary']()
    proof=m['rounding']()
    bump=m['bump_control']()
    m['ST']['check_modules']()
    return dict(synthetic=True,verified_trades=0,live_authority=False,observations=0,
                actual_fees=None, historical_false_negatives=None, actual_profit=None,
                terms=dict(units='micro-USDC, micro-USD at par', order_bps=74,
                           synthetic_sol_usd=60, per_leg_lamports=50000, common_spot_usd=1,
                           shapes=['mark','flat','better'], quote_gap_seconds=6,
                           deposit='outside the two pre-rent tests'),
                summary=summarize(rows), comparisons=rows, controls=results,
                common_unit_limits=bound, alternate_units=proof, bump=bump)


def release():
    return dict(synthetic=True,files={n:digest(HERE/n) for n in FILES})


if __name__=='__main__':
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2]==(3,12) and len(sys.argv)==1):
        raise SystemExit('Use Python 3.12 -B -I -S verify.py')
    assert pack(release())==(HERE/'Release.json').read_bytes()
    assert pack(build())==(HERE/'Result.json').read_bytes()
    print('Verified 24 matched rows, 21 distinct cost cases, 15 synthetic pairs and zero observations.')
