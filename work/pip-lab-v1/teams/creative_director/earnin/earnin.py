"""Offline, synthetic PIP-269 earn-in exercise. Python 3.12, standard library."""
import csv
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent
M = json.loads((ROOT / "Model.json").read_text(encoding="utf-8-sig"))
WAGE = 40
N = 2000
MARGIN = 60
COST = 100
SHARE = 0.30
TARGET = 4000

def commission(lift):
    return max(0, N * lift * MARGIN - COST) * SHARE

def write_csv(name, rows):
    with (ROOT / name).open("w", encoding="utf-8", newline="") as f:
        out = csv.DictWriter(f, fieldnames=rows[0])
        out.writeheader()
        for row in rows:
            out.writerow({k: round(v, 6) if isinstance(v, float) else v for k,v in row.items()})

def advance(states, cap, churn, allowed):
    """Exact occupancy distribution; each existing partner independently exits."""
    next_states = [0.] * (cap + 1)
    recruits = 0.
    for old, prob in enumerate(states):
        for survivors in range(old + 1):
            weight = prob * math.comb(old, survivors) * (1-churn)**survivors * churn**(old-survivors)
            wins = min(cap - survivors, allowed)
            next_states[survivors+wins] += weight
            recruits += weight * wins
    assert abs(sum(next_states) - 1) < 1e-10
    return next_states, recruits

def simulate(label, lift=.03, churn=M['churn_rate'], every=1, lag=M['lag_months'],
             cap=M['cap_active'], exact=False):
    states = [1.] + [0.] * cap
    active = 0.
    rows = []
    payout = commission(lift)
    for month in range(1, 203):
        limit = M['new_per_month'] if (month-1) % every == 0 else 0
        if exact:
            states, wins = advance(states, cap, churn, limit)
            active = sum(i * p for i,p in enumerate(states))
        else:
            active *= 1-churn
            wins = min(limit, cap-active)
            active += wins
        paid = rows[month-1-lag]['earned_fee'] if month > lag else 0.
        hours = (M['setup_hours'] if month == 1 else 0) + M['fixed_hours'] + active*M['fulfillment_hours'] + wins*M['cac_hours']
        cash = (1-M['fee_rate'])*paid - M['variable_cash']*active - M['cac_cash']*wins - M['fixed_cash'] - (M['setup_cash'] if month == 1 else 0)
        rows.append(dict(scenario=label, method='whole_client_expectation' if exact else 'fractional',
                         month=month, active=active, acquired=wins, earned_fee=active*payout,
                         collected_before_reserve=paid, cash_before_labor=cash,
                         hours=hours, economic_net=cash - WAGE*hours,
                         full_capacity_probability=states[-1] if exact else None))
    first = rows[:12]
    total = lambda field: sum(r[field] for r in first)
    avg = lambda field: sum(r[field] for r in rows[-2:])/2
    result = {key:round(total(key),2) for key in ['earned_fee','collected_before_reserve','cash_before_labor','hours','economic_net']}
    result.update(net_per_month=round(total('economic_net')/12,2),
                  outstanding_gross_at_12=round(total('earned_fee')-total('collected_before_reserve'),2),
                  months_at_target=sum(r['economic_net']>=TARGET for r in first),
                  negative_months=sum(r['economic_net']<0 for r in first),
                  worst_month=round(min(r['economic_net'] for r in first),2),
                  months_13_16_mean=round(sum(r['economic_net'] for r in rows[12:16])/4,2),
                  steady_active=round(avg('active'),5),
                  steady_economic=round(avg('economic_net'),2),
                  steady_hours=round(avg('hours'),2),
                  steady_full_probability=round(avg('full_capacity_probability'),6) if exact else None)
    return result, rows[:16]

