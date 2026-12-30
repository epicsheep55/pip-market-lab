"""Reconcile the four-stock illustration with simultaneous bid/ask pairs, without news selections."""
from pathlib import Path
from fractions import Fraction as F
import runpy,sys,json
HERE=Path(__file__).resolve().parent
S=runpy.run_path(str(HERE/'score.py'))
A=runpy.run_path(str(HERE.parents[2]/'costs/attribution/attribution.py'))
need,usd=S['need'],S['usd']

def check(score,packets,costs):
    need(score['sources']==costs['file_sha256'] and costs['orders']==score['orders']==0
         and costs['news_pairs_included']==costs['capped_purchases']==costs['actual_fills']==0,'Different study')
    summary=costs['fixed']
    figures=summary['priced_subset_usd']
    rows=[r for r in score['rows']if r['group']=='fixed'and r['status']=='priced']
    need(len(rows)==summary['priced'] and len(rows)>0,'Different subset')
    movements=F(0)
    gaps=F(0)
    fee_values={bps:F(0) for bps in score['rates_bps']}
    for r in rows:
        left,right=[packets[r['period']+suffix]['quote_page']['quotes'][r['symbol']]for suffix in ('1','2')]
        prices=[F(str(q[name]))for q in (left,right)for name in ('bp','ap')]
        bid,ask,sale,later_ask=prices
        need(0<bid<=ask==F(r['ask']) and 0<sale==F(r['bid'])<=later_ask,'Prices differ')
        # Dollar amount of the share of both spreads we cross at a fixed quantity.
        half=(ask-bid+later_ask-sale)/(2*ask)
        raw=sale/ask-1
        gaps+=half
        movements+=raw+half
        for rate in fee_values:fee_values[rate]+=F(rate,10000)*(1+sale/ask)
    need(usd(movements)==figures['midpoint'],'Midpoint')
    need(abs(gaps-F(figures['opening_half'])-F(figures['closing_half']))<=F(1,10**9),'Quoted spread')
    result={'orders':0,'research_only':True,'n':len(rows),'sources':score['sources'],
            'midpoint_usd':usd(movements),'gap_cost_usd':usd(gaps),'assumptions':{}}
    for m in score['groups']['fixed']['costs']:
        rate=m['per_side_bps']
        alt=figures['per_side_bps'][str(rate)]
        charge=fee_values[rate]
        need(usd(charge)==alt['charges'] and
             usd(movements-gaps-charge)==alt['net']==m['net_of_priced'] and
             alt['positives']==m['positive'] and m['n']==len(rows),'Attribution and result differ')
        need(m['net_of_all']is None if len(rows)<12 else m['net_of_all']==m['net_of_priced'],'Incomplete total')
        result['assumptions'][str(rate)]={'extra_cost_usd':usd(charge),'net_usd':alt['net']}
    return result
def run(first=False):
    packets=S['packets']()
    recorded=S['run']()
    if first:packets={k:packets[k]for k in ('a1','a2','b1','b2')}
    score=S['score'](packets)
    score['sources']={k:recorded['sources'][k] for k in packets}
    need(set(packets)==(set(A['FIRST']) if first else set(A['FIRST'])|{'c2'}),'Expected retained observations')
    need(not (HERE/'c1.json').exists() and not (HERE/'c1.started').exists(),'Recheck opening')
    if not first:need((HERE/'Gap.md').is_file() and not score['pairs'][2]['interval_valid'],'Missing interval explanation')
    return check(score,packets,A['run'](first))
if __name__=='__main__':
    need(sys.argv[1:]in ([],['first']),'Scope')
    print(json.dumps(run(bool(sys.argv[1:])),sort_keys=True,indent=2))
