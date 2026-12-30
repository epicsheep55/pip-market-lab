"""Price the original decisions, retaining their original sizing and eligibility."""
from pathlib import Path
from fractions import Fraction as Q
import sys, json, hashlib, math, statistics

HERE=Path(__file__).resolve().parent
LAB=HERE.parent
DIGEST='d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e'
PLAN='a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
H=lambda b:hashlib.sha256(b).hexdigest()


def check(condition):
    if not condition:raise ValueError('evidence or calculation mismatch')


def read(file,h):
    p=LAB/file
    check(p==p.resolve() and p.is_file()and p.is_relative_to(LAB))
    b=p.read_bytes()
    check(H(b)==h)
    return b


def once(name,data):
    p=HERE/name
    check(p==p.resolve()and p.parent==HERE)
    b=(json.dumps(data,sort_keys=True,indent=2)+'\n').encode()
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    check(p.read_bytes()==b)
    return H(b)


def price(size,ratio):
    booked=math.floor(size*round(ratio,12))-size
    net=sim.cost(size,ratio,20,3100)
    return dict(gross=booked,net=net)


def leg(x,j,i,duration,stake):
    why,entry,v=sim.outcome(x,j,i,duration)
    if why in ('no_entry','unpriced'):return None
    check(why in ('time','stop'))
    return dict(**price(stake,v),why=why,mark=x.start+entry*3600,ratio=round(v,12))


def timed_only(x,j,i,duration,stake):
    a=i+1
    if min(x.col(j,q,0)for q in range(a,a+duration+1))<=0:return None
    return price(stake,x.col(j,a+duration,0)/x.col(j,a,0))


def line(x,i,ledger,h,arm,feats):
    decision,symbol,entry,sale,reason,ticket,ratio,net,cash=ledger
    check(x.start+3600*i==decision and entry==decision+3600)
    mood,vs=feats[i]
    j=x.syms.index(symbol)
    eligible=[k for k,z in enumerate(vs)if z is not None]
    breadth=sum(vs[k][2]>0 for k in eligible)/len(eligible)
    qualified=[k for k in eligible if rules.score(arm,vs[k],x.syms[k][:-4]in {'BNB','BTC','ETH','SOL'},breadth,mood)is not None]
    check(len(eligible)>=4 and j in qualified and rules.pick(arm,vs,x.syms,mood)==j)
    sol_id=next(k for k,z in enumerate(x.syms)if z.startswith("SOLUS"))
    values={k:leg(x,k,i,h,ticket) for k in set(eligible+[sol_id])}
    pick=values[j]
    check(pick is not None and (pick['mark'],pick['why'],pick['ratio'],pick['net'])==(sale,reason,ratio,net))
    def peer(ids):
        if not ids:return 'no_alternative'
        if any(values[r]is None for r in ids):return 'gap'
        return {metric:Q(sum(values[r][metric] for r in ids),len(ids)) for metric in ('gross','net')}
    return dict(actual=pick,ticket=ticket,sol=values[sol_id],self_sol=j==sol_id,stopped=reason=='stop',
                sol_timed=timed_only(x,sol_id,i,h,ticket)if reason=='time'else None,
                all=peer(eligible),others=peer([k for k in eligible if k!=j]),
                same_rule=peer([k for k in qualified if k!=j]),
                no_zec=peer([k for k in eligible if not x.syms[k].startswith('ZEC')]),
                eligibility=len(eligible),qualified=len(qualified),is_zec=symbol.startswith("ZEC"),at=entry)


def aggregate(lines,field):
    uses=[r for r in lines if isinstance(r[field],dict)]
    z=dict(count=len(lines),compared=len(uses),gaps=sum(r[field]in ('gap',None) for r in lines),
           alone=sum(r[field]=='no_alternative'for r in lines))
    check(z['count']==z['compared']+z['gaps']+z['alone'])
    for kind in ('gross','net'):
        diffs=[Q(r['actual'][kind]-r[field][kind])for r in uses]
        if not uses:
            z[kind]=None
            continue
        a=sum(r['actual'][kind] for r in uses)
        b=sum(Q(r[field][kind])for r in uses)
        check(a-b==sum(diffs))
        z[kind]=dict(selected=a,control=str(b),gap=str(a-b),median=str(statistics.median(diffs)),
                     above=sum(g>0 for g in diffs),equal=sum(g==0 for g in diffs),below=sum(g<0 for g in diffs))
    return z


def balances(lines):
    positive=[r['actual']['net']for r in lines if r['actual']['net']>0]
    negative=[r['actual']['net']for r in lines if r['actual']['net']<0]
    gross=sum(r['actual']['gross']for r in lines)
    net=sum(positive)+sum(negative)
    n=len(lines)
    fixed=n*6200
    paid=sum(r['ticket'] for r in lines)
    return dict(count=n,principal=paid,gross=gross,net=net,fixed=fixed,variable=gross-net-fixed,cost=gross-net,
                positive=len(positive),negative=len(negative),flat=n-len(positive)-len(negative),
                best=max(positive,default=None),worst=min(negative,default=None),
                gain_sum=sum(positive),loss_sum=sum(negative),before_wins=sum(r['actual']['gross']>0 for r in lines),
                cost_reversal=sum(r['actual']['gross']>0 and r['actual']['net']<0 for r in lines))


