"""Check only released readings. Reuse from_bytes at the final endpoint."""
import hashlib,json,sys
from fractions import Fraction as F
from statistics import mean
from collections import Counter,defaultdict
from pathlib import Path
D=Path(__file__).resolve().parent
W=D.parents[1]/'engineering'
E=W/'depth_integer_check.py'
GUARD='c9e7964491bb1c3274153f708d6b939140caca79172023830346febcabf76066'
LOCK='e49a37baa3c5658ec617129463a81010647d1a32ed2852cbee22adbfecc0d32d'
def check(b,why='comparison'):
    if not b:raise ValueError(why)
def digest(p):
    check(p.resolve()==p and p.is_file(),'unexpected file')
    return hashlib.sha256(p.read_bytes()).hexdigest()
check(digest(E)==GUARD)
sys.path.insert(0,str(W))
import depth_integer_check as referee
check(Path(referee.__file__).resolve()==E)
P=723662
DEN=10**5
FEE=50000*6129
LABELS=('JUP','RAY','PYTH')
PAIRS=['WSOL-USDC',*(a+'-'+q for a in LABELS for q in ('USDC','WSOL'))]
MARKS={'entry':'buy','immediate':'immediate','timed':'delayed'}
STYLES={'direct':'direct','bridge':'via'}
def verify_frame(row):
    check(not referee.check_frame(row['slot'],row))
    for name,p in row['pools'].items():
        if not p['ok']:continue
        check(p['fee']<=100000 and 1<=p['spacing']<=1000)
        check(referee.inside(p,p['sqrt']))
        check(p['usable0']>0 and p['usable1']>0)