def book(events):
    """One signed, isolated ledger per vendor, in synthetic whole USD."""
    seen, cohorts, out = set(), set(), []
    total = 0
    prior = 0
    last = 0
    for rec in events:
        event, cohort, month, kind, treatment_n, control_n, t_margin, c_margin, expense, comparable = rec
        if event in seen or month < last or any(v is None for v in rec) or not comparable:
            raise ValueError('incomplete, duplicate, incomparable or out-of-order')
        if kind == 'pair':
            if cohort in cohorts or treatment_n != N or control_n != N or month < cohort + M['lag_months']:
                raise ValueError('duplicate, unbalanced or premature cohort')
            cohorts.add(cohort)
        elif kind == 'correction':
            if cohort not in cohorts or treatment_n != 0 or control_n != 0:
                raise ValueError('unmatched correction')
        else:
            raise ValueError('unknown type')
        seen.add(event)
        last = month
        total += t_margin - c_margin - expense
        due = max(total,0) * SHARE
        out.append(dict(event=event,cohort=cohort,settlement_month=month,kind=kind,treatment_n=treatment_n,
                        control_n=control_n,treatment_contribution=t_margin,control_contribution=c_margin,
                        incremental_expense=expense,increment=t_margin-c_margin-expense,
                        cumulative_increment=total,cumulative_fee=due,signed_settlement=due-prior))
        prior = due
    return out

def check_ledger():
    first = ('uplift',1,3,'pair',N,N,260*MARGIN,200*MARGIN,COST,True)
    correction = ('late_refund',1,4,'correction',0,0,-1200,0,0,True)
    neutral = ('parallel_rise',2,4,'pair',N,N,270*MARGIN,270*MARGIN,COST,True)
    decline = ('slower_decline',3,5,'pair',N,N,180*MARGIN,150*MARGIN,COST,True)
    loss = ('loss',4,6,'pair',N,N,120*MARGIN,200*MARGIN,COST,True)
    carry = ('partial_recovery',5,7,'pair',N,N,210*MARGIN,200*MARGIN,COST,True)
    rows = book([first,correction,neutral,decline,loss,carry])
    assert [r['signed_settlement'] for r in rows] == [1050,-360,-30,510,-1170,0]
    assert book([neutral])[0]['signed_settlement'] == 0
    assert book([decline])[0]['signed_settlement'] == 510
    negatives = {'duplicate_event':[first,first],
                 'duplicate_cohort':[first,('duplicate',*first[1:])],
                 'missing_control':[(*first[:5],None,*first[6:])],
                 'missing_margin':[(*first[:6],None,*first[7:])],
                 'incompatible':[(*first[:-1],False)],
                 'unbalanced':[(*first[:5],1900,*first[6:])],
                 'too_early':[(*first[:2],2,*first[3:])],
                 'correction_before_cohort':[correction]}
    for key, events in negatives.items():
        try:
            book(events)
        except ValueError:
            continue
        raise AssertionError(key)
    write_csv('Settlement.csv',rows)
    return list(negatives)

def main():
    assert math.isclose(commission(.03), M['price'])
    assert M['variable_cash'] == M['cac_cash'] == M['fixed_cash'] == M['setup_cash'] == 0
    variants = {'base':{},'stress':dict(lift=.015,churn=.1,every=2,lag=3),
                'zero_lift':dict(lift=0.),'five_partners':dict(cap=5)}
    results = {}
    trace = []
    for name, kw in variants.items():
        for exact in (False, True):
            summary, rows = simulate(name,exact=exact,**kw)
            results[name+('_discrete' if exact else '_fractional')] = summary
            trace.extend(rows)
    assert results['base_fractional']['steady_economic'] == 4784
    assert results['five_partners_fractional']['steady_economic'] == 3960
    write_csv('Months.csv',trace)
    se = math.sqrt((.13*.87+.10*.90)/N)
    per_partner = (TARGET+WAGE*M['fixed_hours']) / M['cap_active'] + WAGE*(M['fulfillment_hours']+M['churn_rate']*M['cac_hours'])
    floor = (per_partner / ((1-M['fee_rate'])*SHARE) + COST) / (N*MARGIN)
    treatment_floor = math.ceil(floor*N/.03)
    checks = check_ledger()
    hashes = {file:hashlib.sha256((ROOT / file).read_bytes()).hexdigest()
              for file in ['Plan.md','Model.json','earnin.py','Months.csv','Settlement.csv']}
    payload = {'state':'illustrative_only_hold','usd_per_hour':WAGE,
               'per_partner_threshold_lift_pp':round(floor*100,6),
               'min_trials_at_3pp_equal_groups':2*treatment_floor,
               'single_pair_approx95_lift_pp':[round((.03+i*1.96*se)*100,4) for i in (-1,1)],
               'negative_cases_rejected':checks, 'year1_and_steady':results, 'sha256':hashes}
    (ROOT / 'Receipt.json').write_text(json.dumps(payload,indent=2)+'\n', encoding='utf-8')
    print(json.dumps(payload,indent=2))
if __name__ == '__main__':
    main()
