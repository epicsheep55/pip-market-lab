"""Compare named research assumptions before scanning. No broker or account imports."""
from decimal import Decimal as D
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
PLAN=HERE.parents[4]/'trader'/'config.json'
# Only the public planning fields used in this dated comparison.
EXPECTED={'budget':500,'cash_buffer_pct':10,'max_position_pct':75,
          'max_order_usd':400,'min_order_usd':5,'fractional':False,
          'paper':True,'broker':'alpaca','allow_margin':False,'allow_short':False}
RESEARCH=D('8.00')
CAP=D('0.10')
FLOOR=D('1.00')

def unique(items):
    if len({k for k,_ in items})!=len(items):
        raise ValueError('Ambiguous plan field')
    return dict(items)

def compare(plan,ask):
    if type(plan)is not dict or any(type(plan.get(k)) is not type(v) or plan[k]!=v
                                   for k,v in EXPECTED.items()):
        raise ValueError('Stock model differs from the reviewed assumptions. Reconcile before use.')
    if type(ask)is not D or not ask.is_finite() or not D('0.000001')<=ask<=D('10000000'):
        raise ValueError('Positive finite example price needed')
    def room(value):
        return min(value*(100-plan['cash_buffer_pct'])/100,
                   value*plan['max_position_pct']/100,D(plan['max_order_usd']))
    limit=RESEARCH*CAP
    minimum=D(plan['min_order_usd'])
    return {'research_only':True,'orders':0,'execution_allowed':False,'eligible_for_paper_order':False,
            'capital_usd':format(RESEARCH,'.2f'),'total_cost_ceiling_usd':format(limit,'.2f'),
            'fractional_minimum_usd':format(FLOOR,'.2f'),
            'below_venue_minimum_before_costs':limit<FLOOR,
            'legacy':{'paper_example_usd':plan['budget'],'floor_usd':plan['min_order_usd'],
                      'fractional':plan['fractional'],'hypothetical_room_on_8_before_pip_usd':format(room(RESEARCH),'.2f'),
                      'hypothetical_room_on_500_before_pip_usd':format(room(D(plan['budget'])),'.2f'),
                      'minimum_shares_at_example':int((minimum/ask).to_integral_value(rounding='ROUND_CEILING')),
                      'example_ask_usd':str(ask),
                      'whole_share_room_at_pip_cap_before_fees':int(min(room(RESEARCH),limit)//ask)},
            'holds':['Different stock plan and research budgets','80 cents below documented fractional minimum',
                     'Legacy minimum is $5 and whole shares only','No brokerage execution in this research tool']}

def check():
    data=json.loads(PLAN.read_bytes(),object_pairs_hook=unique)
    return compare({k:data.get(k)for k in EXPECTED},D('340.06'))

if __name__=='__main__':
    print(json.dumps(check(),indent=2,sort_keys=True))