def match(ours,theirs,view,token,src,amount,counts):
    check(ours['available']==(theirs['output']is not None),'different availability')
    if not ours['available']:
        check('reason'in ours and 'output'in theirs and 'atoms'not in ours)
        counts['omitted']+=1
        return
    check(ours['atoms']==theirs['output'],'atoms')
    local=amount
    ticker=src
    rate=F(1)

    for a,b in zip(ours['legs'],theirs['legs'],strict=True):
        v=view['pools'][b['pool']]
        check(v['ok'] and b['start']==v['sqrt'])
        for x,y in [('gross','gross'),('received','output'),('pool','pool'),('net','net'),
                    ('sqrt_end','end'),('src','in'),('dst','out')]:
            check(a[x]==b[y],x)
        check(ticker==a['src'] and local==a['gross'],'continuity')
        check(a['net']==local*(1000000-v['fee'])//1000000,'fee')
        step=F(v['sqrt'],2**64)**2
        if v['t0']!=ticker:step=1/step
        check(a['received']<a['net']*step)
        check(F(a['spot'])==step)
        check(F(a['drag_bps'])==(1-F(a['received'],local)/step)*10000)
        check(F(a['net_drag_bps'])==(1-F(a['received'],a['net'])/step)*10000)
        rate*=step
        local=a['received'];ticker=a['dst']
        counts['legs']+=1
    check(local==ours['atoms'])
    check(ticker==(token if src=='USDC'else 'USDC'))
    check(F(ours['drag_bps'])==(1-F(local,amount)/rate)*10000)
    check(F(ours['reference'])==(1/rate if src=='USDC'else rate)) # all three labeled assets use 6
    counts['priced']+=1
def reservations(rent):
    output={'standard':1521825,'reuse':0}
    if rent is not None:output.update(one=rent,two=rent*2)
    return output
def check_terms(q,rent):
    u=reservations(rent)
    check(set(q)==set(u))
    for k,t in q.items():
        locked=u[k]*6129
        first=P*DEN+locked+FEE
        check(t['within']==(first<=820000*DEN) and t['deposits']==u[k])
        check(F(t['entry_micros'])*DEN==first and F(t['fee_micros'])*DEN==FEE)

        check(F(t['lock_micros'])*DEN==locked and t['break_even']==-(-(first+FEE)//DEN))
def one_pair(j,a,b,result,rent,cnt):
    verify_frame(a);verify_frame(b)
    check(result['index']==j and len(result['readings'])==6)
    check(a['slot']==str(j)+'a' and b['slot']==str(j)+'b')
    elapsed=(b['clock']-a['clock'])if a['clock']and b['clock']else None
    check(result['elapsed']==elapsed)
    check_terms(result['terms'],rent)
    seen=set()
    diff={k:[]for k in MARKS}
    summary=[]
    for row in result['readings']:
        token,style=row['asset'],row['style']
        key=(token,style)
        check(token in LABELS and style in STYLES and key not in seen)
        seen.add(key)
        other=referee.path_record(a,b,token,style=='bridge')
        for theirs,ours in MARKS.items():
            x=row[ours]
            match(x,other[theirs],b if ours=='delayed'else a,token,'USDC' if ours=='buy'else token,
                P if ours=='buy'else row['buy'].get('atoms'),cnt)
            if ours=='buy'or not x['available']:continue
            out=x['atoms']
            if ours=='immediate':check(out<=P-1)
            check(F(x['difference_bps'])==F(10000*(out-P),P))
            check(F(x['required_rise_pct'])==F(100*(823064-out),out))
            check(set(x['after_costs'])==set(reservations(rent)))
            for name,lock in reservations(rent).items():
                signed=(out-P)*DEN-(100000+lock)*6129
                check(F(x['after_costs'][name])*10**9==signed)
                cnt['net']+=1
        summary.append({'start':j,'asset':token,'style':style,
               **{k:row[k].get('atoms')for k in MARKS.values()}})
    check(len(seen)==6)
    return summary

def verify(count,root=D):
    check(type(count)is int and 1<=count<=9)
    store={};audit={};summary=[];cnt=Counter()
    lock=root/'formula-lock.json'
    check(digest(lock)==LOCK)
    for j in range(1,count+1):
        score=root/'scores'/(str(j)+'.json')
        data=json.loads(score.read_bytes())
        check(data['calc']==LOCK and data['pin']==json.loads(lock.read_bytes())['capture-lock.json'])
        audit[str(j)]=digest(score)
        for tag in ('a','b'):
            name=str(j)+tag
            src=root/'normalized'/(name+'.json')
            check(digest(src)==data['receipts'][name])
            store[name]=src.read_bytes()
        check(data['receipts']['1a']==hashlib.sha256(store['1a']).hexdigest())
        p,q=map(referee.parse,(store[str(j)+'a'],store[str(j)+'b']))
        rent=referee.parse(store['1a'])['rent']
        summary.extend(one_pair(j,p,q,data,rent,cnt))
    coverage=defaultdict(Counter)
    for u,v in zip(summary[::2],summary[1::2],strict=True):
        check(u['start']==v['start']and u['asset']==v['asset'])
        check(u['style']=='direct'and v['style']=='bridge')
        for title,k in MARKS.items():
            a,b=u[k],v[k]
            which='neither'if not a and not b else 'both'if a and b else 'direct_only'if a else 'via_only'
            coverage[title][which]+=1
    check(sum(coverage['entry'].values())==3*count)
    check(len(summary)==count*6 and cnt['omitted']+cnt['priced']==18*count)
    if count==9:
        cross=referee.from_bytes(store)
        check(not cross['faults']and cross['principal_micro_usdc']==P)
        for t in MARKS:check(coverage[t]==Counter(cross['coverage'][t]))
    return dict(steps=count,verification=cnt,scores=audit,engineering=GUARD,
        sources={k:hashlib.sha256(v).hexdigest()for k,v in store.items()},
        coverage=coverage,observations=summary,rent=rent)

if __name__=='__main__':
    n=int(sys.argv[1])
    a=verify(n)
    dst=D/'checked'
    check(dst.resolve()==dst)
    dst.mkdir(exist_ok=True)
    body=(json.dumps(a,separators=(',',':'),sort_keys=True)+'\n').encode()
    name=dst/('pairs-%02d.json'%n)
    if name.exists():check(name.read_bytes()==body)
    else:
        with name.open('xb')as f:f.write(body)
    print(n,digest(name),a['verification'],dict(a['coverage']))
