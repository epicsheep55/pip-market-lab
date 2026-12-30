"""Exact, same-ballot price sensitivity. No sampler invocation, network, wallet or order path."""
from observe_tick import (DIR,spot,teams,panel,check,name,digest,J,record,seal,
    START,FREQ,N,ROOT,grid,stamp,load_sample,SFILE,local)
from dataclasses import dataclass,replace
from decimal import Decimal as D,localcontext,ROUND_DOWN,ROUND_HALF_EVEN,ROUND_HALF_UP
from collections import Counter,defaultdict
from datetime import datetime,timezone
import math,time,itertools,json,statistics,re,sys
LOCK='34ffc6403a8a6903d66edf091cd3d9cc25b53a38e9296e8370787f157658e533'
ANALYSIS=DIR/'analysis-lock.json'
METHODS=['last','daily','linked']
MODES=(ROUND_DOWN,ROUND_HALF_EVEN,ROUND_HALF_UP)
CORE=set(panel.VETOES)
def strict(q,label='invalid'):
    if not q:raise Unsupported(label)
class Unsupported(ValueError):pass
def read_decimal(x,label):
    strict(type(x)is str and re.fullmatch(r'-?[0-9]{1,32}(?:\.[0-9]{1,32})?',x),label)
    return D(x)
def raw(x):return format(x,'f')
def compatible(x,y):
    return tuple(r for r in MODES if x.quantize(y,rounding=r)==y)
def baseline(row,metadata,at):
    stamp=row.get('closeTime')
    strict(type(stamp)is int and (at-120)*1000<=stamp<=at*1000,'stale')
    market=metadata['market']
    q=spot._spot(row,tuple(market),stamp/1000)
    strict(market[0]+market[1]==q.symbol and 0<=at-q.at<=120,'market')
    return q
def table(info,tick):
    data=info['data']['rows']
    source=tick['data']['rows']
    at=tick['received']
    index=Counter(r['symbol'] for r in source)
    counts=Counter()
    bysymbol={};bybase=defaultdict(list)
    for r in source:
        k=r['symbol']
        if k not in data:counts['inactive']+=1;continue
        if index[k]!=1:counts['duplicate']+=1;continue
        try:v=baseline(r,data[k],at)
        except Unsupported as e:counts[str(e)]+=1;continue
        except (ValueError,KeyError,TypeError,OverflowError):counts['invalid']+=1;continue
        bysymbol[k]=(v,r,data[k])
        bybase[v.base].append(v)
    chosen={base:max(group,key=lambda v:(v.volume,v.quote=='USDC')) for base,group in bybase.items()}
    counts['suppressed_quote']=len(bysymbol)-len(chosen)
    counts['tracking_only']=sum(teams.team_for(v.base)not in panel._RULES for v in chosen.values())
    selected=sorted((v.symbol for v in chosen.values()if teams.team_for(v.base)in panel._RULES))
    counts['selected']=len(selected);check(len(source)==sum(counts.values()))
    return bysymbol,selected,dict(counts)
def anchors(observations,s,now):
    a=[];clock_match=False
    for receipt,t,p,bid,ask in observations:
        if receipt>=now or t<s.at-2400 or t>s.at:continue
        if t==s.at:
            strict(p==s.price,'conflict')
            clock_match=True;continue
        if a:
            strict(t>=a[-1][0]and(t>a[-1][0]or p==a[-1][1]),'history_order')
            if t==a[-1][0]:continue
        a.append((t,p))
    return tuple(a[-43:]),clock_match
def observed(obs,s,now):
    for receipt,t,p,bid,ask in obs:
        if 900<=t-now<=1080 and t<=receipt<=now+1120:
            gross=100*(bid/s.ask-1);net=100*(bid*.998/s.ask-1)
            return dict(at=t,received=receipt,bid=bid,gross=gross,net=net)
    return None
