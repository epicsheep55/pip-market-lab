"""Offline replay, adverse transformations and independent disproof."""
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

P = Path(__file__).resolve().parent
RESULT = '17033282065ef146d8ace5774913cd47f4955e8135eccd868d1844b1828c7c19'


def test_guards(e):
    # Invented integer quantities and timepoints. No value comes from an actual trade.
    demo = runpy.run_path(str(P/'guard.py'))
    Scope, Check, diagnostic = (demo[x] for x in ('Scope', 'Check', 'diagnostics'))
    s = Scope(1, 1, 'fixtureMint', 'fixturePool', 600000, 74)
    c = e['Candidate'](mint=s.mint, symbol='EXAMPLE', price=0.01, observed_at=100,
            pair=s.pool, quote_status='verified', quote_full=True, quote_pool=s.pool,
            quote_mint_in_scope=s.mint, quote_at=100, exit_quote_at=101,
            entry_quote_raw=s.entry, tokens_quote_raw=1001, return_quote_raw=611000,
            impact_pct=.4, quote_usdc_price=1)
    p = e['Plan'](.6, .11, .02)
    ns = 1_000_000_000
    tick = lambda x: (x*ns, (x-10)*ns)
    base = Check(s, s, c, p, 1001, tick(100), tick(101), tick(102), tick(96), tick(99))
    assert e["route_risk"](c,p,102) == ""
    unknown = diagnostic(base, base, e)
    assert unknown['evaluations']==2 and unknown['approval'] is False and not unknown['observed_credit']
    assert all(m=='incomplete evidence for approval' for m in unknown['messages'])
    adverse = [
        base._replace(reverse_input=None), base._replace(reverse_input=1000), base._replace(reverse_input=True),
        base._replace(candidate=replace(c, quote_full=False)),
        base._replace(candidate=replace(c, quote_at=1, exit_quote_at=2)),
        base._replace(candidate=replace(c, exit_quote_at=99)),
        base._replace(candidate=replace(c, exit_quote_at=103)),
        base._replace(candidate=replace(c, return_quote_raw=None)),
        base._replace(candidate=replace(c, impact_pct=1.0000000001)),
        base._replace(candidate=replace(c, return_quote_raw=609999)),
        base._replace(candidate=replace(c, quote_usdc_price=1.009)),
        base._replace(candidate=replace(c, quote_pool='another')),
        base._replace(plan=replace(p, amount=.4)), base._replace(plan=replace(p, gas_usd=.03)),
        base._replace(observed=s._replace(position=2)), base._replace(observed=s._replace(position=True)),
        base._replace(observed=s._replace(bps=75)), base._replace(observed=s._replace(mint='different')),
        base._replace(cycle_start=tick(72)), base._replace(pricing_start=tick(82),cycle_start=tick(80)),
        base._replace(review=(112*ns+1,102*ns)), base._replace(review=(112*ns,102*ns+1)),
        base._replace(review=(102*ns,0)), base._replace(review=tick(99))]
    for issue in adverse:
        held = diagnostic(issue, issue, e)
        assert held['evaluations']==1 and held['messages'][0] != unknown['messages'][0]
        assert held['messages'][0] == held['messages'][1] and not held['approval']
        assert diagnostic(issue, base, e)['evaluations']==2
        assert diagnostic(issue, issue._replace(), e)['evaluations']==2
    assert diagnostic(base._replace(review=tick(112)), base, e)['messages'] == unknown['messages']
    # Threshold equality and one micro-unit less. Even a clean calculation grants no authority.
    assert e['route_risk'](replace(c, return_quote_raw=610000, impact_pct=1),p,102) == ""
    assert e["route_risk"](replace(c, return_quote_raw=609999),p,102)
    return len(adverse)


def check():
    if not __debug__:
        raise RuntimeError("Assertions required")
    raw = (P/'Result.json').read_bytes()
    assert sha256(raw).hexdigest()==RESULT
    r = runpy.run_path(str(P/'replay.py'))
    result = r['replay']()
    assert json.loads(raw)==result
    frozen = runpy.run_path(str(P/'stop_gap/history.py'))['sealed']()
    e = runpy.run_path(str(P/'pinned.py'))['setup'](frozen[0]['profile'], frozen[0]['transport'])
    originals = frozen[1]['diagnostics']
    for row in originals:
        flags = row['votes']
        malformed = [dict(flags, MIGRATION=1), dict(flags, RUG_GUARD=None),
                     dict(flags, NEW=False), {k:v for k,v in flags.items() if k!='EXIT_MANAGER'}]
        for bad, faults in [(x,0) for x in malformed]+[(flags,False),(flags,None)]:
            try:
                r['shape'](e,bad,faults)
            except ValueError:
                continue
            raise AssertionError('unexpected flag credit')
    assert runpy.run_path(str(P/'stop_gap/test.py'))['test']() is True
    independent = runpy.run_path(str(P/'critic/check.py'))['check']()
    assert independent['positions']==result['historical']['cycles']==12
    assert independent['verified']==result['proposed']['known_pairs']==0
    assert independent['flags_checked']==result['original']['vote_flags']==432
    assert independent['min_elapsed_ns_by_clock']==result['protection']['minimum_elapsed_ns_by_clock']
    assert independent['reported_requests']==result['proposed']['public_request_count']==99
    assert independent['reusable_market_requests']==result['saved']['expensive_market_requests']==0
    for field in ['original','proposed']:
        assert result[field]['final_diagnostic_plan_calls']==independent['sizing']['local_'+field]
    assert result['proposed']['display_summary_reductions']==independent['distinct_summary_keys']
    assert result['original']['evidence_binding_sha256']==result['proposed']['evidence_binding_sha256']
    assert len(result['roles'])==12 and not result['live_authority']
    assert not result['proposed']['approvals'] and result['protection']['portfolio_return'] is None
    return dict(result_sha256=RESULT,historical_slots=len(originals),known_pairs=0,
                checked_flags=432,malformed_shape_refusals=36*6,synthetic_risk_refusals=test_guards(e),
                independent_votes=independent['synthetic_ballots'],saved=result['saved'])


if __name__=='__main__':
    def disallow(event,args):
        if event.startswith(('socket.', 'subprocess.', 'urllib.')) or event == 'os.system':
            raise RuntimeError('closed study')
    sys.addaudithook(disallow)
    print(json.dumps(check(),sort_keys=True))
