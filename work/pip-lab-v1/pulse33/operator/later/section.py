"""Pinned supplementary evidence. Never converts research coverage into eligible sales."""
from pathlib import Path
from hashlib import sha256
from html import escape
import json
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[4]
OUTPUT=ROOT/'outputs/Pip-Pulse'

def checked(x):
    if not x:raise ValueError('Later evidence differs from signed-off study')
def record(p):
    return json.loads(p.read_bytes())
def sha(p):
    return sha256(p.read_bytes()).hexdigest()
def evidence():
    values={k:sha(HERE/k) for k in ('Monthly.json','Agreement.json','Sizes.json','TimeMachine.json',
                                    'Source.json','MarketStep.md','Review.md','Intraday.md','section.py')}
    checked(values['Agreement.json']=='4390768da9b0ae1941ce54eb00e546b6e5fe8ba7b66d910c063faac02bdbf03e')
    checked(values['Monthly.json']=='b67481c499ea3025a1f0c6e2d36a85af5dd0ef22300bf140b77105e87c027c81')
    checked(values['TimeMachine.json']=='6709ff383f69c45a8800ceac2247ec3156e5571b12cbc8934f4e0cc355a94fa2')
    checked(values['Sizes.json']=='b2c2a40eb44fff189baa19e949d28d94810978aca2c00d30da71228504d2875d')
    m=record(HERE/'Monthly.json')
    a=record(HERE/'Agreement.json')
    t=record(HERE/'TimeMachine.json')
    s=record(HERE/'Sizes.json')
    checked(a['best_at_5']==a['best_at_20']=='defensive' and a['positive_without_best']==[])
    checked(m['eligible_eight_sales']==m['orders']==t['orders']==s['orders']==0 and
            s['coverage']['exact_500000']==[3,4] and s['coverage']['macro_chief']==[2,3,4])
    checked([(r['native_cents'],r['reference_cents'])for r in s['tiers']]==[(40,50),(60,75),(80,100)])
    stock=sha(OUTPUT/'StockLab.html')
    releases=[p for p in HERE.glob('*/Published.json') if record(p).get('sha256')==stock]
    checked(len(releases)==1 and sha(releases[0].parent/'StockLab.html')==stock)
    published=record(releases[0])
    checked(show(published,values))
    us=record(HERE.parent/'paper/close/Release.json')
    checked(us['published_sha']==sha(OUTPUT/'MarketClose.html') and us['orders']==0)
    checked(a['verified_monthly_targets']==32 and a['month_results']==64 and a['reached_average']==0)
    return dict(asof='2026-12-30T21:24:00Z',verified=a['verified_monthly_targets'],rule_checks=a['month_results'],
                methods=len(m['accounts']),tested=len(m['months']),hits=m['accounts']['defensive']['5']['months_at_goal'],
                defensive={k:{field:value[field] for field in ['total_change','avg','without_best']} for
                           k,value in m['accounts']['defensive'].items()},
                previously_triggered=t['history']['triggered'],stop=t['mc']['p_stop'],target=t['mc']['p_target'],
                orders=0,prices_only=True,us_page=us['published_sha'],stock_page=stock,source=values)
def show(release,values):
    return (release.get('orders')==0 and release.get('research_only') is True and
            all(release['inputs'][k]==values[k]for k in ('Monthly.json','TimeMachine.json','Agreement.json','Source.json')))
def render(s,data,barrow,base):
    checked(data==evidence() and data['tested']==4 and data['methods']==8)
    marker='<details class="pu-details" id="stock-progress">'
    checked(s.count(marker)==1)
    lab=base+'operator/later/'
    r=data['defensive']['5']
    h=data['defensive']['20']
    m=data['tested']
    hits=data['hits']
    checks=barrow('Monthly choices',data['verified'],32,'Eight portfolios across four months. The reviewer used only information from earlier dates.')
    checks+=barrow('Account results',data['rule_checks'],64,'A second calculation matched both fee levels, every month and all eight starting portfolios.')
    checks+=barrow('$4,000 months',hits,m,'The strongest four-month result came from the defensive sectors. October was the best month.')
    block=f"""
<div class="pu-links" aria-label="Newest stock reports"><a href="../Pip-Pulse/StockLab.html">Compare eight portfolios ↗</a><a href="../Pip-Pulse/StockLab.html#intraday">SPY Time Machine ↗</a><a href="../Pip-Pulse/MarketClose.html">US movers ↗</a></div>
<details class="pu-details" id="amount-steps"><summary>What would move the $8 test? &nbsp; <span class="pu-badge">50¢ is a separate price check</span></summary>
<div class="pu-body">
<p class="pu-note"><b>Next point · 2 of 4.</b> Find the first fresh PumpSwap pool that Migration, Rug Guard and Macro Chief all approve. Verify the exact coin, pool, timing and votes twice. Macro Chief checks both prices at the planned size. The first match cannot be swapped for a later winner.</p>
<p class="pu-note"><b>Why the amounts differ.</b> In this example, the $8 plan sizes purchases at 40¢, 60¢ or 80¢ before costs. The 50¢ quote comes from a separate $10 reference. That reference cannot place orders. Three voters automatically decline during a disconnected review.</p>
<p class="pu-note"><b>Then 3 of 4.</b> The same case must show a 50¢ buy and a price for selling its exact minimum amount back. A different size cannot count. <b>For 4 of 4</b> check all costs, the 62¢ spending limit and recovery of at least 47.5¢ after fees before rent. No matching example has cleared those checks.</p>
<div class="pu-links"><a href="{lab}MarketStep.md">Check the amounts ↗</a><a href="{lab}Sizes.json">Replayed examples ↗</a></div></div></details>
<details class="pu-details" id="later-stock"><summary>Four later stock months &nbsp; <span class="pu-badge">Best average +${r['avg']:,.2f} per month</span></summary><div class="pu-body">
{checks}
<p class="pu-note"><b>August through November 2026.</b> Starting with a simulated $40,000, the defensive sectors gained ${r['total_change']:,.2f} after costs and ${h['total_change']:,.2f} under higher costs. Without October, the other three changes added up to a <em>${-r['without_best']:,.2f} loss</em> at standard costs. The earlier long study favored SPY. These four months are separate from the 34 longer comparisons.</p>
<p class="pu-note">Each fully filled progress bar above counts work checked. The same four months were used again for higher charges. No withdrawals or orders occurred.</p>
<div class="pu-links"><a href="../Pip-Pulse/StockLab.html">Try the fee comparison ↗</a><a href="{lab}Review.md">Read the numbers ↗</a><a href="{lab}Agreement.json">Independent check ↗</a></div></div></details>
"""
    return s.replace(marker,block+marker).replace('A 50¢ buy and resale still need verified prices.',
                    'Next, verify one fresh market with both risk approvals.').replace(
                    'Progress counts completed checks. The stock study is separate from the $8 goal.',
                    'Last timed stock reading. Progress counts checks completed, separately from the $8 goal.')