def supported(s,r,meta):
    f=meta['grid'];strict(isinstance(f,dict),'no_grid')
    t,minp,maxp=(read_decimal(f.get(k),'no_grid')for k in ('tickSize','minPrice','maxPrice'))
    strict(t>0 and minp>=0 and maxp>=0,'no_grid')
    p,o,l,h,b,a,w,q,v,z,delta,reported=(read_decimal(r.get(k),'precision')for k in
        ('lastPrice','openPrice','lowPrice','highPrice','bidPrice','askPrice','weightedAvgPrice',
         'quoteVolume','volume','lastQty','priceChange','priceChangePercent'))
    strict(all(x>0 and x%t==0 for x in (o,l,h,p,b,a,p-t,p+t)),'off_grid')
    strict((not minp or p-t>=minp) and(not maxp or p+t<=maxp),'limits')
    strict(l<=o<=h and l<p<h and l<=p-t and p+t<=h,'extrema')
    strict(b<a and v>z>0 and q>0 and r['count']>1,'quantity')
    strict(l*(v-z)<=q-z*p<=h*(v-z),'residual')
    strict(delta==p-o,'original_change')
    strict(float(p-t)<s.price<float(p+t),'tick_lost')
    mr,mw=compatible(100*(p-o)/o,reported),compatible(q/v,w)
    strict(mr,'percent_precision')
    strict(mw,'vwap_precision')
    books=[b<=p+k*t<=a and b<=p<=a for k in (-1,1)]
    md=dict(step=raw(t),in_book=sum(books),book_sides=books,one_tick_spread=(a-b==t),
            tick_bps=float(t*10000/p),modes=len(mr)*len(mw))
    variants=[]
    for sign in (-1,1):
        new=p+t*sign
        q1=q+t*sign*z
        strict(q1>0,'revised_turnover')
        basic=dict(r,lastPrice=raw(new))
        daily={(rp,rw):dict(basic,priceChange=raw(new-o),
                priceChangePercent=raw((100*(new-o)/o).quantize(reported,rounding=rp)))for rp,rw in itertools.product(mr,mw)}
        changed={(rp,rw):dict(daily[rp,rw],quoteVolume=raw(q1),
                        weightedAvgPrice=raw((q1/v).quantize(w,rounding=rw)))for rp,rw in daily}
        variants.append({'last':{k:basic for k in daily},'daily':daily,'linked':changed})
    return md,variants

@dataclass(frozen=True)
class Pattern:
    mask:str
    yes:int
    passed:bool
    vetoes:tuple
def bits(v):
    check(len(v['votes'])==12 and [z['agent']for z in v['votes']]==list(panel.AGENTS))
    strict(not v['waiting'] and all(z['vote']in('YES','NO')for z in v['votes']),'incomplete')
    k=''.join('1'if z['vote']=='YES'else'0'for z in v['votes'])
    yes=k.count('1')
    misses=tuple(s for s,i in zip(panel.AGENTS,k)if s in CORE and i=='0')
    ok=yes>=10 and not misses
    check(yes==v['yes']and tuple(v['vetoes'])==misses and v['passed']is ok)
    return Pattern(k,yes,ok,misses)
def assess(base,down,up):
    check(set(down)==set(up)and down)
    paths=sorted(set((down[m].mask,up[m].mask)for m in down))
    votes=set(down.values())|set(up.values())
    changed=[[k for k,i,j in zip(panel.AGENTS,z.mask,base.mask)if i!=j]for z in votes]
    switches=[(down[m].passed!=base.passed,up[m].passed!=base.passed)for m in down]
    nums=[sum(u)for u in switches]
    count={k for z in changed for k in z}
    flip='always'if min(nums)>0 else'never'if max(nums)==0 else'ambiguous'
    return dict(paths=paths,down=sorted({x.yes for x in down.values()}),up=sorted({x.yes for x in up.values()}),
                min_flips=min(nums),max_flips=max(nums),directional=sorted(set(switches)),flip=flip,
                changed=sorted(count),changes_max=max(map(len,changed)),changes_min=min(map(len,changed)),
                lost=max(base.yes-min(x.yes for x in votes),0),gained=max(max(x.yes for x in votes)-base.yes,0))

def sensitivity(s,r,meta,btc,team,hist,now,base):
    with localcontext()as ctx:
        ctx.prec=300
        md,variants=supported(s,r,meta)
    cache={}
    def f(v):
        label=tuple(v[k]for k in ['lastPrice','priceChangePercent','quoteVolume','weightedAvgPrice'])
        if label not in cache:
            try:
                rep=baseline(v,meta,now)
                reference=rep if s.base=='BTC'else btc
                cache[label]=bits(panel.evaluate(rep,team,reference,hist,now))
            except (ValueError,TypeError,OverflowError,ArithmeticError)as err:
                raise Unsupported('revised_unavailable')from err
        return cache[label]
    for method in METHODS:
        a,b=({k:f(v) for k,v in variant[method].items()}for variant in variants)
        md[method]=assess(base,a,b)
    return md

