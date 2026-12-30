"""Reconstruct same-quantity quotes from the closed public visit receipts. Never calls a market."""
from contract import *
from visit import slotpath,started,validate,parentseal
from collections import Counter
import csv,io

def history(pin,hashes,final):
    parentseal(pin)
    check(0<len(hashes)<=N and (not final or len(hashes)==N),'periods')
    records=[]
    stop=False
    for i,h in enumerate(hashes):
        if h=='missing':
            check(not slotpath(i).exists() and not started(i).exists(),'unresolved marker')
            check(now()>=tick(i)+WIDTH or stop,'period still open')
            records.append(None)
            continue
        check(not stop,'post-refusal visit')
        check(h==digest(read(slotpath(i))),'changed visit')
        cur=take_json(slotpath(i))
        marker=take_json(started(i))
        check(marker['prior']==hashes[:i] and marker['pin']==pin and marker['index']==i,'parent links')
        check(tick(i)<=marker['at']<=cur['start'] and cur['end']<=now(),'marker time')
        check(cur['marker']==digest(read(started(i))),'marker digest')
        validate(cur,records,i)
        records.append(cur)
        stop=cur['halted']
    if final: check(stop or now()>=tick(N-1)+WIDTH,'not final')
    return records

def reason(rec,name,delay=0,lot='buy'):
    if rec is None:return 'missing_visit'
    return rec['quotes'][getkey(name,delay,lot)]['status']

def create_row(records,start,h,name,lot,tail):
    b=records[start]
    f=records[start+h]
    buy=getq(b,name)
    early=getq(b,name,0,lot)
    late=getq(f,name,h,lot)
    if buy is None: check(early is None and late is None,'orphan')
    if early: check(early['qty']==buy[lot],'incorrect immediate sale lot')
    if late: check(late['qty']==buy[lot],'incorrect delayed sale lot')
    sel=records[start-1]['selection'] if start>0 and records[start-1] else None
    prev=bool(start>0 and sel is not None)
    a,r,t=reason(b,name),reason(b,name,0,lot),reason(f,name,h,lot)
    if not buy:miss='buy_'+a
    elif not early and not late:miss='both_missing'
    elif not early:miss='immediate_'+r
    elif not late:miss='delayed_'+t
    else:miss='complete'
    return dict(start=start,end=start+h,delay=h,asset=name,units=lot,proceeds=tail,
        choice=sel,selected=(prev and name==sel),decision_available=prev,
        buy=a,immediate=r,delayed=t,summary=miss,
        buy_hops=len(buy['path']) if buy else None,
        immediate_hops=len(early['path']) if early else None,
        delayed_hops=len(late['path']) if late else None,
        buy_immediate_match=route_equal(buy,early),
        buy_delayed_match=route_equal(buy,late),
        immediate_delayed_match=route_equal(early,late),
        same_for_all=(route_equal(buy,early) and route_equal(buy,late)) if early and late else None,
        acquired=buy[lot] if buy else None,
        immediate_received=early[tail] if early else None,delayed_received=late[tail] if late else None,
        change=late[tail]-early[tail] if late and early else None,
        immediate_ms=early['sent']-buy['got'] if early else None,
        buy_to_sell_ms=late['sent']-buy['got'] if late else None,
        sale_to_sale_ms=late['sent']-early['sent'] if late and early else None,
        original_cost=INPUT if buy else None,
        **{key:(late[tail]-INPUT-expense if late else None) for key,expense in FEES.items()})

def all_rows(records):
    return [create_row(records,i,h,name,u,t)
            for j in range(1,len(records)) for h,i in due(j) for name in names
            for u in LOTS for t in LOTS]

def stats(values):
    if not values:return dict(n=0,positive=0,zero=0,negative=0,total=None,low=None,high=None)
    return dict(n=len(values),positive=sum(a>0 for a in values),zero=values.count(0),
                negative=sum(a<0 for a in values),total=sum(values),low=min(values),high=max(values))

