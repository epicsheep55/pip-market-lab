"""Reprice already scored paths from their original signal and decision times. No API."""
import sys,json,math,time,collections,io,csv
from decimal import Decimal as D
from pathlib import Path
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
sys.path.insert(0,str(LAB/'round2b'))
import run as r
from logic import m,iso,sha,ts,get,canon,ok,SEED,Tape
from tape import write
SIGN='5ac58f8d8a5793cc24c6da6b0f23cd46cc1b58baeb8fdec22023326dd43d5f64'
ORIGINAL='2f459559d223160fb032e570ec0f88504eedacbbd75fe37c2fa810aac9a02e4f'
SNAP='6f249f807869b73bad6faa7d3391cea53ca38e50470c1c18941a84871b7c1a20'
STAMP=HERE/'Protocol.json'
def data():
    meta=r.locked(SIGN)
    d=LAB/'round2b/r01'
    q=get(d/'receipt.json')
    ok(sha(q)==ORIGINAL)
    primary=get(d/'results.json')
    ok(sha(primary)==json.loads(q)['output'])
    books=r.read_books(d,SIGN,json.loads(q)['workers'])
    current=get(LAB/'field/0.json')
    ok(sha(current)==SNAP)
    return meta,books,json.loads(primary)['outcome'],json.loads(current)
def cross(s):
    ok(s['stage']=='0'and s['halt']is False)
    out=[]
    for k in m.SYMS+m.ECO:
        v=s['min'].get(k)
        floor=D(v) if v is not None else None
        ok(floor is None or (floor.is_finite()and floor>0))
        tick=s['ticks'].get(k)
        spread=None
        if tick:
            t,bid,ask,sz,sz2=tick
            if 0<=D(str(s['receipt']))-D(t)/1000<=90 and D(ask)>=D(bid)>0 and min(D(sz),D(sz2))>0:
                spread=str(((D(ask)-D(bid))/D(ask)*10000).quantize(D('.000001')))
        out.append(dict(symbol=k,ask_to_bid_bp=spread,floor=v,principal_possible=None if floor is None else floor<=D('.62'),
                        within_total_cap=None if floor is None else floor<=D('.8')))
    return out
def case(x,picks,dates,delay,fees,penalty=0):
    ok(delay in (1,2,7) and type(penalty)is int and 0<=penalty<=20)
    tag,bp,flat=fees
    eq=SEED
    rows=[]
    audit=collections.Counter()
    unresolved=None
    t=lambda k:x.start+k*3600
    for q in dates:
        a,b=[(ts(q[h])-x.start)//3600 for h in ('asof','end')]
        busy=a-1
        for i,j in picks:
            if i<a:continue
            if i>=b:break
            if j is None:continue
            audit['signals']+=1
            entry=i+delay
            if i<=busy:audit['taken']+=1;continue
            if entry+96>=b:audit['late']+=1;continue
            amount=m.position(eq,flat)
            if not amount:audit['too_small']+=1;continue
            ok(amount+2*flat<=min(eq//10,820000))
            why,k,factor=m.outcome(x,j,entry-1,96)
            busy=k
            audit[why]+=1
            if why=='no_entry':continue
            if why=='unpriced':
                unresolved=dict(asset=x.syms[j],decision=t(i),entry=t(entry),gap=t(k),amount=amount)
                break
            ok(why in ('time','stop')and entry<=k<b)
            v=factor*((10000-penalty)/10000)
            pnl=m.cost(amount,v,bp,flat)
            gross=m.cost(amount,factor,0,0)
            eq+=pnl
            rows.append([t(i),x.syms[j],t(entry),t(k),why,amount,pnl,eq,gross-pnl])
        if unresolved:break
    ok(eq==SEED+sum(t[6]for t in rows)and len(rows)==audit['time']+audit['stop'])
    return dict(delay=delay,fees=tag,flat=flat,bp=bp,adverse=penalty,n=len(rows),net=eq-SEED if not unresolved else None,
             partial=eq-SEED,missing=unresolved,costs=sum(e[8]for e in rows),audit=dict(audit),rows=rows)
def identity(v):return [q[:6]for q in v['rows']]
def frontier(z,pick):
    if z['net']is None:return {'status':'unknown'}
    if z['net']<=0 or not z['n']:return {'status':'no positive room'}
    sides=z['n']*2
    charge=(z['net']-1)//sides
    rows=[]
    for add in [charge,charge+1]:
        v=pick(('marginal',z['bp'],z['flat']+add))
        unchanged=identity(z)==identity(v)and not v['missing']
        fixed=z['net']-sides*add
        if unchanged:ok(v['net']==fixed)
        rows.append(dict(extra=add,fixed_net=fixed,unchanged=unchanged,actual_net=v['net'],actual_n=v['n'],digest=sha(canon(v))))
    return dict(status='positive',max_extra=charge,check=rows)
def summary():
    meta,b,base,s=data()
    floors=cross(s)
    history=[]
    for g,arm,policy in [('majors',10,'fixed'),('majors',13,'exclude'),('solana',10,'fixed')]:
        ref=base[g]
        x=Tape(g,meta['sources'][g]['json'])
        try:
            for delay in (1,2,7):
                price=lambda c,k=0:case(x,b[g][arm]['picks'],ref['months'],delay,c,k)
                grid=[price(m.CASES[0],p)for p in range(21)]
                others=[price(f)for f in list(m.CASES[1:])+[('zero',0,0)]]
                if delay==1:
                    for v in [grid[0]]+others[:2]:
                        matching=next(z for z in ref['portfolios']if z['policy']==policy and z['division']=='no_split'and z['scenario']==v['fees'])
                        ok(matching['net']==v['net'])
                        ok([t[:5]+t[6:9]+[t[10]]for t in matching['trades']]==v['rows'],'baseline failed')
                losses=[v['adverse']for v in grid if v['net']is not None and v['net']<0]
                positives=[v['adverse']for v in grid if v['net']is not None and v['net']>0]
                rises=sum(n['net']is not None and m0['net']is not None and n['net']>m0['net']for m0,n in zip(grid,grid[1:]))
                history.append(dict(group=g,mode=policy,delay=delay,first_loss=min(losses,default=None),last_gain=max(positives,default=None),
                     rises=rises,threshold=frontier(grid[0],price),cases=grid+others))
        finally:x.close()
    return dict(standard=m.CASES[0],floors=floors,histories=history)
def design():
    data()
    return dict(protocol=SIGN,receipt=ORIGINAL,snapshot=SNAP,files={n:sha(get(HERE/n))for n in ('Study.md','limits.py','test_limits.py')})
def main():
    args=sys.argv[1:]
    if args==['freeze']:
        ok(not STAMP.exists())
        print(write(STAMP,canon(dict(utc_ns=time.time_ns(),plan=design()))))
        return
    op,key=args
    raw=get(STAMP)
    ok(sha(raw)==key and json.loads(raw)['plan']==design())
    dest=HERE/'Cases.json'
    ok(op in ('run','verify')and (op=='verify')==dest.exists())
    result=summary()
    buf=canon(result)
    if op=='run':write(dest,buf)
    else:ok(get(dest)==buf)
    print(op,sha(buf),len(buf),'unaffordable',sum(v['within_total_cap']is False for v in result['floors']))
    for v in result['histories']:
        grid=v['cases']
        print(v['group'],v['mode'],v['delay'],grid[0]['n'],grid[0]['net'],grid[-3]['net'],grid[-2]['net'],grid[-1]['net'],
              'last+/first-',v['last_gain'],v['first_loss'],v['rises'],v['threshold'].get('max_extra'))
if __name__=='__main__':main()
