"""Apply the checked continuation rule to pre-existing, unchanged availability schedules."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from day import *
stored=runpy.run_path(str(HERE2/'check.py'))['stored']
PIN='4352f1fad4c9fa19863d510790f8ad9ba70ee2d7384eaa03c4cd6319b698b7d6'
FP='d270378737cc1a473472b1f063e993a221565f3f25e8d6d59d994260651f18af'
NO='2cdf1bb81a41edeb649ceb35c03fb9bf191fcbc9c6d94a93fbe06902dbf63da8'
TESTS=(*v.TICKERS,'TAO+ZEC')
def original():
    rec=stored()
    assert hashed(HERE2/'Agreement.json')==PIN
    assert hashed(HERE2/'check.py')==data(HERE2/'Agreement.json')['program']
    assert hashed(DIR/'Availability-inputs.json')==FP and hashed(DIR/'Limited.json')==NO
    for label in ('Availability-inputs.json','Limited.json'):
        for name,h in data(DIR/label)['files'].items(): assert hashed(DIR/name)==h
    choices=defaultdict(dict)
    for r in rows(DIR/'Availability-choices.csv'):
        p,sym=r['period'],r['omitted']
        assert p in ('early','later')and sym in TESTS
        seq=choices[p,sym]
        stamp,s=r['decision_utc'],r['symbol']
        assert stamp not in seq and s not in sym.split('+') and s in ('',*v.TICKERS)
        seq[stamp]=s
    hashlist=set()
    for r in rows(DIR/'Availability-schedules.csv'):
        if r['omitted']=='full':continue
        p=r['period']
        seq=choices[p,r['omitted']]
        assert list(seq)==calendar(PERIODS[p])
        h=sha(','.join(seq.values()).encode('ascii'))
        assert h==r['sha256'] and (p,h)not in hashlist
        hashlist.add((p,h))
    assert len(choices)==len(hashlist)==16
    metadata=dict(agreement=PIN,picks=FP,baseline=NO,source=hashed(HERE2/'missing.py'),plan=hashed(HERE2/'Missing.md'),
                  distinct_schedules=len(hashlist),review_rows=sum(map(len,choices.values())))
    return metadata,choices
def rollover(r):
    return (r['entry'],r['first_exit'],r['first_reason'],D(r['units']),D(r['buy']),D(r['first_sell']),
          D(r['debit']),D(r['first_credit']),D(r['first_net']),D(r['first_gross']))
def reuse(choices):
    first,_,_=library(nominations())
    for r in rows(ROOT/'Opportunities.csv'):
        k=r['venue'],int(r['micro']),r['decision'],r['symbol']
        if k not in first:first[k]=r['status'],norm(r)if r['status']=='ok'else None,'timing'
    for r in rows(DIR/'Limited-sales.csv'):
        k=key(r)
        if v.terms(D(r['settled'])-D(r['net']))==TICKET:
            assert first.setdefault(k,('ok',norm(r),'limited'))[:2]==('ok',norm(r))
    known={}
    for r in rows(HERE2/'Sales.csv'):
        if int(r['micro'])not in FEES:continue
        k=key(r)
        cap=v.terms(D(r['settled'])-D(r['net']))
        assert cap==TICKET
        assert first.setdefault(k,('ok',rollover(r),'prior'))[:2]==('ok',rollover(r))
        record='ok',norm(r),int(r['renewals']),'verified'
        assert known.setdefault((*k,cap),record)==record
    for r in rows(HERE2/'Reviews.csv'):
        if r['state'] in ('close','open')and int(r['micro'])in FEES:
            k=key(r)
            assert first.setdefault(k,(r['state'],None,'refusal'))[:2]==(r['state'],None)
    return first,known
def trial(base,seq,market,rules,first,known,count):
    p,m=base['period'],base['micro']
    lo,end=PERIODS[p]
    busy=lo-1
    money=D(8)
    top=D(0)
    token=Counter()
    out=[]
    steps=Counter()
    for stamp,s in seq.items():
        d=v.epoch(stamp)
        if not s:steps['blank']+=1;continue
        if d<=busy:steps['busy']+=1;continue
        if d+25*v.H>=end:steps['late']+=1;continue
        key1=p,m,stamp,s
        cap=v.terms(money)
        k=(*key1,cap)
        if k in known:
            status,rec,extensions,method=known[k]
            count[method]+=1
        else:
            try:
                status,record,method=initial(market,rules[s],key1,money,first)
                count['first_'+method]+=1
                if status!='ok':rec,extensions=None,0
                else:
                    event=[]
                    rec=further(market[s],rules[s],D(m)/1000000,record,end,event)
                    extensions=sum(e['action']=='extend' for e in event)
                    count['new_exit_checks']+=1
            except Absent as e:
                raise RuntimeError('WITHHELD',base,stamp,s,e.what,str(money-e.debit)) from e
            known[k]=status,rec,extensions,'repeated'
        steps[status]+=1
        if status!='ok':
            assert status in ('close','open')
            continue
        integrity_total=rec[7]-rec[6]
        assert integrity_total==rec[8] and rec[6]<=cap
        busy=v.epoch(rec[1])
        assert d+v.H<=busy<end and rec[0]==v.iso(d+v.H)
        assert rec[2]in ('time','stop') and (busy-d-v.H)<=DAY*(1+extensions)
        money+=rec[8]
        assert money>=0
        token[s]+=rec[8]
        top=max(top,rec[8])
        out.append(dict(**base,decision=stamp,symbol=s,**dict(zip(SOLD,rec,strict=True)),settled=money,renewals=extensions))
    assert steps.total()==len(seq) and len(out)==steps['ok'] and money==8+sum(token.values())
    assert not token.keys()&set(base['omitted'].split('+'))
    return dict(**base,sales=len(out),cash=money,no_best=money-top,no_asset=money-max([D(0),*token.values()]),
                 refusals=steps['close']+steps['open'],busy=steps['busy'],blank=steps['blank'],late=steps['late'],unresolved=0),out
def price_all(save,pin):
    source,choices=original()
    assert hashed(HERE2/'Missing-input.json')==pin and data(HERE2/'Missing-input.json')==source
    baseline={(a['period'],a['omitted'],int(a['micro'])):D(a['cash']) for a in rows(DIR/'Limited-accounts.csv')}
    ctrl={(a['period'],int(a['micro'])):D(a['cash']) for a in rows(HERE2/'Accounts.csv')}
    assert len(baseline)==32
    first,known=reuse(choices)
    book,rules,_,_=module['inputs']()
    tape,meta=history.other()
    assert json.loads(pack(meta))==data(HERE/'transfer/Receipt.json')['extra_archive']
    small=history.slice_market(tape,*EARLY,v)
    del tape
    ac,tx=[],[]
    check={}
    count=Counter()
    for (p,omit),seq in choices.items():
        tests=[]
        for m in FEES:
            base=dict(period=p,omitted=omit,micro=m)
            q,sales=trial(base,seq,small if p=='early'else book,rules,first,known,count)
            q['daily']=baseline[p,omit,m]
            q['full']=ctrl[p,m]
            ac.append(q);tx.extend(sales)
            tests.append(dict(cash=q['cash']>8,no_best=q['no_best']>8,hundred=q['sales']>=100,beat=q['cash']>q['daily']))
        checks={name:all(t[name]for t in tests)for name in tests[0]}
        checks['all']=all(checks.values())
        check[p+'|'+omit]=checks
    summary={p:{name:sum(check[p+'|'+symbol][name]for symbol in v.TICKERS)for name in checks}for p in ('early','later')}
    proof=dict(pins=pin,sales=len(tx),accounts=len(ac),counts=dict(count),checks=check,summary=summary,files={
        k:keep(HERE2/k,table(what),save)for k,what in [('Missing-sales.csv',tx),('Missing-accounts.csv',ac)]})
    print(keep(HERE2/'Missing-receipt.json',pack(proof),save),len(tx),summary,dict(count))
    for q in ac:print(q['period'],q['omitted'],q['micro'],q['sales'],*(round(q[i],6) for i in ('cash','daily','no_best')))
if __name__=='__main__':
    mode,*rest=sys.argv[1:]
    if mode=='seal':
        pins,_=original()
        print(keep(HERE2/'Missing-input.json',pack(pins),True),pins['distinct_schedules'],pins['review_rows'])
    elif mode in ('save','verify'):price_all(mode=='save',*rest)
    else:raise SystemExit('seal, save, verify')
