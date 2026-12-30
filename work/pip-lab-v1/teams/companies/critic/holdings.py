"""SPDR S&P 500 ETF Trust, audited September 30, 2025 inventory. USD. No live data."""
from pathlib import Path
from decimal import Decimal as D
from fractions import Fraction as Q
import sys
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import reconcile as v
import check
source="https://www.sec.gov/Archives/edgar/data/884394/000119312526023648/d935960d497.htm"
nav=680289277221
values={'NVDA':54283672893,'GOOGL':16861146159,'GOOG':13560859129}
sizes={'NVDA':290940470,'GOOGL':69358890,'GOOG':55679980}
investments=680219847000
assets_other_net=69430221
assert investments+assets_other_net==nav
def formatted(q):
    p=Q(q)*100/40_000
    return dict(USD=check.display(q,9),pct=check.display(p,9),rounded_USD=check.display(q,2),rounded_pct=check.display(p,2))
def evaluate():
    results={}
    for label,s,d,liquid in [('A',40000,0,0),('B',32000,4000,0),('C',32000,3100,1800)]:
        assert s+2*d+liquid==40000
        q={symbol:s*Q(values[symbol],nav)+(d if symbol!='GOOG' else 0)for symbol in values}
        together=sum(q.values())
        google=q['GOOGL']+q['GOOG']
        other=s*(1-Q(sum(values.values()),nav))
        assert together+other+liquid==40000
        assert together==2*d+s*Q(sum(values.values()),nav)
        loss=together*Q(3,10)
        alternative=liquid+2*d*Q(7,10)+s*Q(nav*10-3*sum(values.values()),nav*10)
        assert alternative==40_000-loss
        q.update(Alphabet=google,combined=together,other_SPY_net_assets=other,cash=Q(liquid),loss_magnitude=loss,stressed_final=alternative)
        results[label]=dict(allocations={'SPY':s,'NVDA':d,'GOOGL':d,'cash':liquid},outcomes={k:formatted(u) for k,u in q.items()})
    return dict(script=check.sha(Path(__file__).read_bytes()),total_matches=len(results),as_of='2025-09-30',
        reference=source,net_assets_USD=nav,schedule_market_values_USD=values,reference_share_counts=sizes,scenarios=results)
if __name__=='__main__':v.save('Holdings.json',evaluate())
