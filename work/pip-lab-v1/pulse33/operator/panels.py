"""Additional verified, dated market evidence for the standalone desktop copy."""
from pathlib import Path
from html import escape
from hashlib import sha256
from decimal import Decimal as D
from collections import Counter
import json
HERE=Path(__file__).resolve().parent
P=HERE/'paper'
def need(x):
    if not x:raise ValueError('Report evidence mismatch')
def get(path):
    return json.loads(path.read_bytes())
def digest(path):
    return sha256(path.read_bytes()).hexdigest()
def td(value,css=''):
    return '<td'+(' class="'+css+'"' if css else '')+'>'+escape(str(value))+'</td>'
def money(value,places=2):
    if value is None:return 'Unpriced'
    return ('−' if D(value)<0 else '')+'$'+format(abs(D(value)),f',.{places}f')
def table(headers,lines):
    return '<div class="tablebox"><table><thead><tr>'+''.join('<th>'+escape(k)+'</th>'for k in headers)+'</tr></thead><tbody>'+''.join('<tr>'+row+'</tr>' for row in lines)+'</tbody></table></div>'
def receipt():
    entry=get(P/'Selection.json')
    need(digest(P/'Selection.json')=='299545453c6ecaeaf7c8c16792bfabc91c87d2e9851aa9afd9c37ffd67b324c7')
    need(entry['orders']==0 and entry['news']['observed']==8 and entry['passed']==['AAPL','NVDA','AMZN','GOOGL','MSFT'])
    need(entry['picks']=={'all':'AAPL','tagged':'AAPL'})
    return entry
