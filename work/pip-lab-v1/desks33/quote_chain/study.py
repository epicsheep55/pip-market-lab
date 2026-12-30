"""Reproduce missing bindings using deliberately invented review records."""
from pathlib import Path
import runpy


P=Path(__file__).resolve().parent
ROLES=P.parent/'route_roles'


def load(name):
    return runpy.run_path(str(P/name))


def reseal(api, bundle, *, snapshot=None, trace=None, anchor=None):
    # Test only. Cannot confer provenance or authority.
    snap = snapshot if snapshot is not None else bundle.snapshot
    source = anchor if anchor is not None else bundle.anchor
    data = trace if trace is not None else bundle.trace
    digest = api['commitment'](snap, data, source)
    return api['Bundle'](snap,source._replace(freeze_digest=digest),data)


def hypothetical(api):
    f=load('examples.py')['fixture'](api)
    s, a, t=f
    enter, sale=t
    e0=s.entry.send
    def shift(ms, elapsed):
        return e0[0]+ms*10**6, e0[1]+elapsed*10**6
    def other(w, *, ttl=30_000_000_000, origin=None):
        record=a._replace(review=w.review,published=w.published,ttl_ns=ttl,
                          origin=a.origin if origin is None else origin)
        log=(enter._replace(leg=w.entry), sale._replace(leg=w.sale))
        return reseal(api,f,snapshot=w,anchor=record,trace=log)
    faulty=s._replace(entry=s.entry._replace(done=shift(5500,50)),
                      sale=s.sale._replace(send=shift(6000,6000),done=shift(11500,6500)),
                      review=shift(11600,11600),published=shift(11700,11700))
    attempts=tuple(edge._replace(attempt=i) for i in range(1,4) for edge in t)
    # Same endpoints, same legs. Only the wall reading at review differs by
    # one ns. First seven seconds then five are charged across the two clocks.
    on_time=s._replace(review=shift(7000,4000),published=shift(9000,9000))
    late=on_time._replace(review=(on_time.review[0]+1,on_time.review[1]))
    edits={
        'control':f,
        'mixed_route':reseal(api,f,trace=(enter,sale._replace(route=999))),
        'mixed_revision':reseal(api,f,trace=(enter,sale._replace(revision=4))),
        'retry_substitution':reseal(api,f,trace=(enter,sale._replace(attempt=2))),
        'same_parent_replayed':reseal(api,f,trace=(enter,sale,sale)),
        'two_retries':reseal(api,f,trace=attempts,anchor=a._replace(total=6)),
        'sale_wrong_parent':reseal(api,f,trace=(enter,sale._replace(parent_id=1001))),
        'changed_guarantee':reseal(api,f,anchor=a._replace(minimum=a.minimum+1)),
        'source_ttl_minus_1ns':other(s,ttl=2_549_999_999),
        'source_ttl_exact':other(s,ttl=2_550_000_000),
        'longest_common_life':other(s,ttl=30_000_000_000),
        'excess_common_life':other(s,ttl=30_000_000_001),
        'stale_origin_overclaimed':other(s,ttl=3_600_000_000_000,origin=shift(-31200,-31200)),
        'clocks_diverge':other(faulty),
        'publication_exact_12s':other(on_time),
        'publication_over_12s_by_1ns':other(late),
        'mixed_clock_session':reseal(api,f,trace=(enter,sale._replace(clock_id=9))),
        'reversed_attempt':reseal(api,f,trace=(sale,enter)),
        'missed_early_age':other(s._replace(begin=shift(-10,-190)),ttl=2_600_000_000),
        'origin_crosses_begin':other(s,origin=shift(-150,-50)),
        'unknown_source_age':f._replace(anchor=a._replace(ttl_ns=None)),
        'rounded_timing':f._replace(anchor=a._replace(resolution_ns=1000)),
        'trace_sale_lost':f._replace(trace=(enter,)),
        'missing_sale':f._replace(snapshot=s._replace(sale=None),trace=(enter,)),
        'no_independent_record':f._replace(anchor=None),
        'no_commitment':f._replace(anchor=a._replace(freeze_digest=None)),
        'prior_refusal':other(s._replace(baseline=s.baseline._replace(approved=False))),
        'wrong_lot':other(s._replace(sale=s.sale._replace(request_raw=992599,input_raw=992599))),
    }
    # A second independently plausible reverse summary was attached after closure.
    changed_sale = s.sale._replace(impact_pct='-0.2')
    changed = s._replace(sale=changed_sale)
    changed_trace = (enter,sale._replace(leg=changed_sale))
    edits['revised_after_close']=f._replace(snapshot=changed,trace=changed_trace)
    edits['joint_replacement_limit']=reseal(api,f,snapshot=changed,trace=changed_trace)
    return {key:api['review'](case) for key,case in edits.items()}


