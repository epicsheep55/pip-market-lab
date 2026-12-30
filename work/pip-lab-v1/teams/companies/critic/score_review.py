"""Independent test of the published table and capital examples. All prices are invented."""
import csv,io,json,sys
from pathlib import Path
from fractions import Fraction as Q
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import reconcile as v
from check import sha,inputrows,cash,shares
PINS={'Scale.json':'17e7fb326f7c6f4d58084d535a57861e753fb504a2bf2cff7dbba6f45d012fea',
      'Checks.csv':'39fb9f108abedec309692303eb1aaae521eb135c77e7d9a050521123e2032875'}
def load(name):
    b=(here.parent/name).read_bytes()
    assert sha(b)==PINS[name]
    return b.decode('utf-8')
def growth(new,old):return (Q(new,old)-1)*100
def within(eight_places,x):
    return abs(Q(eight_places)-x)<=Q(1,200_000_000)
def table():
    # Rechecked independently against the primary platform, advertising and sales concentration notes.
    demand={'NVDA':{2024:(47525,'13'),2025:(115186,'12|11|11'),2026:(193737,'22|14')},
            'GOOGL':{2023:(237855,''),2024:(264590,''),2025:(294691,'')}}
    values=v.readpin()
    rows=inputrows()
    checked=set()
    n=0
    for obs in csv.DictReader(io.StringIO(load('Checks.csv'))):
        key=(sym,fy)=obs['ticker'],int(obs['year'])
        r,p,d=rows[key],rows[sym,fy-1],values[key]
        assert key not in checked
        checked.add(key)
        m,m0=Q(r['operating'],r['revenue']),Q(p['operating'],p['revenue'])
        category,pcts=demand[sym][fy]
        ref=dict(ticker=sym,year=fy,end=r['fiscal_end'],filed=r['filed'],source=r['filing'],
                 revenue=r['revenue'],operating_income=r['operating'],earnings=r['net'],
                 cfo=r['operations_cash'],capex=r['invested_cash'],sbc=r['compensation'],
                 shares_as_filed=r['diluted_as_filed'],normalized_shares=shares(r),cash_proxy=cash(r),
                 revenue_gate=int(d['sales_up']),margin_gate=int(d['margin_held']),
                 cash_gate=int(d['cash_per_share_positive_and_up']),annual_gate=int(d['financials_pass']),
                 price_checked=0,status='UNPRICED' if d['financials_pass'] else 'BUSINESS_MISS',
                 dependency='Data Center' if sym=='NVDA' else 'Google advertising',
                 dependency_sales=category,direct_customer_shares_pct=pcts)
        dec=dict(revenue_yoy_pct=growth(r['revenue'],p['revenue']),operating_margin_pct=100*m,
                 prior_operating_margin_pct=100*m0,margin_change_bp=10000*(m-m0),
                 earnings_yoy_pct=growth(r['net'],p['net']),net_margin_pct=Q(100*r['net'],r['revenue']),
                 cfo_yoy_pct=growth(r['operations_cash'],p['operations_cash']),
                 capex_yoy_pct=growth(r['invested_cash'],p['invested_cash']),
                 capex_to_cfo_pct=Q(100*r['invested_cash'],r['operations_cash']),
                 cash_yoy_pct=growth(cash(r),cash(p)),cash_margin_pct=Q(100*cash(r),r['revenue']),
                 cash_normalized_change_pct=growth(cash(r)*shares(p),cash(p)*shares(r)),
                 sbc_to_revenue_pct=Q(100*r['compensation'],r['revenue']),
                 shares_yoy_pct=growth(shares(r),shares(p)),dependency_sales_pct=Q(100*category,r['revenue']))
        cents=dict(original_price=d['illustrative_as_filed_price']['max_cents'],
                   normalized_price=d['illustrative_normalized_price']['max_cents'])
        assert not(set(ref)&set(dec) or set(ref)&set(cents) or set(dec)&set(cents))
        assert set(ref)|set(dec)|set(cents)==set(obs),(set(obs)-(set(ref)|set(dec)|set(cents)))
        for name,x in ref.items():
            assert str(x)==obs[name],(key,name,x,obs[name])
        for name,x in dec.items():
            assert within(obs[name],x),(key,name,x,obs[name])
        for name,x in cents.items():
            assert x==100*Q(obs[name])
        n+=len(obs)
    assert checked=={k for k,y in values.items() if 'financials_pass' in y}
    return n
def capital():
    data=json.loads(load('Scale.json'))
    initial=40000
    goal=12*4000
    assert Q(data['start'])==initial and Q(data['goal'])==goal and Q(data['required_end'])==initial+goal
    r=Q(data['equal_monthly_rate_if_reinvested_pct'])/100
    tol=Q(1,200_000_000*100)
    assert initial*(1+r-tol)**12<=initial+goal<=initial*(1+r+tol)**12
    expected=100*(Q(1)+Q(data['cash_per_share_increase_pct'],100))*Q(data['closing_multiple'],data['opening_multiple'])-100
    assert Q(data['hypothetical_price_change_pct_excluding_distributions_and_costs'])==expected==-28
    scenarios=[]
    for obs,(k,stake) in zip(data['illustration'],[(1,initial),(1,3100),(2,3100)],strict=True):
        invested=k*stake
        assert obs['count']==k and Q(obs['each_used_pct'])==Q(stake*100,initial)
        assert Q(obs['capital_deployed'])==invested and Q(obs['gain_if_doubled_net'])==invested
        assert Q(obs['shortfall_if_doubled_net'])==goal-invested
        assert within(obs['net_return_on_deployed_pct'],Q(goal*100,invested))
        assert (initial-invested)+invested*(1+Q(goal,invested))==initial+goal
        scenarios.append({'dollars_deployed':invested,'required_return_fraction':str(Q(goal,invested)),
                          'double_net_terminal':initial+invested,'miss_if_doubled':goal-invested})
    return scenarios
if __name__=='__main__':
    assert v.verify_series()==json.loads((here/'Sources.json').read_bytes())
    n=table()
    receipts=capital()
    v.save('Score.json',dict(checks_csv_cells=n,capital_cases=receipts,inputs=PINS,
        independent_source_comparison=sha((here/'Sources.json').read_bytes()),
        score_script=sha(Path(__file__).read_bytes()),mismatches=0))
    print(n,receipts)