def prices(completed,tape):
    entry=receipt()
    contrast=get(P/'contrast/Result.json')
    need(contrast['groups']['movers']['passed']==0 and contrast['groups']['regular']['passed']==4 and contrast['news_rows']==8)
    need(contrast['input_sha256']==digest(P/'contrast/Observed.json'))
    board=get(P/'AppMovers.json')
    directory=get(HERE.parent/'dataset/app_types/Classification.json')
    need(directory['source_sha256']==digest(P/'AppMovers.json'))
    if completed:
        result=get(P/'Result.json')
        need(result['selection_sha256']==digest(P/'Selection.json') and result['orders']==0 and result['same_exposure'])
        data=[v for v in result['rows'] if v['selection']=='all']
        need(len(data)==6)
        labels={'capped':'$8 · 80¢ limit','one_dollar':'$8 · $1 test','large':'$40,000 · $3,900 target'}
        costs=[]
        for r in data:
            small=r['case']=='one_dollar'
            held=r['case']=='capped'
            pnl=D(r['net']) if r['net']is not None else None
            shade='neg' if pnl and pnl<0 else 'pos' if pnl and pnl>0 else ''
            costs.append(td(labels[r['case']])+td(str(r['per_side_bps']/100)+'%')+td('No purchase'if held else money(r['gross'],2))+
                         td('—'if held else money(r.get('fees'),6 if small else 2))+td(money(pnl,6 if small else 2),shade)+td(money(r['end'],6 if small else 2)))
        bid=money(data[-1].get('bid'))
        end=result['exit'][11:19]
        answer=f'<strong>Price to sell at {end} UTC · {bid}</strong><p>After 14 min 56 s, Apple had fallen $1.30 from our buy quote to the sell quote. The $8 case held cash. Its 80¢ limit falls below the $1 minimum. The $1 and $3,900 examples measure sensitivity to costs. Rates are assumptions applied each way. No orders were sent.</p>'
        answer+=table(('Account','Per side','Purchase','Total costs¹','Net result','Ending value'),costs)
        answer+='<p class="caption">¹ Modeled charges on the buy and sale. The net result also includes the bid and ask gap. These are separate examples. Do not add the rows.</p>'
    else:
        answer='<strong>Later price pending</strong><p>No outcome is available until the second predeclared check. The observed quotes do not establish a fill.</p>'
    cards=[]
    for label,value,blurb in [('Quotes returned','21 / 21','One venue · IEX'),('Price checks','5 / 18','3 listings under review'),('With a news tag','4 / 5','Trailing 24 hours'),('Distinct picks','1','AAPL in both screens')]:
        cards.append('<div><span class="cap">'+label+'</span><strong>'+value+'</strong><span>'+blurb+'</span></div>')
    content='''<article class="card block review-panel"><div class="between"><h2>How Apple passed the price screen</h2><span class="tag mint">17:38 UTC · IEX</span></div>
    <p>Apple had the narrowest gap between buying and selling. Limiting the search to stocks with a recent news mention picked Apple again. This checks trading costs. It cannot predict whether Apple will rise.</p>
    <div class="summary">'''+''.join(cards)+'''</div>
    <div class="decision"><div><span class="micro">Apple · observed ask</span><strong>$340.06</strong><p>Price to buy</p></div>
    <div><span class="micro">Break even · 0.05% per side</span><strong>$340.41</strong><p>Minimum whole-cent bid</p></div>
    <div><span class="micro">Break even · 0.20% per side</span><strong>$341.43</strong><p>Minimum whole-cent bid</p></div></div>'''+answer
    reasons={'passes screen':'Pass','over 5 seconds':'Older than 5 s','over 25 bp':'Wide gap','old':'Older than 90 s','instrument under review':'Listing review'}
    rows=[]
    for x in sorted(entry['rows'],key=lambda v:(entry['passed'].index(v['symbol']) if v['accepted'] else 99,v['symbol'])):
        symbol=x['symbol']
        cells=td(symbol)+td(reasons.get(x['reason'],x['reason']),'pos' if x['accepted']else'')
        cells+=td('—' if x['age_ms']is None else f"{x['age_ms']/1000:,.3f}")
        for side in ('bid','ask'):
            cells+=td('$'+x[side] if x[side]else '—')
        cells+=td(x['spread_bps'] or '—')+td(entry['news']['tags'][symbol])
        rows.append(cells)
    content+='<details><summary>View all 21 quotes and why some were held</summary><p>Pass requires an age of 5 seconds or less, a regular two-sided price and a gap of at most 0.25% of the midpoint. One basis point equals 0.01%. Rows show the first reason for exclusion. We truncate ages to the nearest lower millisecond. Gaps are rounded for display only.</p>'
    content+=table(('Ticker','Check','Age in seconds','Bid','Ask','Gap in bp','Tags'),rows)
    content+='</details><a class="quiet-link" href="../../work/pip-lab-v1/pulse33/opportunity/paper/opening/Review.md">Independent quote checks →</a> &nbsp; <a class="quiet-link" href="../../work/pip-lab-v1/pulse33/operator/paper/Review.md">Read the workflow review →</a></article>'
    listings={x['symbol']:x for x in contrast['rows']}
    sides=[]
    for side,title in [('gainers','Gainers'),('losers','Decliners')]:
        rows=[]
        for symbol in directory[side]['top_five']:
            m=next(x for x in board[side] if x['symbol']==symbol)
            r=listings[symbol]
            price=D(m['percent_change'])
            rows.append(td(symbol+(' *' if r['listing_flag']=='D' else ''))+td('$'+m['price'])+td(format(price,'+.2f')+'%','pos' if price>0 else 'neg')+td(format(D(r['spread_bps'])/100,'.2f')+'%'))
        sides.append('<div><h3>'+title+'</h3>'+table(('Ticker','Price','Move','IEX gap'),rows)+'</div>')
    content+='''<article class="card block"><div class="between"><h2>Could Pip trade the biggest moves?</h2><span class="tag amber">0 of 10 passed on IEX</span></div>
    <p>Alpaca ranked shares at 17:34 UTC by change from the previous close. At 17:40 UTC we checked new buy and sell prices. Only one of those ten quotes was under five seconds old. All ten gaps exceeded 0.25%. Four of the 18 comparison stocks passed in the same check.</p>
    <div class="leaderboards">'''+''.join(sides)+'''</div>
    <p class="caption">Prices and changes come from the earlier consolidated ranking. Gaps come from the later IEX check and include stale quotes. Shares include depositary shares. We excluded rights and warrants. An asterisk marks a Nasdaq listing deficiency.</p>
    <div class="notice">Cycurion showed a $1.76 ask and a $1.64 bid. Paying the ask and selling immediately at the bid would cost 6.82% of the purchase before fees, if both prices were available.</div>'''
    if tape:
        x=get(P/'tape/Report.json')
        need(x['orders']==0 and x['input_sha256']==digest(P/'tape/Quotes.json'))
        g=x['groups']
        need(x['complete'] and x['returned']==56 and x['asof']=='2026-12-30T17:40:08Z' and g['movers']['either_pass']==[])
        need(len(g['regular']['iex_pass'])==5 and len(g['regular']['sip_pass'])==7 and set(g['regular']['sip_pass'])-set(g['regular']['iex_pass'])=={'AMD','MSFT'})
        need(g['movers']['sip']=={'missing':5,'wide':5})
        content+='<h3 class="tape-title">Same second, two feeds</h3><p>We compared the five seconds ending at 17:40:08 UTC. IEX had usable prices for 5 of 18 regular stocks. The combined US feed had 7, adding AMD and Microsoft. Neither feed cleared any of the 10 movers.</p>'
        content+='<p>On the combined feed, 5 movers had no quote in that window and 5 had a gap above 0.25%. We could only see these records later. The earlier screen used the latest IEX quotes as they arrived, 0.92 seconds after this cutoff.</p>'
    content+='<a class="quiet-link" href="../../work/pip-lab-v1/pulse33/robustness/contrast/Review.md">Check the comparison →</a> &nbsp; <a class="quiet-link" href="../../work/pip-lab-v1/pulse33/operator/paper/Report.md">See the market news →</a></article>'
    return content