def measured(api):
    # The earlier projection itself is fixed. It cannot supply an invented receipt.
    path=ROLES/'stop_gap/projection.py'
    api['sealed'](path,'0545913dbe79fb68894b8e2cb2e14bab7d0d4b130c4b7744a2763ea34f00a748')
    api['sealed'](ROLES/'summarize.py','d4bc7625a6471d2e20f6b504abb3bd23f301383595a7e326f5fce6550f5ffdea')
    sealed=runpy.run_path(str(path))['cases']()
    project=runpy.run_path(str(ROLES/'summarize.py'))['historical']
    counts=load('stop_gap/historical.py')['check']()
    checked=[]
    for rec in sealed['assigned']:
        case=project(api['ROLES'],rec)
        result=api['review'](api['Bundle'](case,None,None))
        assert result['prior']==result['intersection']=='held' and result['chain']=='unknown'
        assert not result['approval'] and not result['verified_trades']
        checked.append({'position':rec['position'],'slot':rec['slot'],
                        'unchanged_hold':rec['reason'],'chain':result['chain'],'reason':result['reason']})
    assert len(checked)==3 and sealed['other_slots']==33 and counts['assigned']==3
    return dict(coverage=counts, checked=checked, promoted=0, verified_trades=0)


def result():
    if not __debug__:
        raise RuntimeError('Assertions required')
    api=load('chain.py')
    cases=hypothetical(api)
    first=hypothetical(load('before-origin.py.txt'))
    second=hypothetical(load('before-life-limit.py.txt'))
    for label in ('origin_crosses_begin','missed_early_age'):
        assert first[label]['intersection']=='supported' and cases[label]['intersection']=='held'
    for label in ('excess_common_life','stale_origin_overclaimed'):
        assert second[label]['intersection']=='supported' and cases[label]['intersection']=='held'
        assert cases[label]['reason']=='life_exceeds_mint_limit'
    assert cases['clocks_diverge']['reason']=='pair_expired_by_sale'
    assert cases['source_ttl_minus_1ns']['reason']=='source_expired'
    assert cases['publication_over_12s_by_1ns']['prior']=='supported'
    assert cases['publication_over_12s_by_1ns']['reason']=='pair_expired_by_publication'
    allowed={'control','source_ttl_exact','longest_common_life','publication_exact_12s',
             'joint_replacement_limit'}
    assert {k for k,row in cases.items() if row['intersection']=='supported'}==allowed
    assert all(not r['approval'] and not r['live_authority'] for r in cases.values())
    critic=load('critic/check.py')['check'](api,load('examples.py')['fixture'])
    return dict(research_only=True, live_authority=False, observed=measured(api),
                independent=critic,
                synthetic=dict(controls=['control','source_ttl_exact','longest_common_life',
                                         'publication_exact_12s'],
                               adversarial_within_boundary=len(cases)-len(allowed),
                               supported_adversarial_within_boundary=0,
                               custody_limit='joint_replacement_limit', prior_origin_failures=2,
                               prior_lifetime_failures=2,
                               observed_credit=0, checks=cases),
                elapsed_example_ms=dict(each_endpoint=11700,through_sale=16950,
                                        through_publication=22150,pair_limit=12000))