def coverage(rows):
    def values(field):return [r[field] for r in rows if r[field] is not None]
    def counts(key):return dict(Counter(r[key] for r in rows))
    def bounds(key):
        v=values(key)
        return [min(v),max(v)] if v else None
    paired=[r for r in rows if r['summary']=='complete']
    return dict(planned=len(rows),clocks=len({r['start'] for r in rows}),
        complete=len(paired),complete_clocks=len({r['start'] for r in paired}),
        buy_states=counts('buy'),immediate_states=counts('immediate'),delayed_states=counts('delayed'),
        missing_origin=counts('summary'),
        same_all=sum(r['same_for_all'] is True for r in paired),
        switched=sum(r['same_for_all'] is False for r in paired),
        path_counts={k:dict(Counter('missing' if r[k] is None else 'same' if r[k] else 'changed' for r in rows))
            for k in ('buy_immediate_match','buy_delayed_match','immediate_delayed_match')},
        lags={k:bounds(k) for k in ('immediate_ms','buy_to_sell_ms','sale_to_sale_ms')},
        immediate_vs_delayed=stats(values('change')),
        both_priced_net={f:stats([r[f]for r in paired]) for f in FEES},
        delayed_only_net={f:stats([r[f]for r in rows if r['summary']!='complete' and r[f] is not None]) for f in FEES},
        all_delayed_net={f:stats(values(f))for f in FEES})

def paired_gain(pairs,split):
    # Integer sums. For the single-name uniform comparison only, units are thirds of a micro-USDC.
    if not pairs:return dict(n=0,total=None,removed=None,without=None,first=None,second=None,positive=0)
    big=max(pairs,key=lambda x:(x[1],-x[0]))
    total=sum(v for _,v in pairs)
    return dict(n=len(pairs),total=total,removed=big[0],without=total-big[1] if len(pairs)>1 else None,
        first=sum(v for i,v in pairs if i<=split) if any(i<=split for i,_ in pairs) else None,
        second=sum(v for i,v in pairs if i>split) if any(i>split for i,_ in pairs) else None,
        positive=sum(v>0 for i,v in pairs))

def hurdles():
    return [{ 'deposit_lamports':r,'count':n, 'locked':calc_lock(n,r),
            'first_outlay':INPUT+3100+calc_lock(n,r),
            'fits_first_cap':INPUT+3100+calc_lock(n,r)<=800000,
            'liquid_needed_to_gain':INPUT+6200+1+calc_lock(n,r)}
            for r in (2039280,754475) for n in range(3)]

