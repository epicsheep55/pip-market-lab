"""Value separate hypothetical dollar exposures and retain every missing outcome."""
from fractions import Fraction as F
from pathlib import Path
from collections import Counter
import json,runpy
HERE=Path(__file__).resolve().parent
R=runpy.run_path(str(HERE/'rules.py'))
M=R['M']
need,digest,load,clock,accepted=(R[x]for x in ['need','digest','load','clock','accepted'])
FEES=(0,5,20)
def usd(x):
    if x is None:return None
    n=round(x*10**9)
    return ('-'if n<0 else '')+str(abs(n)//10**9)+'.'+str(abs(n)%10**9).zfill(9)
def book(ask,bid,bps):
    f=F(bps,10_000)
    qty=1/ask if ask is not None else None
    fee=f if qty else F(0)
    idle=F(8)-(1+fee if qty else 0)
    gross=qty*bid if qty and bid is not None else None
    charge=f*gross if gross is not None else None
    net=idle+gross-charge-8 if gross is not None else None
    end=F(8) if not qty else 8+net if net is not None else None
    return dict(idle_before_sale=usd(idle),entry_charge=usd(fee),gross_sale=usd(gross),
                exit_charge=usd(charge),net=usd(net),ending=usd(end),per_side_bps=bps)
def price(opening,closing,valid_span,slot,group,symbol):
    buy=sale=None
    x=y=None
    if opening is None:state='no observation'
    elif not symbol:state='no news pair'
    elif symbol not in accepted(opening['screen']):state='entry held'
    else:
        x=accepted(opening['screen'])[symbol]
        buy=F(x['ask'])
        need(buy>0 and opening['quote_page']['quotes'][symbol]['as']>=1,'Opening size')
        state='unpriced exit'
        if closing and valid_span and symbol in accepted(closing['screen']):
            y=accepted(closing['screen'])[symbol]
            need(clock(y['source_utc'])>clock(opening['seen']) and closing['quote_page']['quotes'][symbol]['bs']>=1,'Exit size or time')
            sale=F(y['bid'])
            state='priced'
    return {'period':slot,'group':group,'symbol':symbol,'status':state,
            'ask':x['ask']if x else None,'bid':y['bid']if y else None,
            'hypothetical_qty':str(1/buy)if buy else None,
            'model':[book(buy,sale,rate)for rate in FEES]}
def amounts(group,rate):
    f=F(rate,10000)
    net=[F(r['bid'])/F(r['ask'])*(1-f)-1-f for r in group if r['status']=='priced']
    return dict(per_side_bps=rate,positive=sum(x>0 for x in net),n=len(net),
                net_of_priced=usd(sum(net)) if net else None,
                net_of_all=usd(sum(net))if net and len(net)==len(group)else None,
                without_best_positive_of_priced=usd(sum(net)-max(F(0),max(net)))if net else None)
def packets():
    manifest=load(HERE/'Frozen.json')
    need(all(digest(HERE/n)==h for n,h in manifest['files'].items()),'Frozen inputs changed')
    inputs={}
    for k in R['SLOTS']:
        path=HERE/(k+'.json')
        if not path.exists():continue
        p=M['decode'](path.read_bytes())
        need(p['slot']==k and p['protocol']==digest(HERE/'Frozen.json') and p['orders']==0 and p['research_only']is True,
             'Unexpected data')
        need((HERE/(k+'.started')).read_text('ascii').strip()==p['started'],'Attempt record')
        inputs[k]=None if 'unavailable'in p else R['confirm'](p,k)
    return inputs
def score(inputs):
    rows=[]
    pairs=[]
    for k in 'abc':
        x,y=inputs.get(k+'1'),inputs.get(k+'2')
        span=(clock(y['seen'])-clock(x['seen']))if x and y else None
        ok=span is not None and 900*R['SEC']<=span<=1140*R['SEC']
        choice=x['selection']if x else {}
        leg=[]
        for side in ('news','control'):
            leg.append(price(x,y,ok,k,side,choice.get(side)))
        both=all(s['status']=='priced' for s in leg)
        diffs=[]
        if both:
            need(R['issuer'](leg[0]['symbol'])!=R['issuer'](leg[1]['symbol']),'Control issuer')
            a,b=[F(s['bid'])/F(s['ask']) for s in leg]
            diffs=[usd((a-b)*(1-F(r,10000)))for r in FEES]
        pairs.append({'period':k,'seen_open':x['seen']if x else None,'seen_close':y['seen']if y else None,
                      'interval_ns':span,'interval_valid':ok,'news_evidence':choice or None,
                      'priced_pair':both,'news_less_control_by_fee':diffs or None})
        rows.extend(leg)
        for name in R['FIXED']:rows.append(price(x,y,ok,k,'fixed',name))
    groups={}
    for group in ('news','control','fixed'):
        members=[r for r in rows if r['group']==group]
        groups[group]={'total':len(members),'counts':dict(Counter(x['status']for x in members)),
                        'costs':[amounts(members,h)for h in FEES]}
    return {'research_only':True,'orders':0,'eligible_orders':0,'cash_baseline_usd':'8.00',
            'realized_proceeds':None,'rates_bps':list(FEES),'matched_news_pairs':sum(y['priced_pair'] for y in pairs),
            'received':sorted(k for k,p in inputs.items() if p),'pairs':pairs,'groups':groups,'rows':rows}
def run():
    result=score(packets())
    result['sources']={k:digest(HERE/(k+'.json'))for k in R['SLOTS']if (HERE/(k+'.json')).exists()}
    return result
if __name__=='__main__':print(json.dumps(run(),sort_keys=True,indent=2))
