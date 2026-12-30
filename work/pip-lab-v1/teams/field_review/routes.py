"""Reconstruct every route branch from PIP-211 independent receipt observations."""
from collections import Counter
from itertools import product
from common import check, eq

NAMES = ('JUP','PYTH','RAY','WSOL')
TRIO = NAMES[:3]
QTY = ('minimum','expected')
CHARGES = dict(standard=6200,base=620,high=12400,failure=9300)
FIRST = 8_000_000
BUY = 620_000
PRIMARY = '1.minimum.minimum.standard'
SAMPLES = [(1,list(range(1,21)),False),(3,list(range(1,19)),True),(3,list(range(1,19,3)),False)]

def totals(entries, schedule):
    half = schedule[(len(schedule)-1)//2]
    first = [v for i,v in entries.items() if i<=half]
    second = [v for i,v in entries.items() if i>half]
    best = min(entries, key=lambda i:(-entries[i],i), default=None)
    amount = sum(entries.values()) if entries else None
    return dict(n=len(entries), total=amount, positive=sum(v>0 for v in entries.values()),
                removed=best, without=amount-entries[best] if len(entries)>1 else None,
                first=sum(first) if first else None,second=sum(second) if second else None)

def deposit_examples():
    rows=[]
    for size,count in product((2039280,754475), range(3)):
        locked = (size*count*62 + 999)//1000
        outlay = locked+BUY+3100
        rows.append(dict(deposit_lamports=size,count=count,locked=locked,first_outlay=outlay,
                         fits_first_cap=outlay<=800000,liquid_needed_to_gain=outlay+3101))
    return rows

def reconstruct(ref, holds):
    results = ref['results']
    eq(results['fees'], CHARGES, 'quoted expenses')
    eq(results['principal'], BUY, 'route ticket')
    eq(results['cash'], FIRST, 'starting cash')
    rows = results['observations']
    index = {(r['start'],r['hours'],r['asset'],r['lot']):r for r in rows}
    targets = {(i,h,a,b) for h,opens in ((1,range(21)),(3,range(19)),(20,[1]))
               for i,a,b in product(opens,NAMES,QTY)}
    check(len(rows)==328 and set(index)==targets,'independent paired and missing slots')
    for (i,h,a,b),r in index.items():
        flags = r['legs']
        priced = all(flags[k]=='ok' for k in ('buy','immediate','later'))
        check(priced == (r['status']=='paired'),'route status')
        for s in QTY:
            p=r['proceeds'][s]
            for leg in ('immediate','later'):
                check((p[leg] is not None)==(flags[leg]=='ok'),'route missing amount')
                if p[leg] is not None:
                    check(type(p[leg]) is int and p[leg]>0,'route units')
        if flags['later']=='ok':
            delay = r['times']['later_sent']-r['times']['buy_got']
            check(abs(delay-h*3600000)<=300000 and delay==r['times']['buy_to_later_ms'],'sale lag')
        if flags['immediate']=='ok':
            check(0<=r['times']['now_sent']-r['times']['buy_got']<=45000,'immediate lag')
    log = ref['coverage']['visits']
    check(len(log)==len(ref['pins'])==22 and ref['complete_calendar'] is True,'route clock')
    picks={}
    for i in range(21):
        candidates={a:index[i,1,a,'minimum']['proceeds']['minimum']['immediate'] for a in TRIO}
        picks[i+1] = None if None in candidates.values() else min(TRIO,key=lambda a:(-candidates[a],a))
        eq(log[i]['selection'],picks[i+1],'prior minimum ranking')
    result=dict(primary=PRIMARY,branches={},setup=deposit_examples(),
                absent=ref['pins'].count('missing'),halted=ref['coverage']['status'].get('denied',0)>0,
                requests=sum(entry['sent'] for entry in log))
    eq(result['requests'],ref['coverage']['sent'],'request count')
    if holds:
        result['holds']={}
    for buy,sale,fee in product(QTY,QTY,CHARGES):
        cost = BUY + CHARGES[fee]
        suffix = '.'.join((buy,sale,fee))
        if holds:
            held={}
            for a in NAMES:
                r=index[1,20,a,buy]
                held[a]=r['proceeds'][sale]['later']-cost if r['status']=='paired' else None
            result['holds'][suffix]=held
        for span,schedule,overlap in SAMPLES:
            name=f'{span}.{suffix}'+('.separate' if span==3 and not overlap else '')
            counts=Counter()
            samples={f:{} for f in ('matched','versus','valid','wsol','wait')}
            points=[]
            bought=[]
            for i in schedule:
                selected=picks[i]
                good={a:index[i,span,a,buy] for a in NAMES if index[i,span,a,buy]['status']=='paired'}
                if not selected:
                    counts['no_signal']+=1
                    continue
                if selected not in good:
                    counts['choice_unavailable']+=1
                    continue
                proceeds={a:r['proceeds'][sale]['later'] for a,r in good.items()}
                selected_net=proceeds[selected]-cost
                bought.append(good[selected])
                samples['valid'][i]=selected_net
                samples['wait'][i]=proceeds[selected]-good[selected]['proceeds'][sale]['immediate']
                if 'WSOL' in good:
                    samples['wsol'][i]=proceeds[selected]-proceeds['WSOL']
                peer=None
                if set(TRIO)<=good.keys():
                    peer=sum(proceeds[selected]-proceeds[a] for a in TRIO)
                    counts['complete']+=1
                    samples['matched'][i]=selected_net
                    samples['versus'][i]=peer
                else:
                    counts['peer_unavailable']+=1
                points.append(dict(i=i,value=selected_net,peer=peer,name=selected))
            tabs={k:totals(v,schedule) for k,v in samples.items()}
            decision='incomplete'
            if counts['complete']==len(schedule):
                contrasts=(tabs['matched'],tabs['versus'])
                if any(x['total']<=0 for x in contrasts):
                    decision='failed'
                elif any(x['without']<=0 or x['first']<0 or x['second']<0 for x in contrasts):
                    decision='fragile'
                else:
                    decision='positive_one_day'
            account=None
            if not overlap and len(points)==len(schedule):
                balances=[FIRST]
                last_sale=0
                for p,r in zip(points,bought,strict=True):
                    check(last_sale<=r['times']['buy_sent'],'account overlap')
                    if cost>min(820_000,balances[-1]//10):
                        break
                    last_sale=r['times']['later_got']
                    balances.append(balances[-1]+p['value'])
                account=dict(sequence=balances,eligible=len(balances)-1,
                             ending=balances[-1] if len(balances)==len(schedule)+1 else None)
            universe=[r for (i,h,a,b),r in index.items() if h==span and a in TRIO and b==buy]
            present=[r for r in universe if r['status']=='paired']
            switches=sum(r['routes']['buy_immediate']!='same' or r['routes']['buy_later']!='same'
                         for r in present)
            lags=[r['times']['buy_to_later_ms'] for r in universe if r['times']['buy_to_later_ms'] is not None]
            result['branches'][name]=dict(n=len(schedule),schedule=schedule,coverage=dict(counts),
                overlap=overlap,points=points,path=account,verdict=decision,changes=switches,
                observed=len(present),lag=[min(lags),max(lags)] if lags else None,**tabs)
    return result