def choice_result(index,h,u,t,fee,nonoverlap,final):
    periods=list(range(1,21 if h==1 else 19,3 if nonoverlap and h==3 else 1))
    split=periods[(len(periods)-1)//2]
    observations=[]
    summary=Counter()
    def r(i,name):
        return index[(i,h,name,u,t)]
    q=FEES[fee]
    for i in periods:
        if (i,h,ranked[0],u,t)not in index:
            summary['pending']+=1
            continue
        selected=r(i,ranked[0])['choice']
        if selected is None:
            summary['no_signal']+=1
            continue
        cur=r(i,selected)
        if cur['summary']!='complete':
            summary['choice_unavailable']+=1
            continue
        full=all(r(i,n)['summary']=='complete' for n in ranked)
        sol=r(i,'WSOL')
        a=dict(i=i,asset=selected,cash=cur[fee],immediate=cur['change'],full=full,
               sol=cur[fee]-sol[fee] if sol['summary']=='complete' else None)
        if full:
            a['uniform_x3']=3*cur[fee]-sum(r(i,n)[fee] for n in ranked)
            a['net_by_asset']={n:r(i,n)[fee] for n in ranked}
            a['relative_change_x3']=3*cur['change']-sum(r(i,n)['change'] for n in ranked)
        observations.append(a)
        summary['complete' if full else 'peer_unavailable']+=1
    joint=[x for x in observations if x['full']]
    def contrasts(key,group):
        return paired_gain([(x['i'],x[key])for x in group if x[key] is not None],split)
    cash=contrasts('cash',joint)
    uniform=contrasts('uniform_x3',joint)
    last=final and len(joint)==len(periods)
    verdict='incomplete'
    if last:
        verdict='failed'
        if cash['total']>0 and uniform['total']>0:
            fragile=any(c['without']<=0 or c['first']<0 or c['second']<0 for c in (cash,uniform))
            verdict='fragile' if fragile else 'positive_one_day'
    path=None
    hold={n:None for n in names}
    if h==1 or nonoverlap:
        if final and len(observations)==len(periods):
            start=MONEY
            seq=[start]
            for a in observations:
                if INPUT+q>min(start//10,820000):break
                start+=a['cash']
                seq.append(start)
            path=dict(eligible=len(seq)-1,ending=start if len(seq)>len(periods) else None,sequence=seq)
            if h==1 and path['ending'] is not None:
                for n in names:
                    z=index.get((1,20,n,u,t))
                    if z and z['summary']=='complete':
                        hold[n]={'holding_ending':MONEY+z[fee],'difference':start-(MONEY+z[fee])}
    check(sum(summary.values())==len(periods),'partition')
    return dict(schedule=periods,coverage=dict(summary),selected=observations,verdict=verdict,
        cash_paired=cash,uniform_x3=uniform,all_selected_cash=contrasts('cash',observations),
        sol_paired=contrasts('sol',observations),same_lot_wait=contrasts('immediate',observations),
        relative_change_x3=contrasts('relative_change_x3',joint),
        all_peers={n:paired_gain([(x['i'],x['net_by_asset'][n])for x in joint],split)for n in ranked},
        sequence=path,holding=hold)

def evaluate(records,final=False):
    if final:check(len(records)==N,'closing inputs')
    rows=all_rows(records)
    index={(r['start'],r['delay'],r['asset'],r['units'],r['proceeds']):r for r in rows}
    check(len(rows)==len(index),'repeated sale key')
    requests=sum('sent'in q for a in records if a for q in a['quotes'].values())
    groups={}
    choices={}
    for h in (1,3,20):
        for u in LOTS:
            for t in LOTS:
                key=f'{h}.{u}.{t}'
                sub=[r for r in rows if r['delay']==h and r['units']==u and r['proceeds']==t]
                groups[key]={k:coverage([r for r in sub if r['asset']==k]) for k in names}
                groups[key]['noncontrol']=coverage([r for r in sub if r['asset'] in ranked])
                for fee in FEES:
                    if h in (1,3):
                        choices[key+'.'+fee]=choice_result(index,h,u,t,fee,False,final)
                    if h==3:
                        choices[key+'.'+fee+'.separate']=choice_result(index,h,u,t,fee,True,final)
    main='1.minimum.minimum.standard'
    snapshot=dict(visits=len(records),absent=[i for i,f in enumerate(records)if f is None],
        primary=main,primary_status=choices[main]['verdict'],sent=requests,halted=any(r and r['halted'] for r in records),
        final=final,groups=groups,choices=choices,charges=FEES,setup=hurdles())
    if final:
        check(len(rows)==(21+19+1)*4*4 and requests<=580,'all scheduled')
    return snapshot,rows

def publish(pin,hashes,final):
    records=history(pin,hashes,final)
    result,rows=evaluate(records,final)
    title=('Final' if final else 'Preview')+f'-{len(hashes):02d}'
    buf=io.StringIO(newline='')
    if rows:
        wr=csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator='\n')
        wr.writeheader()
        wr.writerows(rows)
    f=HERE/(title+'.csv')
    b=buf.getvalue().encode('utf8')
    if not f.exists():
        with f.open('xb') as out:out.write(b)
    check(read(f)==b,'changed csv')
    result.update(pin=pin,hashes=hashes,rows=digest(b))
    j=HERE/(title+'.json')
    if not j.exists():save(j,result)
    check(read(j)==p.encode(result),'changed result')
    print(title,digest(read(j)),result['primary_status'],result['sent'],result['absent'])
    a=result['choices'][result['primary']]
    print(a['coverage'],a['cash_paired'],a['uniform_x3'])
    for h in (1,3):
        for u in LOTS:
            v=result['groups'][f'{h}.{u}.{u}']['noncontrol']
            print(h,u,v['planned'],v['complete'],v['switched'],v['both_priced_net']['standard'])

if __name__=='__main__':
    args=sys.argv[1:]
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and
          __debug__ and sys.version_info[:2]==(3,12),'isolated Python 3.12')
    check(len(args)>=3 and args[0] in ('preview','final'),'usage')
    publish(args[1],args[2:],args[0]=='final')
