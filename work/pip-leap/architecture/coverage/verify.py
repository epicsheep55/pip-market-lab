"""Check every reported subtotal without access to any runtime."""
from metrics import ROLES,WALLET,ORDER,SIZES,CATS,need
import math

def fixed(z,fields):
    need(type(z)is dict and set(z)==set(fields.split()),'fields')
def counts(z,valid,top,strict=False):
    need(type(z)is dict and set(z)<=set(valid)and (not strict or len(z)==len(valid)),'count keys')
    need(all(type(k)is str and type(v)is int and 0<=v<=top for k,v in z.items()),'count type')
    return sum(z.values())
def check(m):
    fixed(m,'n stages markets roles totals risk aligned pairs additional price_sizes')
    n=m['n']
    need(type(n)is int and 0<=n<=100000)
    s=m['stages'];a=m['markets'];v=m['roles'];q=m['risk']
    order=['start',*ORDER]
    counts(s,order,n,True);counts(a,order,n,True)
    need(s['start']==n)
    for k,b in zip(order,order[1:]):
        need(s[k]>=s[b]and a[k]>=a[b]and s[k]>=a[k]and s[k]-s[b]>=a[k]-a[b],'steps')
    need(a[order[-1]]<=s[order[-1]])
    votes=counts(v,ROLES,n,True)
    need(all(v[k]==0 for k in WALLET))
    t=m['totals'];need(counts(t,'0123456789',n)==n and sum(int(i)*x for i,x in t.items())==votes,'ballots')
    need(counts(q,'cleared rug_veto macro_veto both_veto'.split(),n)==n)
    need(q.get('cleared',0)+q.get('macro_veto',0)==s['rug']==v['RUG_GUARD'])
    need(q.get('cleared',0)+q.get('rug_veto',0)==v['MACRO_CHIEF'])
    need(s['actual_macro']<=q.get('cleared',0) and s['liquidity']<=v['LIQUIDITY_WARDEN'] and s['migrated']<=v['MIGRATION'])
    extra=m['additional']
    need(counts(extra,'01234',n)==s['holder']and sum(extra.get(k,0)for k in '234')==s['two_plus'])
    x=m['aligned'];p=m['pairs'];valid=['impact','cost','possible','no_mark']
    need(counts(x,CATS,n)==s['two_plus'])
    pairs=counts(p,valid,n)
    need(pairs<=n and all(x.get(k,0)<=p.get(k,0)for k in valid))
    need(s['verified']==s['impact']+x.get('impact',0)and s['impact']==s['cost']+x.get('cost',0)and s['cost']==x.get('possible',0),'prices')
    amt=m['price_sizes'];fixed(amt,'all_pairs modeled strict')
    last=None
    for key,ref in [('all_pairs',pairs),('modeled',s['cost']),('strict',s['actual_macro'])]:
        z=amt[key];counts(z,'quotes different same 420000 620000 820000 fits'.split(),ref)
        need(z.get('quotes',0)==ref==sum(z.get(str(i),0)for i in SIZES))
        need(z.get('same',0)==z.get('820000',0)==ref-z.get('different',0))
        need(z.get('fits',0)==0,'size and fee')
        if last is not None:need(all(last.get(k,0)>=v for k,v in z.items()),'subset')
        last=z
    return pairs

def audit(d):
    fixed(d,'block start end complete max_gap issues ledger observed')
    j=d['block'];n=d['ledger']['n'];o=d['observed']
    need(type(j)is int and j in range(4))
    need(d['start']==(1798366440 if not j else 1798398000+(j-1)*21600)and d['end']==d['start']+21600)
    need(type(d['max_gap']) in (float,int) and 0<=d['max_gap']<=21600)
    need(type(d['complete'])is bool)
    issues=d['issues']
    need(type(issues)is dict and len(issues)<=64 and all(k in {'wallet role','candidate_records','file_issues','other','state','checksum','identity','cycle','ballot','malformed','duplicate'}and type(v)is int and v>=0 for k,v in issues.items()))
    if d['complete']:need(n>0 and issues==dict(candidate_records=n) and d['max_gap']<=180)
    pairs=check(d['ledger'])
    counts(o,'n tokens cycles missing oversized fields both priced'.split(),n,True)
    need(o['n']==n and o['both']==d['ledger']['risk'].get('cleared',0)and pairs<=o['priced'])
    need(bool(n)==bool(o['cycles'])==bool(o['tokens'])and o['missing']+o['fields']<=n)
    return True