def ballot(i,selected,bysymbol,history,now):
    out=[];cohort=set()
    for symbol in selected:
        s,r,meta=bysymbol[symbol]
        team=teams.team_for(s.base)
        obs=history.get((s.symbol,team),[])
        row=dict(slot=i,decision=now,symbol=s.symbol,base=s.base,quote=s.quote,team=team,at=s.at,price=s.price,
                 bid=s.bid,ask=s.ask,minimum=s.minimum,eligible=False)
        check(s.base not in cohort)
        cohort.add(s.base)
        out.append(row)
        try:
            strict('BTC'+s.quote in bysymbol,'missing_btc')
            btc=bysymbol['BTC'+s.quote][0]
            hist,clock_match=anchors(obs,s,now)
            baseline_result=panel.evaluate(s,team,btc,hist,now)
            row.update(wait=baseline_result['waiting'],same_stamp=clock_match)
            b=bits(baseline_result)
            row.update(mask=b.mask,yes=b.yes,passed=b.passed,vetoes=b.vetoes)
            if b.passed or (not b.vetoes and b.yes==9):
                row['later']=observed(obs,s,now)
            # One measurement at this timestamp is already on record.
            strict(not clock_match,'already_observed')
            m=sensitivity(s,r,meta,btc,team,hist,now,b)
            row.update(eligible=True,case=m)
        except Unsupported as e:
            row['excluded']=str(e)
    return out

def get_code():
    return {n:digest((DIR/n).read_bytes())for n in ['ballot_tick.py','test_ballot.py','capture-lock.json','Method.md']}
def freeze():
    check(seal()==LOCK and time.time()<START-120)
    record(ANALYSIS,J(dict(files=get_code(),time=time.time(),study=LOCK)))
    print('analysis',digest(ANALYSIS.read_bytes()))
def confirm():
    check(seal()==LOCK)
    a=local.uns(ANALYSIS.read_bytes())
    check(a['files']==get_code()and a['study']==LOCK and a['time']<START-120)
    return digest(ANALYSIS.read_bytes())
def snapshot(n):
    code=confirm()
    check(type(n)is int and 1<=n<=N)
    last=START+(n-1)*FREQ+1150
    check(time.time()>last+25,'not closed')
    received=Counter();data=defaultdict(dict);rubric=[]
    history=defaultdict(list)
    for t,k,i in grid():
        if t>last or k!='local'and t>START+(n-1)*FREQ:continue
        p=name(k,i)
        if not p.exists():
            received[k+'-missed']+=1;rubric.append([p.name,None]);continue
        x=load_sample(t,k,i,LOCK)
        rubric.append([p.name,digest(p.read_bytes())])
        received[k+'-'+x['status']]+=1
        if x['status']!='ready':continue
        if k=='local':
            for sym,key,at,price,bid,ask in x['data']['rows']:
                check(key in local.TEAMS and ask>bid>0 and price>0 and 0<=x['received']-at<=240)
                history[sym,key].append((x['received'],at,price,bid,ask))
        else:data[k][i]=x
    rows=[];counts={}
    for i in range(n):
        tick=data['tick'].get(i)
        info=data['info'].get(i//3)
        if not tick:
            counts[str(i)]={'status':'missing'};continue
        check(info and 0<tick['received']-info['received']<3600)
        current,primary,nums=table(info,tick)
        counts[str(i)]=dict(status='ready',received=tick['received'],metadata=info['received'],counts=nums)
        rows.extend(ballot(i,primary,current,history,tick['received']))
    return dict(rows=rows,slots=counts,receipts=dict(received),code=code,source=rubric,n=n)

def save(n):
    result=snapshot(n)
    p=DIR/'results'
    check(p.resolve()==p);p.mkdir(exist_ok=True)
    body=J(result);target=p/f'readings-{n:02d}.json.gz'
    if target.exists():
        check(local.uns(body)==local.uns(__import__('gzip').decompress(target.read_bytes())))
    else:
        from observe_tick import encode
        record(target,encode(result))
    r=result['rows'];flags=[z for z in r if z.get('passed')]
    counts=Counter(v['case']['linked']['flip']if v['eligible']else v['excluded']for v in flags)
    print(n,'frames',result['receipts'],'rows',len(r),'complete',sum('yes'in x for x in r),'supported',sum(x['eligible']for x in r))
    print('flags',len(flags),dict(counts),'coverage',dict(Counter(x.get('excluded','ok')for x in r)))
    print(digest(target.read_bytes()),flush=True)
if __name__=='__main__':
    arg,=sys.argv[1:]
    if arg=='seal':freeze()
    else:save(int(arg))
