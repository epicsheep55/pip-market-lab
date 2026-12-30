"""PIP-432. Index existing settlements, without reconstructing a price or a signal."""
from collections import Counter,defaultdict
from datetime import datetime,timedelta
from decimal import Decimal
from itertools import product

WINDOW=('full','restart')
FEED=('kucoin','binance')
FEE=('0','200')
CASES=tuple(product(WINDOW,FEED,FEE))
CLOCK_FIELDS={
    'decision':'decision',
    'exit':'exit',
    'choice':'decision symbol',
    'interval':'entry exit',
    'path':'decision symbol entry exit reason',
    'purchased':'decision symbol units',
    'closed':'decision symbol entry exit reason units',
    'priced':'decision symbol entry exit reason units buy sell',
    'flow':'decision symbol entry exit reason units buy sell debit credit net',
}
NUMBERS=set('units buy sell debit credit net gross settled cap'.split())
START={'full':'2025-08-01T00:00Z','restart':'2026-08-01T00:00Z'}
END='2026-12-01T00:00Z'

def need(b,msg):
    if not b:
        raise ValueError(msg)

def case(row):
    return row['window'],row['feed'],row['micro']

def key(row,fields):
    return tuple(Decimal(row[v]) if v in NUMBERS else row[v] for v in fields.split())

def instant(value):
    stamp=datetime.strptime(value,'%Y-%m-%dT%H:%MZ')
    need(stamp.strftime('%Y-%m-%dT%H:%MZ')==value and stamp.minute==0,'noncanonical bucket')
    return stamp

def trace(sales,reviews,accounts,agreement):
    need(agreement['study']=='PIP-426' and agreement['hold_hours']==72 and
         agreement['entry_delay_hours']==1 and agreement['missing']==agreement['unresolved']==0
         and agreement['accepted_for_live_use'] is False and agreement['passed'] is False,
         'unresolved or changed source')
    need(set(map(case,accounts))==set(CASES) and len(accounts)==8,'case set')
    need(len(reviews)==9744 and len(sales)==420,'coverage')
    tape={}
    for i,r in enumerate(reviews):
        pos=case(r)+(r['decision'],)
        need(case(r) in CASES and pos not in tape,'duplicate review slot')
        tape[pos]=i
    match={}
    prior={}
    account_num=Counter()
    slots=defaultdict(dict)
    for i,r in enumerate(sales):
        c=case(r)
        pos=c+(r['decision'],)
        need(pos in tape and pos not in match,'missing or duplicate funded slot')
        k=tape[pos]
        source=reviews[k]
        need(source['symbol']==r['symbol'] and source['status']=='bought','sale review mismatch')
        t,b,e=map(instant,(r['decision'],r['entry'],r['exit']))
        need(t.hour%6==0 and b==t+timedelta(hours=1),'entry time')
        need(START[c[0]]<=r['decision'] and t+timedelta(hours=73)<instant(END),'horizon')
        need((r['reason']=='time' and e==b+timedelta(hours=72)) or
             (r['reason']=='stop' and b<=e<b+timedelta(hours=72)),'exit label')
        need(c not in prior or t>prior[c],'busy or out of order')
        prior[c]=e
        need(all(Decimal(r[f]).is_finite() for f in NUMBERS) and Decimal(r['units'])>0,'amount')
        account_num[c]+=1
        slots[c][r['decision']]=i
        match[pos]=(k,account_num[c])
    need(all((r['status']=='bought')==(case(r)+(r['decision'],) in match) for r in reviews),
         'one sale per purchase')
    need(account_num=={case(a):int(a['sales']) for a in accounts},'sale denominator')
    entries=[]
    seen={k:{} for k in CLOCK_FIELDS}
    for rank,(original,row) in enumerate(sorted(enumerate(sales),
               key=lambda p:(p[1]['decision'],p[1]['symbol'],CASES.index(case(p[1]))))):
        c=case(row)
        review,n=match[c+(row['decision'],)]
        parent=slots[('full',c[1],c[2])].get(row['decision'])
        need(parent is not None and key(sales[parent],CLOCK_FIELDS['flow'])==key(row,CLOCK_FIELDS['flow']),
             'restart has a new or changed sale')
        out=dict(ledger_i=rank,sale_i=original,review_i=review,account_sale_number=n,
                 matching_full_sale_i=parent,**row)
        for name,fields in CLOCK_FIELDS.items():
            out['first_'+name]=seen[name].setdefault(key(row,fields),rank)
        entries.append(out)
    return entries

def dimensions(rows,reviews):
    groups={}
    for field,cols in CLOCK_FIELDS.items():
        fingerprints=[key(r,cols) for r in rows]
        atoms=Counter(fingerprints)
        with_feed={(r['feed'],k) for r,k in zip(rows,fingerprints)}
        groups[field]=dict(unique=len(atoms),with_feed=len(with_feed),
                           multiplicity={str(n):q for n,q in sorted(Counter(atoms.values()).items())})
    return dict(sales=len(rows),reviews=len(reviews),review_slots=len({r['decision'] for r in reviews}),
                keys=groups)

def exceptions(rows):
    """Keep exact examples of the failure of coarser grouping by time or symbol."""
    def grouped(field):
        bucket=defaultdict(list)
        for row in rows:
            bucket[row['first_'+field]].append(row)
        return bucket
    def differing(a,b):
        return [[r['ledger_i'] for r in group] for group in grouped(a).values()
                if len({r['first_'+b] for r in group})>1]
    return dict(same_clock_different_choice=differing('decision','choice'),
                same_choice_different_path=differing('choice','path'),
                same_path_different_size_count=len(differing('path','closed')),
                matching_flows_across_feeds=[[r['ledger_i'] for r in group]
                    for group in grouped('flow').values() if len({r['feed'] for r in group})>1])

def matched(left,right):
    """Set overlap plus first clock with a difference in each declared fingerprint."""
    pairs={}
    for dim,cols in CLOCK_FIELDS.items():
        a={r['decision']:key(r,cols) for r in left}
        b={r['decision']:key(r,cols) for r in right}
        u,v=set(a.values()),set(b.values())
        pairs[dim]=dict(common=len(u&v),left_only=len(u-v),right_only=len(v-u),
                        first_different=next((t for t in sorted(set(a)|set(b)) if a.get(t)!=b.get(t)),None))
    return pairs

def comparisons(rows):
    buckets={c:[r for r in rows if case(r)==c] for c in CASES}
    out=[]
    for axis in range(3):
        for left in CASES:
            if left[axis]!=CASES[0][axis]:
                continue
            right=left[:axis]+(CASES[-1][axis],)+left[axis+1:]
            a,b=buckets[left],buckets[right]
            if axis==0:
                a=[r for r in a if r['decision']>=START['restart']]
            out.append(dict(axis=('window','feed','fee')[axis],left='|'.join(left),
                             right='|'.join(right),keys=matched(a,b)))
    return out
