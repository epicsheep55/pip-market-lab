"""Select verified USD figures for the owner without changing simulated choices."""
from pathlib import Path
import csv,json
from decimal import Decimal as D
from hashlib import sha256
ROOT=Path(__file__).resolve().parent
ledger=ROOT/'ledger'
def load(name):
    with (ledger/name).open(encoding='utf8',newline='') as f:
        return list(csv.DictReader(f))
def save(name,rows):
    with (ROOT/name).open('x',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
def proof():
    receipt=json.loads((ledger/'Receipt.json').read_text('ascii'))
    for name,h in receipt['sha256'].items(): assert sha256((ledger/name).read_bytes()).hexdigest()==h
    agreement=json.loads((ROOT/'review/Agreement.json').read_text('ascii'))
    assert agreement['verified']['ledger/Results.json']==receipt['sha256']['Results.json']
    assert not agreement['passive_differences']
    by={(r['case'],r['period']):r for r in load('AccountsUSD.csv')}
    om={(r['case'],r['test']):r for r in load('OmissionsUSD.csv')}
    output=[]
    for bp in [10,0,40]:
        for slots in [1,3]:
            case=f'{slots}/{bp}/retain'
            for p in ['year','following','sixteen','partial']:
                row=by[case,p]
                pay=by[f'{slots}/{bp}/pay',p]
                count=row['full_months']
                omit=lambda k:om.get((case,count+'/'+k),{}).get('net')
                assert D(pay['settled'])-D(pay['start_settled'])+D(pay['paid'])==D(pay['net'])
                assert D(row['net'])==D(row['settled'])-D(row['start_settled'])
                assert D(row['settled'])==D(row['free_cash'])+D(row['open_debits'])
                assert (p=='partial')==(not row['average'] and not row['target'])
                if p!='partial':
                    assert 4000*int(count)==D(row['target'])
                    assert D(row['monthly_difference'])<0 and D(row['goal_difference'])<0
                    assert int(row['goal_months'])==0
                    assert D(pay['unpaid'])==D(row['target'])-D(pay['paid'])
                    assert int(pay['full_payouts'])==0
                output.append(dict(max_positions=slots,extra_adverse_bp_each_side=bp,taker_bp_each_side=10,period=p,
                                    from_utc=row['from_utc'],until_utc_exclusive=row['until_utc_exclusive'],months=count,
                                    closed_gain=row['net'],average_per_full_month=row['average'],gain_minus_goal=row['goal_difference'],
                                    average_minus_4000=row['monthly_difference'],settled_end=row['settled'],cash_end=row['free_cash'],
                                    open_at_cost=row['open_debits'],marked_end=row['marked'],goal_months=row['goal_months'],negative_months=row['loss_months'],
                                    closed_positions=row['sales'],wins=row['wins'],stop_exits=row['stops'],exit_over_cap=row['exit_over'],zero_interest_cash_gain=0,
                                    initial_all_in_SOL_budget=slots*3100,passive_gain=row['sol_net'],passive_endpoints_within_limit=row['sol_qualified'],
                                    without_best_sale=omit('trade'),without_best_month=omit('month'),payout_case_gain=pay['net'],payout_case_distributed=pay['paid'],
                                    payout_case_shortfall=pay['unpaid'],payout_case_full_months_paid=pay['full_payouts'],payout_case_settled_end=pay['settled'],
                                    payout_case_cash_end=pay['free_cash'],payout_case_exit_over_cap=pay['exit_over']))
    save('ComparisonUSD.csv',output)
    caps=[]
    sales=load('SalesUSD.csv')
    for (case,p),r in by.items():
        if p!='all': continue
        rows=[s for s in sales if s['case']==case]
        b=next(s for s in rows if s['over']=='True')
        prev=[s for s in rows if s['exit']<b['exit']]
        assert sum(D(s['net']) for s in prev)==D(r['strict_prior_net'])
        assert b['exit_utc']==r['strict_earliest_block']
        assert D(b['quantity'])*D(b['sell'])==D(r['strict_earliest_gross'])>D(r['strict_earliest_limit'])
        assert D(b['exit_turnover'])/100==D(r['strict_earliest_limit'])
        caps.append(dict(case=case,first_exit_exceeding_cap=b['exit_utc'],asset=b['symbol'],original_base_units=b['quantity'],
                         gross_sale_value=r['strict_earliest_gross'],previous_hour_turnover=b['exit_turnover'],cap=r['strict_earliest_limit'],
                         completed_before_hour=len(prev),prior_net=r['strict_prior_net'],strict_endpoint='unresolved'))
    save('FirstBlockUSD.csv',caps)
    print('Verified',len(output),'period comparisons and',len(caps),'unresolved strict sale endpoints')
if __name__=='__main__':proof()
