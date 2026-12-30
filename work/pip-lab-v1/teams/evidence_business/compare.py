"""Rebuild the precommitted service and prospect screens from frozen, public inputs."""
from fractions import Fraction as F
from hashlib import sha256
from itertools import product
import csv, io, json, math, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
def get(name):
    return json.loads((ROOT/name).read_text(encoding='utf-8'))
def digest(name):
    return sha256((ROOT/name).read_bytes()).hexdigest()
def num(v, places=2):
    return float(round(F(v),places))
def minimum(v):
    return math.ceil(v*100)/100
def ceiling_price(v):
    return math.floor(v*100)/100 if v>=0 else None
def csv_text(rows):
    output=io.StringIO()
    writer=csv.DictWriter(output,fieldnames=list(rows[0]),lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()
def output(name, data):
    path=ROOT/name
    if '--verify' in sys.argv:
        assert path.read_bytes()==data.encode('utf8'), name
    else:
        path.write_bytes(data.encode('utf8'))

M=10**6
GROSS=F(15,100)
KEEP=GROSS*F(75,100)
GOAL=4000
SETUP=400
FIXED=215
SLOW=F(13,2)
FAST=F(9,2)
INPUTS=['Plan.md','ExposurePlan.md','CalculationNotes.md','Evidence.json','Public.json',
        'buyer/Summary.json','../creative_director/recovery/Model.json','../creative_director/recovery/TrialCard.md',
        'collect.py','compare.py']
public=get('Public.json')['data']
evidence=get('Evidence.json')
buyer=get('buyer/Summary.json')
rows=[(F(x,100),F(y,100)) for x,y in public['purchaser']['rows_cents']]
assert len(rows)==51 and all(0<b<=a for a,b in rows)
funds,eligible=map(sum,zip(*rows))
assert [funds*100,eligible*100]==public['purchaser']['totals_cents']
assert eligible==F('54101749140.76') and funds==F('461863596647.70')
largest=max(b for a,b in rows)
cohorts=buyer['virginia']['cohorts']
va=[F(row['duplicate_collections_approx']*M,row['reviewed_approx']) for row in cohorts]
assert va==[F(401000,22300),F(279000,14400)]

def issuers():
    prgx=[]
    for idx,obs in enumerate(public['issuer']['records']):
        d=dict(period_end=obs['end'],months=12 if idx<3 else 9,
               consolidated_revenue=obs['revenue'],consolidated_operating=obs['operating'],
               operating_pct=num(100*F(obs['operating'],obs['revenue'])),
               continuing_net=obs['continuing_net'],consolidated_net=obs['consolidated_net'],
               operating_cash=obs['cash_from_operations'],capex_net_disposals=obs['capital_spend'],
               operating_cash_less_capex=obs['cash_from_operations']-obs['capital_spend'])
        if idx<3:
            detail=evidence['prgx']['years'][idx]
            assert str(detail['year'])==obs['end'][:4]
            assert sum(detail['revenue'])==obs['revenue']
            assert sum(detail['cost_revenue'])==detail['reported_cost']
            assert sum(detail['ebit'])==detail['total_ebit']
            op=obs['revenue']-detail['reported_cost']-obs['overhead']-detail['depreciation']-detail['amortization']-detail['impairment']+detail['acquisition_income']
            assert op==obs['operating']
            ar=sum(detail['revenue'][:2])
            ac=sum(detail['cost_revenue'][:2])
            d.update(audit_sales=ar,audit_cost_of_revenue=ac,audit_cor_pct=num(100*F(ac,ar)),
                     audit_ebit_pre_corporate=sum(detail['ebit'][:2]),
                     consolidated_sga=obs['overhead'],consolidated_cor=detail['reported_cost'],
                     top_five_pct_approx=detail['top_five_pct'],largest_pct_approx=detail['largest_pct'],
                     impairment=detail['impairment'],management_cash_minus_statement=detail['management_operating_cash']-obs['cash_from_operations'])
        prgx.append(d)
    cot=[]
    for obs in evidence['cotiviti']['years']:
        assert obs['retrospective']+obs['other']==obs['revenue']
        cot.append(dict(obs,operating_pct=num(100*F(obs['operating'],obs['revenue']))))
    return dict(units="USD thousands, except percentages and counts. PRGX corporate results, Cotiviti Global Retail and Other only.",prgx=prgx,cotiviti=cot)

def hurdles(n,h,lag):
    per=40+h*40
    month=FIXED+n*per
    mature_count=(12-lag)*n
    first=F(12*(GOAL+month)+SETUP,mature_count)/KEEP
    mature=F(GOAL+month,n)/KEEP
    joint=(GOAL+FIXED+per*n/2)*4/(KEEP*n)
    return first,mature,joint

def case(n,h,lag,spend_millions,ppm,series=False):
    r=F(spend_millions)*F(ppm)
    wage=F(40)
    rate=KEEP*r
    per=40+h*wage
    cash_cost=55+40*n
    hours=4+n*h
    month=FIXED+n*per
    acct=F(0)
    ledger=[]
    for m in range(1,17):
        matured=n if m>lag else 0
        fee=matured*r*GROSS
        net_cash=matured*rate-cash_cost
        labor=hours*wage+(SETUP if m==1 else 0)
        acct+=net_cash
        ledger.append(dict(month=m,new=n,matured=matured,client_cash_matched_to_mature_fees=matured*r,
                           gross_fee=fee,retained_fee=matured*rate,cash_outlay=cash_cost,
                           cash_after_outlay=net_cash,cumulative_cash_before_labor=acct,
                           owner_hours=labor/wage,owner_cost=labor,economic=net_cash-labor))
    first=ledger[:12]
    annual=lambda k:sum(x[k] for x in first)
    annual_value=annual('economic')
    stress=rate*n/4-FIXED-n*per/2
    mature=rate*n-month
    assert annual_value==rate*n*(12-lag)-12*month-SETUP
    assert all(x['economic']==mature for x in ledger[12:])
    buffer=annual_value-GOAL*12
    lead=min(buffer/(n*12),(stress-GOAL)/n)
    concentration=100*buffer/annual('retained_fee') if buffer>=0 and annual('retained_fee') else None
    y=dict(starts_month=n,hours_batch=float(h),lag_months=lag,spend_millions=float(spend_millions),
           cash_per_million_usd=num(ppm,9),assumed_cash_batch=num(r),
           new_y1=12*n,matured_y1=annual('matured'),not_yet_matured_y1=n*lag,
           gross_fees_y1=num(annual('gross_fee')),cash_y1_before_labor=num(annual('cash_after_outlay')),
           owner_hours_y1=float(annual('owner_hours')),economic_y1=num(annual_value),
           year_one_hurdle=annual_value>=GOAL*12,mature_month=num(mature),economic_m13_16=num(4*mature),
           below_monthly_goal_y1=sum(x['economic']<GOAL for x in first),
           negative_months_y1=sum(x['economic']<0 for x in first),
           worst_month_y1=num(min(x['economic'] for x in first)),
           max_month_end_cash_deficit_y1=num(max(0,-min(x['cumulative_cash_before_labor'] for x in first))),
           joint_stress_mature=num(stress),both_hurdles=lead>=0,
           drop_one_average_recovery_y1=num(annual_value-rate),
           max_removable_pct_of_y1_fees=math.floor(100000*concentration)/100000 if concentration is not None else None,
           max_extra_per_introduction_100pct=ceiling_price(lead),
           max_extra_per_introduction_20pct=ceiling_price(lead/5))
    if series:
        return y,[{k:num(v) if isinstance(v,F) else v for k,v in entry.items()} for entry in ledger]
    return y

def historical(rate, share):
    y=rate*share
    first,_,joint=hurdles(10,SLOW,2)
    limit=first*M/y
    allpass=sum(a>=limit for a,b in rows)
    eligiblepass=sum(b>=limit for a,b in rows)
    both=sum(a>=limit and b>=limit for a,b in rows)
    costs=12*FIXED+SETUP+len(rows)*(40+40*SLOW)
    total=y*eligible/M
    drop=y*(eligible-largest)/M
    return dict(source_rate=num(rate,9),assumed_share=float(share),effective_ppm=num(y,9),
                needed_usd_batch_y1=minimum(limit),needed_usd_batch_joint=minimum(joint*M/y),
                needed_usd_month_y1=minimum(10*limit),needed_usd_all_starts_y1=minimum(120*limit),
                all_funds=allpass,eligible=eligiblepass,both=both,
                all_funds_only=allpass-both,eligible_only=eligiblepass-both,neither=len(rows)-allpass-eligiblepass+both,
                ten_start_month_equivalents=eligiblepass/10,
                hypothetical_one_use_51_cash_to_clients=num(total),hypothetical_one_use_51_gross_fees=num(GROSS*total),
                hypothetical_one_use_51_economic_y1=num(KEEP*total-costs),
                hypothetical_one_use_51_lose_largest_y1=num(KEEP*drop-costs),
                hypothetical_one_use_51_max_extra_per_100pct_intro_y1_only=ceiling_price((KEEP*total-costs-48000)/51))

def main():
    th=[]
    for n,h,lag in product([6,10],[FAST,SLOW],[2,4,6]):
        first,mature,joint=hurdles(n,h,lag)
        th.append(dict(starts_month=n,hours_batch=float(h),lag_months=lag,
                  starts_y1=12*n,matured_y1=(12-lag)*n,
                  cash_y1_cost=int(12*(55+40*n)),hours_y1=int(12*(4+n*h)+10),
                  cost_after_labor_y1=int(12*(FIXED+n*(40+40*h))+SETUP),
                  required_cash_mature=minimum(mature),required_cash_y1=minimum(first),
                  required_cash_before_joint_stress=minimum(joint),required_total_cash_y1=minimum(first*n*(12-lag))))
    grid=[case(*p) for p in product([6,10],[FAST,SLOW],[2,4,6],[1,5,10,25],[0,100,250,500,1000])]
    lookup=[dict(label=label,**historical(r,q)) for label,r in [
        ("Virginia 2002-04",va[0]),("Virginia 2005-06",va[1])]+[(f'Assumed {i}',F(i)) for i in [100,250,500,1000]] for q in [F(1),F(1,4)]]
    exposure=dict(one_use_rows=len(rows),all_funds=num(funds),eligible=num(eligible),
              eligible_pct=num(100*eligible/funds,5),
              largest_share_eligible_pct=num(100*largest/eligible,5),
              top_five_share_eligible_pct=num(100*sum(sorted((y for _,y in rows),reverse=True)[:5])/eligible,5),
              max_ten_start_months_at_any_yield=len(rows)/10,historical_cases=lookup)
    example_input={
        "previous_cash_assumption":(10,SLOW,2,6,1000),
        "virginia_illustration":(10,SLOW,2,10,va[1]),
        "weak":(10,SLOW,2,10,100),
        "promising":(10,SLOW,2,10,1000),
        "strongest":(10,SLOW,2,25,1000),
        "delayed":(10,SLOW,6,10,1000),
        "smaller":(6,SLOW,2,25,1000),
        "no_refund":(10,SLOW,2,10,0)}
    examples,ledger={},[]
    for label,inputs in example_input.items():
        ex,series=case(*inputs,series=True)
        if label=='previous_cash_assumption':
            # Earlier work specified only $6,000 in expected refunds inclusive of zeros.
            ex['spend_millions']=ex['cash_per_million_usd']=None
        examples[label]=ex
        ledger.extend(dict(scenario=label,**m) for m in series)
    assert examples['previous_cash_assumption']['economic_y1']==28520
    assert examples['previous_cash_assumption']['mature_month']==3535
    assert len(grid)==240 and len(ledger)==128
    assert all(v['both_hurdles']==(v['year_one_hurdle'] and v['joint_stress_mature']>=4000) for v in grid)
    assert all(v['eligible']<=v['all_funds'] for v in lookup)
    outputs={'Thresholds.csv':csv_text(th),'Scenarios.csv':csv_text(grid),'Exposure.csv':csv_text(lookup),'Monthly.csv':csv_text(ledger)}
    answer=dict(study="PIP-279",date_utc='2026-12-29',decision="Withhold paid leads and income claims. Audited service revenue exists, local incremental cash yield and volume remain unknown.",
        evidence="USD nominal, before local taxes. Service labor valued at $40 per hour. All operator cases hypothetical.",
        owners={"lead":"evidence_business","public_purchasers":"buyer","independent_challenge":"independent"},
        authority={"customer_access":False,"payment_authorized":False,"live_system_changes":False,"invested_usd":0,"outreach":0},
        observations={"verified_operator_income":None,"comparable_client_cash_yield":None,"service_customers_confirmed":0,"demonstrated_paid_lead_budget":None},
        model={"assumed_fee_pct":15,"deductions_pct_of_fee":25,"net_fee_pct":11.25,"hourly_labor":40,"setup_hours":10,"admin_hours_month":4,"fixed_dollars_month":55,"variable_dollars_start":40,
               "target_y1":48000,"target_month":4000,"required_joint_stress":"Half the fresh starts and half the cash per start. Price test keeps the same count of raw introductions."},
        issuer=issuers(),thresholds=th,exposure=exposure,examples=examples,
        sensitivity_counts={"combinations":len(grid),"annual_pass":sum(v['year_one_hurdle'] for v in grid),"annual_and_joint_pass":sum(v['both_hurdles'] for v in grid),
           "interpretation":"Deliberately selected scenarios. No frequency, probability or independent replications implied."},
        inputs_sha256={name:digest(name) for name in INPUTS},tables_sha256={name:sha256(x.encode('utf8')).hexdigest() for name,x in outputs.items()})
    outputs['Summary.json']=json.dumps(answer,indent=2,ensure_ascii=False,allow_nan=False)+'\n'
    for name,data in outputs.items():
        output(name,data)
    print(answer['sensitivity_counts'])
    print("Matched all output bytes." if '--verify' in sys.argv else "Created five local comparison files.")

if __name__=='__main__':
    main()