def describe(lines):
    timed=[t for t in lines if not t['stopped']]
    stops=[t for t in lines if t['stopped']]
    different=[t for t in lines if not t['self_sol']]
    nonzec=[t for t in lines if not t['is_zec']]
    out=dict(ledger=balances(lines),stopped=balances(stops),timed=balances(timed),self_sol=len(lines)-len(different),
             sol=aggregate(lines,'sol'),sol_timed=aggregate(timed,'sol_timed'),sol_other=aggregate(different,'sol'),
             all=aggregate(lines,'all'),others=aggregate(lines,'others'),same_rule=aggregate(lines,'same_rule'),
             no_zec=aggregate(nonzec,'no_zec'),other_all=aggregate(different,'all'),other_others=aggregate(different,'others'),
             eligible_slots=sum(r['eligibility'] for r in lines),
             sol_stop_count=sum(t['sol'] is not None and t['sol']['why']=='stop'for t in lines))
    check(all(t['sol']==t['actual']for t in lines if t['self_sol']))
    check(out['ledger']['net']==out['timed']['net']+out['stopped']['net'])
    return out

def calculate():
    plan=json.loads(read('protocol.json',PLAN))['data']
    receipt=json.loads(read('run01/receipt.json',DIGEST))
    check(receipt['plan']==PLAN)
    for f,pin in plan['rules'].items():read('engine/'+f,pin)
    global rules,sim
    sys.path.insert(0,str(LAB/'engine'))
    import rules,sim
    paths={}
    omitted=[]
    totals={}
    entire=[]
    books={}
    for entry in receipt['records']:
        arm=entry['worker']
        book=json.loads(read(f"run01/arm-{arm:02d}.json",entry['sha']))
        check(book['plan']==PLAN and book['arm']==arm)
        books[arm]=book['books']
    check(sorted(books)==list(range(1,13)))
    for group in ['majors','solana']:
        all_rows=[]
        data=plan['sources'][group]
        tape=sim.Tape(group,data['json'])
        check(H(tape.data)==data['bin'])
        feats={}
        for s in read('inputs/'+group+'.jsonl',data['jsonl']).splitlines():
            i,mood,vs=json.loads(s)
            check(i not in feats)
            feats[i]=(mood,vs)
        try:
            for arm in sorted(books):
                name=group+f'-{arm:02d}'
                trial=books[arm][group]
                r,=[row for row in trial['outcomes'] if row['phase']=='later' and row['scenario']=='standard']
                h=plan['hours'][arm-1]
                check(h==trial['duration'] and r['fee']==3100 and r['bps']==20)
                if r['unresolved']is not None:
                    check(r['net']is None)
                    omitted.append(name)
                    continue
                lines=[line(tape,(t[0]-tape.start)//3600,t,h,arm,feats)for t in r['trades']]
                z=describe(lines)
                check((z['ledger']['net'],z['ledger']['cost'],z['ledger']['positive'],z['ledger']['count'])
                    ==(r['net'],r['cost_total'],r['wins'],r['n']))
                paths[name]=dict(label=trial['label'],hours=h,**z)
                all_rows.extend(lines)
        finally:tape.close()
        totals[group]=describe(all_rows)
        entire.extend(all_rows)
    totals['combined']=describe(entire)
    check(len(paths)==19 and len(omitted)==5 and len(entire)==1255)
    results={}
    for key in ['sol','sol_timed','sol_other','all','others','same_rule','other_all','other_others','no_zec']:
        seen=[v[key]for v in paths.values()]
        whole=[x for x in seen if x['gaps']==0 and x['compared']>0]
        counts=dict(available=sum(x['compared']for x in seen),gaps=sum(x['gaps']for x in seen),
                    alone=sum(x['alone']for x in seen),whole=len(whole))
        for k in ['gross','net']:
            counts[k]=dict(beat=sum(Q(t[k]['gap'])>0 for t in whole),
                 better_trade=sum(t[k]['above']for t in seen if t[k]),
                 tie_trade=sum(t[k]['equal']for t in seen if t[k]),
                 ahead=sum(Q(t[k]['control'])>0 for t in whole))
        print(key,counts['available'],counts['gaps'],counts['alone'],counts['whole'],counts['net'])
        results[key]=counts
    print('median path',paths['solana-06']['ledger'])
    return dict(paths=paths,omitted=omitted,totals=totals,comparisons=results,source=DIGEST,plan=PLAN,
               design=H((HERE/'Plan.md').read_bytes()),method=H(Path(__file__).read_bytes()))

if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode)
    z=calculate()
    print("result",once("Results.json",z))
