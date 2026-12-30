"""Compare distinct closed populations. No reconstruction of day-level individual ballots."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import runpy

P = Path(__file__).resolve().parent
DAY = 'a818721bba315fc3cf4e24de2a518a5acc686505253e5d557f552e7452d145d5'
COMPONENTS = ('coverage', 'unwind', 'risk')
STATES = ('supported','held','unknown')


def historical(api, record):
    """Project only retained fields. No roll-forward of prior quotes or wallet assumptions."""
    assert record['preflight'] is True and record['method']=='order'
    s = api['Scope'](*(record[k] for k in ('position','slot','coin','pool','amount','bps')))
    def leg(part, validated):
        if part is None:
            return None
        assert part['status']==200
        return api['Leg'](s, *(part[k] for k in ('request_raw','input_raw','nominal_raw',
                          'minimum_raw','requested_bps','reported_bps','impact_pct')),
                          validated, tuple(part['send']), tuple(part['done']))
    v, f, z = record['votes'], record['features'], record['flags']
    assert len(v)==12 and all(type(x) is bool for x in v.values()) and sum(v.values())==record['yes']
    prior=api['Prior'](record['earlier_baseline'],record['yes'],record['faults'],
                       v['RUG_GUARD'],v['MACRO_CHIEF'],v['SNIPER_EXEC'],v['EXIT_MANAGER'],
                       record['chart_ready'],record['fresh_all'],None)
    # There is no retained complete issuer history or portfolio clearance. The
    # positive macro flag is a historical screen result, not a recovered data age.
    def num(k):
        return None if f[k] is None else str(f[k])
    risk=api['Risk'](num('btc_change_pct'),num('sol_change_pct'),num('volatility_pct'),
                     None,z['migration'],None,not z['adverse'],None,None)
    assert record['source_age_ns'] is record['earlier_baseline'] is record['quote_label'] is None
    assert not z['creator_history'] and record['event'] in ('entry_refused','sale_refused')
    assert record['sale_exists'] == (record['sale'] is not None) == (record['event']=='sale_refused')
    # The two-sided fee estimate is illustrative, so confirmed fees remain unknown.
    return api['Snapshot'](prior,s,leg(record['entry'],record['entry_validated']),
                           leg(record['sale'],False),risk,tuple(record['screen']),
                           tuple(record['begin']), tuple(record['batch_review']),
                           tuple(record['batch_publish']),record['usdc_usd'],None)


def day():
    raw = (P.parent/'dependence/Day.json').read_bytes()
    assert sha256(raw).hexdigest()==DAY
    d=json.loads(raw)
    old=d['day']
    names=('EXIT_MANAGER|SNIPER_EXEC','EXIT_MANAGER|MACRO_CHIEF','MACRO_CHIEF|SNIPER_EXEC')
    for key in names:
        pair=d['exact_tables'][key]
        assert [pair[k] for k in ('yy','yn','ny','nn')]==[68,0,0,5005]
    n=old['rows']
    return dict(basis=d['population'], source_sha256=DAY, reviews=n, windows=len(d['per_window']),
                joint_yes=68,joint_no=5005,disagreements=0,
                full_quotes=old['verified_full'],previous_approvals=old['approved'],
                original_threshold_only=old['ten_or_more'],all_mandatory=old['all_mandatory'],
                prior_nonapprovals=n-old['approved'],reconstructable_snapshots=0,
                component_disagreements=None,identified_new_intersection=None,
                possible_retained_bounds=[0,old['approved']])


def display(api, row, title):
    result = api['assess'](row)
    return dict(label=title,baseline=result['baseline'],
                **{k:result[k]['state'] for k in COMPONENTS},
                reasons={k:result[k]['reasons'] for k in COMPONENTS},
                intersection=result['intersection'],approval=result['approval'])


def examples(api):
    x=runpy.run_path(str(P/'examples.py'))['fixture'](api)
    variants=[
        ('Synthetic arithmetic boundary with no authority', x),
        ('Entry impact 1.01% exceeds 1%', x._replace(entry=x.entry._replace(impact_pct='1.01'))),
        ('Missing reverse observation', x._replace(sale=None)),
        ('One raw unit missing on sale', x._replace(sale=x.sale._replace(input_raw=992599))),
        ('One extra microdollar in costs', x._replace(fees_micro=(20000,20001))),
        ('Unknown total additional costs', x._replace(fees_micro=None)),
        ('BTC change exactly -6%', x._replace(risk=x.risk._replace(btc='-6'))),
        ('Issuer history unknown', x._replace(risk=x.risk._replace(issuer_clear=None))),
        ('Original approval refused',x._replace(baseline=x.baseline._replace(approved=False))),
        ('No original decision',x._replace(baseline=None)),
        ('Stale monotonic publication',x._replace(published=(x.published[0],x.published[1]+13000000000)))
    ]
    out=[display(api,row,label) for label,row in variants]
    for item in out:
        item.update(synthetic=True,observed_credit=0)
    return out


def result():
    if not __debug__:
        raise RuntimeError("Assertions required")
    api=runpy.run_path(str(P/'roles.py'))
    earlier=runpy.run_path(str(P/'earlier-roles.py.txt'))
    source=runpy.run_path(str(P/'stop_gap/projection.py'))['cases']()
    cases=[]
    for x in source['assigned']:
        tag=f"Cycle {x['position']}, slot {x['slot']}"
        current=display(api,historical(api,x),tag)
        former=display(earlier,historical(earlier,x),tag)
        assert former['intersection']==current['intersection']=='held'
        assert former['coverage']==current['coverage'] and former['risk']==current['risk']
        if x['sale'] is None:
            assert former['unwind']=='held' and current['unwind']=='unknown'
        else:
            assert former['unwind']==current['unwind']=='held'
        current.update(position=x['position'],slot=x['slot'],first_refusal=x['reason'],
                       chart_ready=x['chart_ready'],entry_validated=x['entry_validated'],
                       entry_impact_pct=x['entry']['impact_pct'],reverse_requested=x['sale_exists'],
                       sale_impact_pct=x['sale']['impact_pct'] if x['sale'] else None,
                       matching_reverse_minimum_raw=x['sale']['input_raw'] if x['sale'] else None,
                       source_age_ns=None, original_yes=x['yes'], synthetic=False)
        cases.append(current)
    totals={k:{state:sum(item[k]==state for item in cases) for state in STATES}
            for k in ('baseline',*COMPONENTS,'intersection')}
    assert sum(source['early_holds'].values())==source['other_slots']==33
    overview=dict(selected=source['selected'],earlier_holds=source['other_slots'],
                  early_reasons=source['early_holds'],assigned=len(cases),entry_responses=3,
                  reverse_responses=1,missing_reverses=2,verified_pairs=0,
                  previous_holds_preserved=36,new_approvals=0,realized_exits=0,
                  component_counts=totals, entry_supported_unwind_held=1)
    return dict(research_only=True,live_authority=False,approval=False,
                basis="Day-level vote totals and three separate 60-cent review receipts. No matching of identities across studies.",
                coverage=overview,day=day(),cases=cases,examples=examples(api),
                scope_sha256=source['manifest_sha256'],
                safety=dict(approval_upgrades=0,original_intersection_required=True,
                            introduced_requests=0,synthetic_observation_credit=0),
                limitations=[
                    "Entry support means a historically accepted indicative entry leg only. Chart readiness, authority, and current freshness are separate.",
                    "Two missing sale legs are unknown. A rejected minimum cannot establish a realizable sale.",
                    "Effective fee totals, issuer history, portfolio and underlying source ages are incomplete.",
                    "Historical agreement does not establish independence or causation. The day has no individual inputs to replay.",
                    "All synthetic outcomes are isolated controls. No original refusal is upgraded."
                ])


if __name__=='__main__':
    print(json.dumps(result(),sort_keys=True,allow_nan=False))
