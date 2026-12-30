"""PIP-295. Compare fixed clocks using aggregate economics only."""
from collections import Counter
from decimal import Decimal
import math,statistics

def need(ok,why):
    if not ok:
        raise ValueError(why)

NAMES=('JUP','PYTH','RAY')
COSTS=dict(standard=6200,base=620,high=12400,failure=9300)
SLOTS=[f"{h:02d}40" for h in range(0,24,2)]
ARMS=('broad','core','liquid')
BPS=('20','50')
FULL='1.minimum.minimum.standard'

def verify_result(seq,field,x):
    a=[(r['i'],r[field])for r in seq if r[field] is not None]
    big=max(a,key=lambda p:(p[1],-p[0])) if a else None
    total=sum(v for _,v in a) if a else None
    need(x['n']==len(a) and x['total']==total and x['positive']==sum(v>0 for _,v in a),'count '+field)
    need(x['without']==(total-big[1] if len(a)>1 else None),'best '+field)
    need(x['removed']==(big[0] if a else None),'slot '+field)

def routes(p):
    need(p['primary']==FULL and p['final'] and p['visits']==22 and p['charges']==COSTS,'route calendar')
    need(len(p['choices'])==48 and p['primary_status']==p['choices'][FULL]['verdict'],'primary')
    out={}
    for key,k in p['choices'].items():
        h,u,t,c,*sub=key.split('.')
        index=list(range(1,21 if h=='1' else 19,3 if sub else 1))
        need(k['schedule']==index and h in ('1','3') and u in ('minimum','expected') and t in ('minimum','expected')
             and c in COSTS and (not sub or h=='3' and sub==['separate']),'branch')
        rows=k['selected']
        ids=[r['i'] for r in rows]
        need(ids==[i for i in index if i in ids],'choice date')
        full=[r for r in rows if r['full']]
        for r in rows:
            need(r['asset'] in NAMES and type(r['cash']) is int,'selected name')
            if r['full']:
                by=r['net_by_asset']
                need(set(by)==set(NAMES) and by[r['asset']]==r['cash'],'same name')
                need(3*r['cash']-sum(by.values())==r['uniform_x3'],'thirds')
            else:
                need('uniform_x3' not in r,'incomplete peer')
        v=k['coverage']
        need(set(v)<=set(('no_signal','peer_unavailable','choice_unavailable','complete')) and sum(v.values())==len(index)
             and v.get('complete',0)==len(full) and v.get('peer_unavailable',0)==len(rows)-len(full),'coverage')
        for panel,field,sample in [('cash_paired','cash',full),('uniform_x3','uniform_x3',full),
                               ('sol_paired','sol',rows),('all_selected_cash','cash',rows),('same_lot_wait','immediate',rows)]:
            verify_result(sample,field,k[panel])
        q=k['cash_paired']
        y=k['uniform_x3']
        label='incomplete'
        if len(full)==len(index):
            label='failed'
            if min(q['total'],y['total'])>0:
                label='fragile' if any(z['without']<=0 or min(z['first'],z['second'])<0 for z in (q,y)) else 'positive_one_day'
        need(label==k['verdict'],'decision')
        path=k['sequence']
        separate=h=='1' or bool(sub)
        eligible=separate and len(rows)==len(index)
        need((path is not None)==eligible,'account status')
        if eligible:
            bal=[8_000_000]
            for r in rows:
                if 620000+COSTS[c]>min(820000,bal[-1]//10):
                    break
                bal.append(bal[-1]+r['cash'])
            need(bal==path['sequence'] and len(bal)-1==path['eligible'] and
                 path['ending']==(bal[-1] if len(bal)>len(rows) else None),'account reproduction')
        g=p['groups']['.'.join((h,u,t))]['noncontrol']
        need(g['complete']==g['switched']+g['same_all'],'path changes')
        out[key]=dict(n=len(index),schedule=index,coverage=v,matched=q,versus=y,
                   valid=k['all_selected_cash'],wsol=k['sol_paired'],wait=k['same_lot_wait'],
                   path=path,verdict=label,overlap=not separate,
                   points=[dict(i=r['i'],value=r['cash'],peer=r.get('uniform_x3'),name=r['asset']) for r in rows],
                   changes=g['switched'],observed=g['complete'],lag=g['lags']['buy_to_sell_ms'])
    holds={}
    for k,z in p['choices'].items():
        if not k.startswith('1.'):
            continue
        _,u,t,c=k.split('.')
        panel=p['groups']['20.'+u+'.'+t]
        nets={}
        for asset in (*NAMES,'WSOL'):
            g=panel[asset]
            leg=g['both_priced_net'][c]
            need(g['planned']==1 and leg['n']==g['complete'] and
                 (leg['total'] is None)==(leg['n']==0),'control coverage')
            nets[asset]=leg['total']
            if z['sequence'] and z['sequence']['ending'] is not None and leg['n']:
                v=z['holding'][asset]
                need(v['holding_ending']==8_000_000+nets[asset] and
                     v['difference']==z['sequence']['ending']-v['holding_ending'],'hold contrast')
        holds[u+'.'+t+'.'+c]=nets
    return dict(branches=out,holds=holds,setup=p['setup'],absent=len(p['absent']),halted=p['halted'],
                requests=p['sent'],primary=FULL)

def usd(x):
    if x is None:
        return None
    d=Decimal(x)
    need(d.is_finite() and d==d.quantize(Decimal('.000001')) and abs(d)<Decimal('1e9'),'decimal')
    return int(d*1_000_000)

def period(v):
    if not v:
        return None
    s=v['screen']
    need(sum(s['counts'].values())==s['raw'] and s['raw']>=s['distinct'],'screen')
    ids={f:set(s['picks'][f]) for f in ARMS}
    return dict(status=v['status'],elapsed=v['source_ms'],attempted=v['attempted'],pages=v['pages'],maxAge=v['oldest_ms'],
        span=v['sync_span_ms'],unsynced=v['unsynced'],positions=s['raw'],identities=s['distinct'],eligible=s['counts'].get('eligible',0),
        overlap=len(ids['core']&ids['broad']),filled={k:len(v) for k,v in ids.items()})

def verify_total(published,individual):
    # The source rounds each leg, each period, and their unrounded sum separately.
    need(all(v is not None for v in individual) and published is not None,'missing total')
    need(abs(usd(published)-sum(individual))*2<=len(individual)+1,'rounding')
def broad(z):
    need(z['independent_agreement'] is True and z['slots']==SLOTS,'catalog calendar')
    need(set(z['visits'])==set(SLOTS) and len(z['pairs'])==11 and set(z['summary'])==set(ARMS),'catalog periods')
    obs=[period(z['visits'][h]) for h in SLOTS]
    results={}
    for arm in ARMS:
        data=z['summary'][arm]
        series=[]
        for i in range(11):
            x=z['pairs'][SLOTS[i]+'-'+SLOTS[i+1]][arm]
            opening=obs[i] and obs[i]['status']=='complete'
            closing=obs[i+1] and obs[i+1]['status']=='complete'
            counts=Counter(item['status'] for item in x['legs'])
            opened=obs[i]['filled'][arm] if opening else 0
            need(opened==x['slots']==len(x['legs']) and x['slots']<=5 and counts['matched']==x['priced'],'lots')
            state=('unknown' if not opening or not closing else 'incomplete' if x['slots']!=x['priced']
                   else 'observed' if x['slots'] else 'idle')
            need(state==x['state'],'period status')
            y=dict(state=state,tickets=x['slots'],known=x['priced'],coverage=dict(counts))
            for cost in ('gross','net20','net50'):
                if state in ('idle','observed'):
                    verify_total(x[cost],[usd(r[cost]) for r in x['legs']])
                else:
                    need(x[cost] is None,'withheld')
                y[cost]=usd(x[cost])
            series.append(y)
        ok=[item for item in series if item['state'] in ('observed','idle')]
        need(len(ok)==data['fully_priced_or_idle'] and sum(r['known']for r in series)==data['matched']
             and sum(r['tickets']for r in series)==data['slots'],'totals')
        for cost in ('gross','net20','net50'):
            v=data['complete_sequence'][cost]
            if len(ok)==11:
                verify_total(v,[r[cost] for r in ok])
            else:
                need(v is None,'calendar withheld')
        results[arm]=dict(series=series,n=len(ok),matched=data['matched'],slots=data['slots'],distinct=data['distinct_matched'],
             active=sum(t['state']=='observed' for t in ok),
             total={b:usd(data['complete_sequence']['net'+b]) for b in BPS},
             known={b:usd(data['matched_only']['net'+b]) for b in BPS},
             without={b:usd(data['matched_without_best_id']['net'+b]) for b in BPS})
    for alt in ('core','liquid'):
        rec=z['paired']['broad_minus_'+alt]
        overlap=[(x,y) for x,y in zip(results['broad']['series'],results[alt]['series'],strict=True)
                 if x['net20'] is not None and y['net20'] is not None]
        need(len(overlap)==rec['pairs']==11-rec['excluded'],'paired')
        diff={}
        for b in BPS:
            c='net'+b
            net=usd(rec['difference'][c])
            if overlap:
                need(net is not None and abs(sum(x[c]-y[c] for x,y in overlap)-net)<=len(overlap)+.5,'difference')
            else:need(net is None,'empty paired')
            diff[b]=dict(amount=net,better=rec['more_after_'+b])
        results[alt].update(count=len(overlap),diff=diff)
    return dict(visits=obs,halt=bool(z['halt']),screens=results)
def carry(c):
    data={}
    for arm in ARMS:
        info=c['coverage'][arm]
        for bp in BPS:
            rails=c['summary'][arm][bp]
            ef=c['effects'][arm][bp]
            clean={}
            for method in ('carry','reset','hold','reserve','matched'):
                r=rails[method]
                price=usd(r['net'])
                if r['state']=='complete':
                    need(usd(r['end'])==3_100_000_000+price,'net')
                    need(abs(usd(r['gross'])-usd(r['charges'])-price)<=1,'net after charges')
                    clean[method]=dict(state=r['state'],net=price,fees=usd(r['charges']),buys=r['buys'],sales=r['sales'])
                else:
                    need(price is None and r['end'] is None,'failed')
                    clean[method]=dict(state=r['state'],slot=r['slot'],net=None)
            for a,b,d in [('carry','reset',ef['net_advantage']),('reserve','matched',ef['matched_control']['difference'])]:
                x,y=clean[a]['net'],clean[b]['net']
                if None in (x,y):
                    need(d is None,'gap')
                else:
                    need(abs(x-y-usd(d))<=1,'renewals')
            clean['matched_delta']=usd(ef['matched_control']['difference'])
            clean['delta']=usd(ef['net_advantage'])
            clean['sets']=info['distinct_sets']
            clean['renewals']=info['repeated_cells']
            clean['outcome']=ef['verdict']
            data[arm+'_'+bp]=clean
    return data

def ceiling(o):
    d=o['evidence']
    n=d['complete_pairs']
    need(d['pairs']==11 and (n==11)==(d['full_calendar'] is not None),'ceiling periods')
    out={}
    for bp in BPS:
        t=d['common_complete'][bp]
        if n==0:
            need(t is None,'empty interval')
            out[bp]=None
            continue
        need(t['pairs']==n and (n<11 or d['full_calendar'][bp]==t),'ceiling sample')
        a={k:usd(t['outcomes'][k]['ranked']['net']) for k in ('core','matched','broad')}
        expected=usd(t['outcomes']['matched']['uniform']['net'])
        crossed=usd(t['breadth']['ranked']['same_count'])
        forced=usd(t['breadth']['forced']['same_count'])
        need(abs(a['matched']-a['core']-crossed)<=1 and forced>=0,'nested catalog')
        out[bp]=dict(**a,uniform=expected,count=n,active=t['active_pairs'],diff=crossed,perfect=forced,
                tickets=t['outcomes']['matched']['ranked']['tickets'],wider=usd(t['breadth']['ranked']['extra_slots']))
    return out
