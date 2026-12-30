"""Export only previously released price choices. No reading the live scanner or future packets."""
from pathlib import Path
import hashlib,json,sys,math,csv,io
from datetime import datetime,timezone
HERE=Path(__file__).resolve().parent
HOME=HERE.parents[1]/'director'
PROTOCOL='b339be07499f449861b78d7607125128a7d96cb57c798f934a8885fca43c8d43'
CATEGORIES=('majors','networks','scaling','defi','ai','infrastructure','gaming','payments','memes')
def check(b,kind):
    if not b:raise ValueError(kind)
def sha(b):return hashlib.sha256(b).hexdigest()
def raw(p):
    check(p.resolve()==p and p.is_file()and p.stat().st_size<30000000,'file')
    return p.read_bytes()
def number(x):
    return type(x)in(float,int)and math.isfinite(x)and x>0
def index(records,cols):
    out={}
    for rec in records:
        key=tuple(rec[c]for c in cols)
        check(key not in out,'key collision')
        out[key]=rec
    return out
def unify(n,report,replica):
    check(report['starts']==n==replica['summary']['slots'],'window')
    check(len(report['sources'])==2*n,'sources')
    check(report['sources']==[x['sha256']for x in replica['files']],'input conflict')
    stats=index(replica['status'],['slot','team'])
    check(len(stats)==n*len(CATEGORIES),'teams')
    eligible=index(replica['legs'],['slot','team','symbol'])
    check(len(eligible)==report['fully_cleared'],'leg count')
    def ranked(k):
        return index((v for v in report['records']if v['comparison']==k),['slot','category'])
    rank=ranked('rank');cash=ranked('cash')
    check(set(rank)==set(cash),'different set')
    slots=[]
    for i in range(n):
        bad=False
        groups=[]
        for t in CATEGORIES:
            key=(i,t)
            receipt=stats[key]
            passing=[v for (j,u,_),v in eligible.items()if i==j and t==u and v['yes']>=10]
            check(len(passing)==receipt['passing'],'pick count')
            if receipt['entry_error']is not None:bad=True
            if not passing:
                check(key not in rank,'orphan')
                continue
            leader=cash[key]['asset']
            currency=cash[key]['quote']
            check(currency in('USDT','USDC')and currency==rank[key]['quote'],'quote')
            check(rank[key]['asset']==leader and cash[key]['count']==0,'leader')
            same=[v for v in passing if v['quote']==currency]
            identifiers=rank[key]['peers'].split()
            check(set(identifiers)=={x['symbol']for x in same}
                and len(identifiers)==rank[key]['count']==len(same)and identifiers[0]==leader,'members')
            members=[]
            for symbol in identifiers:
                q=eligible[i,t,symbol];a=q['ask'];b=q['later_bid']
                check(symbol.endswith(currency)and symbol.isalnum()
                     and number(a)and (b is None or number(b))and 10<=q['yes']<=12,'public fields')
                if symbol==leader:
                    check(cash[key]['ask']==a and cash[key]['later_bid']==b,'prices')
                check((b is None)==(symbol in rank[key]['absent_peers'].split()),'missing bid')
                members.append(dict(symbol=symbol,ask=a,later_bid=b))
            groups.append(dict(category=t,quote=currency,leader=leader,members=members))
        slots.append(dict(start=i+1,status='invalid'if bad else 'complete'if groups else 'empty',
            groups=[]if bad else groups))
    return slots
def run(n):
    check(type(n)is int and n in (9,14,60),'window')
    check(sha(raw(HOME/'Ceiling-15.md'))==PROTOCOL,'study')
    f=HERE/f'public-{n:02d}.json'
    r=HOME/'prospective'/('prefix-%02d%s.json'%(n,'-final' if n==60 else ''))
    info=json.loads(raw(f));v=json.loads(raw(r))
    if n==60:
        check(not v['summary_conflicts'] and not v['pair_conflicts'],'certification')
    rows=unify(n,info,v)
    if n<60:
        for field in ['quote','ask','later_bid']:
            x=next(item for item in info['records']if item['comparison']=='cash')
            old=x[field];x[field]='wrong'
            try:unify(n,info,v)
            except ValueError:pass
            else:raise RuntimeError(field)
            x[field]=old
        first=v['status'][0]
        first['entry_error']='synthetic'
        check(unify(n,info,v)[0]==dict(start=1,status='invalid',groups=[]),'invalid')
        print('checks passed',n,'no file')
        return
    explicit=rows[14:]
    check([x['start']for x in explicit]==list(range(15,61)),'order')
    payload=json.dumps(dict(slots=explicit),sort_keys=True,allow_nan=False,separators=(',',':')).encode()
    out=HERE/'ceiling-15-60.json'
    check(out.resolve()==out,'destination')
    if not out.exists():
        with out.open('xb')as g:g.write(payload)
    check(payload==raw(out),'conflicting prior run')
    print(out.name,sha(payload),sha(raw(f)),sha(raw(r)),len(explicit))
if __name__=='__main__':run(int(sys.argv[1]))
