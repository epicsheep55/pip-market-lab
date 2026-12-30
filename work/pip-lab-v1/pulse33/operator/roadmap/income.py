"""Pinned results for the historical income comparison on the roadmap. No trading."""
from pathlib import Path
from decimal import Decimal as D
from hashlib import sha256
import json,sys

HERE=Path(__file__).resolve().parent
PULSE=HERE.parents[1]
SOURCES={
 'ideas':'a4b2cfc48ad924207c478e8a4d752f185b3ee3d5d8164fa794457ae119f9c5c1',
 'robustness':'db370e3aca09244930ee95b479200c672df440eedc2bd28b6eefbe80e0a180af',
 'evidence50/roadmap':'f237f618ba3a08573fee7481a9c8bb7f5d17cfa4a8dc230ae625cd07adda4643'}
def need(ok,label):
    if not ok:raise ValueError(label)
def checked(name):
    b=(PULSE/name/'Result.json').read_bytes()
    need(sha256(b).hexdigest()==SOURCES[name],'Different result for '+name)
    return json.loads(b,parse_float=D)
def cases():
    stats=checked('evidence50/roadmap')
    need(stats['formal_score']==[[1,4],[0,1],[0,1],[0,100],[0,4],None],'Reconcile main milestones')
    usd=stats['usd']
    stock=checked('ideas')
    crypto=checked('robustness')
    need(stock['orders']==crypto['orders']==0 and stock['research_only']is crypto['research_only'] is True,'Separate research')
    need(usd['targets']==dict(cash=8,completed=34,first12=0,overall=0,subsequent=0,withheld=2),'Scenario definitions')
    out={'counts':usd['targets'],'orders':0,'simulation':True,'source_sha256':SOURCES}
    for mode in ('standard','standard_late','stress'):
        sample=stock['accounts']['40000'][mode]
        row=sample['strategy']
        m=usd['stock'][mode]
        n=m['months']
        need(row['months_at_least_4000']==m['months_at_4000'],'Monthly threshold')
        def summary(r):
            avg=(D(r['cash'])-40000)/n
            need(abs(avg-r['average_monthly_net'])<D('0.00001'),'Dollar reconciliation')
            return {'mean':format(avg,'.2f'),'final':format(r['cash'],'.2f'),
                'drawdown':format(r['drawdown_pct'],'.2f'),'loss_months':r['losing_months']}
        out[mode]={'months':n,'at_target':m['months_at_4000'],'strategy':summary(row),'spy':summary(sample['spy'])}
        need(out[mode]['strategy']['mean']==m['overall_mean'],'Average')
    need([out[k]['months']for k in ('standard','stress','standard_late')]==[126,126,66],'Period')
    return out
def panel(row,link):
    data=cases()
    standard,stress,late=(data[key]for key in ('standard','stress','standard_late'))
    counts=data['counts']
    def usd(amount):return '${:,.2f}'.format(D(amount))
    def month(side,price,fee):
        seq=side['strategy']
        return row(price,side['at_target'],side['months'],
          f'{side["at_target"]/side["months"]:.1%} of months hit the goal. Average gain of {usd(seq["mean"])} per month, with {seq["loss_months"]} losing months. Modeled cost of $1 plus {fee} each way.')
    track=row('Full tests at target',counts['overall'],counts['completed'],'Stock and crypto cases averaging at least $4,000 per month over the full test.')
    stocks=month(standard,'Months at target','0.05%')+month(stress,'With higher costs','0.20%')
    a=standard['strategy']
    b=standard['spy']
    return f'''<div class="pip-update" id="income-study" aria-label="Historical income comparison" role="region">
<details id="income-evidence" class="pu-details"><summary>Growth from $40,000 &nbsp; <span class="pu-badge">{counts['overall']} of {counts['completed']} completed tests averaged $4,000 a month</span></summary>
<div class="pu-body">{track}
<p class="pu-note"><b>$40,000 simulated starting value.</b> The two studies have {counts['completed']-counts['cash']} completed investment cases and {counts['cash']} cash comparisons. Dates overlap. Two more crypto cases lacked a final value. Crypto assumes 1 USDT equals $1. The fractions describe past results and cannot predict success.</p>
<p class="pu-note"><b>How often did a single month gain $4,000?</b> The four-sector stock strategy reinvested gains from January 2016 through June 2026. Both rows use those same months.</p>
{stocks}
<p class="pu-note"><b>A simple comparison.</b> At standard costs, holding the S&amp;P 500 fund SPY averaged {usd(b['mean'])} a month. Its largest drop from a peak was {b['drawdown']}%, compared with {a['drawdown']}% for the four sectors. With a fresh January 2021 start, the four sectors averaged {usd(late['strategy']['mean'])} over {late['months']} months versus {usd(late['spy']['mean'])} for SPY. The four sectors reached $4,000 in {late['at_target']} of those months.</p>
<p class="pu-note">Monthly changes include the value of unsold investments. No withdrawals or taxes were modeled. These simulations count for zero sales in the $8 test.</p>
<div class="pu-links"><a href="{link}ideas/Review.md">Stock study ↗</a><a href="{link}robustness/Review.md">Crypto study ↗</a><a href="{link}evidence50/roadmap/Review.md">Evidence check ↗</a></div>
</div></details></div>'''

if __name__=='__main__':print(json.dumps(cases(),indent=2,sort_keys=True,allow_nan=False))
