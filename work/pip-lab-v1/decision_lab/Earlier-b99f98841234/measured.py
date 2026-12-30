"""Read only the post-observation checked summaries and close their ledgers."""
from readouts import *
from datetime import datetime, timezone
CLOCKS=[20,40,60,80,100,120]
COINS='ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP'.split()
STRATEGIES=['Separate','Joint','Fixed']
TICKERS=STRATEGIES+['Hold','SOL','Cash']

def compact(summary,sales,windows,upper):
    if not summary['primary_available']:
        require(not sales and not windows and not upper and bool(summary['missing']),'invalid incomplete result')
        return {'available':False}
    require(len(windows)==54 and len(upper)==216,'incomplete cases')
    out={'available':True,'cases':{}}
    for c in ('standard','stress','low'):
        case=summary['cases'][c]
        g=out['cases'][c]={'decisions':[], 'controls':{},'positive':case['positive_upper_bounds'],'windows':case['possible_windows'],'maximum':case['max_upper_net']}
        totals={}
        for m in TICKERS:
            rows=[r for r in sales if r['cost']==c and r['mode']==m]
            a=case[m]
            if a is None:
                require(not rows and m=='SOL' and 'SOL'in summary['missing'],'unpriced')
                g['controls'][m]=None
                continue
            totals[m]=CASH
            val=[int(r['net'])for r in rows]
            require(a['final']==CASH+sum(val) and a['net']==sum(val)==a['gross']-a['fees'],'totals')
            require(a['sales']==len(val) and a['wins']==sum(n>0 for n in val) and a['less_top']==sum(val)-max(val,default=0),'count')
            g['controls'][m]=copyrow(a,'final sales wins net fees gross less_top')
        bounds=[]
        for t in CLOCKS:
            detail={'utc':'%02d:%02d'%(20+t//60,t%60),'move':{},'net':{},'exits':{}}
            for m in STRATEGIES:
                r=single(windows,cost=c,mode=m,window=str(t))
                candidates=r['selected'].split()
                require(len(candidates)==(3 if int(r['positive'])>=6 else 0)and set(candidates)<=set(COINS),'rank')
                if m==STRATEGIES[0]:
                    detail.update(positive=int(r['positive']),selected=candidates,opened={})
                require(detail['selected']==candidates and detail['positive']==int(r['positive']),'choices')
                x=[s for s in sales if s['cost']==c and s['mode']==m and s['window']==str(t)]
                total=sum(int(s['net'])for s in x)
                totals[m]+=total
                detail['opened'][m]=int(r['buys'])
                require(len(x)==int(r['buys']) and total==int(r['change']) and totals[m]==int(r['balance']),'clock settlement')
                detail['net'][m]=total
                times=detail['exits'][m]={}
                for item in x:
                    k=item['name']
                    require(k in candidates and k not in times and t+1==int(item['entry'])<=int(item['exit'])<=t+20,'entry and exit')
                    require(int(item['gross'])-int(item['fees'])==int(item['net']),'sale cost')
                    times[k]=[int(item['exit'])-t,item['reason'],int(item['net'])]
            for k in COINS:
                v=int(single(upper,cost=c,window=str(t),name=k)['net'])
                for m in STRATEGIES:
                    sale=detail['exits'][m].get(k)
                    require(sale is None or sale[-1]<=v,'impossible sale')
                detail['move'][k]=v
                bounds.append(v)
            g['decisions'].append(detail)
        for m in STRATEGIES:require(totals[m]==case[m]['final'],'carry')
        require(sum(x>0 for x in bounds)==g['positive']and max(bounds)==g['maximum'],'bound')
        require(sum(any(x>0 for x in a['move'].values())for a in g['decisions'])==g['windows'],'window bound')
    return out
def six():
    require(datetime.now(timezone.utc)>=datetime(2026,12,28,22,26,tzinfo=timezone.utc),'observations still open')
    q=data('next_six','Results.json')
    return compact(q,*(data('next_six',f+'.csv',q['files'])for f in ['Sales','Windows','Upper']))
