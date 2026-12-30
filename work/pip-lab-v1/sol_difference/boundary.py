"""Two ways to find optimistic feasibility limits. Entirely synthetic, no trading interface."""
from pathlib import Path
from hashlib import sha256
import json,sys,itertools
P=Path(__file__).resolve().parent
def sha(p):return sha256(p.read_bytes()).hexdigest()
def check(q):
    if not q:raise ValueError('boundary reproduction')
def cost(width,bridge,tracker):
    return 2575*(128+width+293*bridge+(128+tracker if tracker else 0))
def possible(cents,entry,deposit):
    # Units of one hundredth of a nanodollar. Prices in cents.
    debit=cents*(entry+deposit);sale=50000*cents
    p=(82000000000-debit)//100000
    return (p>=420000 and p*12000>85*debit//100+sale
            and 5*p*100000>=100*cents*(entry+50000))
def max_price(entry,deposit):
    lo,hi=0,30000
    check(possible(lo,entry,deposit)and not possible(hi,entry,deposit))
    while hi-lo>1:
        mid=(lo+hi)//2
        if possible(mid,entry,deposit):lo=mid
        else:hi=mid
    return lo
def brute(entry,deposit):
    # For each eligible principal in whole microdollars, solve for a price upper bound.
    buy=entry+deposit
    limit=0;witness=0
    for p in range(420000,820001):
        x=min((820000-p)*100000//buy,(12*p*100000-1)//(85*buy+5000000),5*p*100000//(100*(entry+50000)))
        if x>limit:limit=x;witness=p
    return limit,witness
def run():
    ledger={}
    for name,ref in [('sol_movement/SHA256.txt','60872809dd00169e35a3dada444786e178961a4f8af7d68d3a7dc1191a70f588'),('sol_sources/Staged.sha256',None)]:
        root=P.parent/'teams'/name
        if ref:check(sha(root)==ref)
        for ln in root.read_text('utf8').splitlines():
            h,q=ln.split('  ',1)
            target=(root.parent/q).resolve()
            check(target.is_relative_to(P.parent)and sha(target)==h)
        ledger[name]=sha(root)
    rows=[]
    for w,t,z,fee in itertools.product([165,170],[0,1],[0,90,160,256],[21000,50000]):
        setup=cost(w,t,z)
        max_mark=max_price(fee,setup)
        brute_force,principal=brute(fee,setup)
        check(brute_force==max_mark and possible(max_mark,fee,setup)and not possible(max_mark+1,fee,setup))
        check(possible(6000,fee,setup)==(max_mark>=6000))
        if w==165 and t and z==90:check(setup==2070300 and max_mark<6000)
        rows.append(dict(destination=w,bridge=t,tracker=z,entry_fee=fee,setup=setup,
                         last_cent=max_mark,first_incompatible_cent=max_mark+1,first_at_limit_micro=principal))
    rec=dict(checks=400001*len(rows),sources=ledger,bound=sha(P/'Boundary.md'),method=sha(Path(__file__)),rows=rows)
    out=P/'Prices.json'
    data=(json.dumps(rec,indent=2,sort_keys=True)+'\n').encode()
    if not out.exists():
        with out.open('xb')as f:f.write(data)
    check(out.read_bytes()==data)
    print('verified',len(rows),rec['checks'],sha(out))
    print([(r['destination'],r['bridge'],r['tracker'],r['last_cent'])for r in rows if r['tracker']in(0,90)and r['entry_fee']==50000])
if __name__=='__main__':run()