def issuer():
    r=receipt()
    hits={k:v for k,v in r['news']['tags'].items()if v}
    need(hits=={'AAPL':2,'MSFT':2,'NVDA':1,'ONCY':1,'GOOG':1,'AMZN':1})
    return '''<article class="card block"><div class="between"><h2>Alpaca news tags</h2><span class="tag mint">8 records · Fiscal.ai</span></div>
    <p>At 17:38 UTC, the entry check returned eight articles across six tickers. Only one was published during the current US session. Apple’s two items predated the open. A mention alone provides no directional forecast.</p>
    <div class="hits">'''+''.join(f'<span>{s} <b>{v}</b></span>' for s,v in sorted(hits.items(),key=lambda kv:(-kv[1],kv[0])))+'''</div>
    <p>GOOG and GOOGL stay separate. No article was tagged to the ten movers in the 17:40 check. The provider can miss company announcements. The original issuer archive below has different sources and dates.</p>
    <a href="../../work/pip-lab-v1/pulse33/routing/paper/Review.md" class="quiet-link">View publication checks →</a></article>'''
def depth():
    d=get(HERE.parent/'execution/depth/Result.json')
    rows=[x for x in d['cases'] if x['capital_usd']=='40000.00' and x['mode']=='depth']
    need(len(rows)==4 and all(x['full_exits']==3 for x in rows))
    lines=[td(str(x['allocation_pct'])+'%')+td(format(D(x['fee_bps_each_side'])/100,'.2f')+'%')+td(money(x['entry_debit_usd']))+td(money(x['exit_credit_usd']))+td(money(x['portfolio_pnl_usd']),'neg') for x in rows]
    return '''<article class="card block"><div class="between"><h2>Crypto · New 16-minute test</h2><span class="tag gray">17:19 → 17:35 UTC</span></div>
    <p>A separate Bitstamp sample had enough size at the best bid for three hypothetical sales. Deeper prices added no quantity. Each row starts with $40,000 before trading. The $8 case stayed in cash because each purchase required $10.</p>'''+table(('Allocation ceiling','Per side','Entry debit','Sale credit','Net result'),lines)+'''<p>The full allocation used about 72% of cash because the displayed SOL ask limited the purchase. The two missing sale prices from the earlier test remain unresolved.</p><a class="quiet-link" href="../../work/pip-lab-v1/pulse33/execution/depth/Review.md">Review the second sample →</a></article>'''
