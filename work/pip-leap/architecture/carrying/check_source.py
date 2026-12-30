"""Second reading directly from the original compressed bars. No imports from the replay."""
from pathlib import Path
import json,calendar,hashlib,array,zipfile,io,csv
from decimal import Decimal
from fractions import Fraction
from collections import Counter
BASE=Path(__file__).resolve().parent
ARCHIVE=BASE.parents[2]/'pip-eight-evidence'
CLOCK=calendar.timegm((2025,1,1,0,0,0))
END=calendar.timegm((2026,12,1,0,0,0))
COUNT=(END-CLOCK)//300
def test(x,label):
    if not x:raise ValueError(label)
def price(text):
    major,_,minor=text.partition('.')
    test(major.isdecimal() and len(minor)<=8,'format')
    return int(major+minor.ljust(8,'0'))
def series(c,q,index):
    root=ARCHIVE/('sibling-archive'if q=='USDT'else'candles')
    marks=[array.array('Q',[0])*COUNT for _ in range(4)]
    i=0;files=0
    for src in sorted(index,key=lambda o:o['name']):
        name=src['name']
        if not name.startswith(c+q+'-5m-'):continue
        path=root/(name+'.zip')
        test(path.resolve()==path and hashlib.sha256(path.read_bytes()).hexdigest()==src['sha256'],'hash')
        row_count=0;filled=0
        with zipfile.ZipFile(path)as z:
            test(z.namelist()==[name+'.csv'],'name')
            with z.open(name+'.csv')as h:
                for row in csv.reader(io.TextIOWrapper(h,encoding='ascii')):
                    test(int(row[0])==1000000*(CLOCK+i*300),'time')
                    if int(row[8]):
                        for j,x in enumerate(marks):x[i]=price(row[1+j])
                        filled+=1
                    i+=1;row_count+=1
        test((row_count,filled)==(src['bars'],src['traded']),'number')
        files+=1
    test(i==COUNT and files==23,'complete')
    return marks
def idx(at):
    test(CLOCK<=at<END and at%300==0,'time')
    return (at-CLOCK)//300
def previous(data,t):
    j=idx(t)
    return next((data[i]for i in range(j-1,j-13,-1)if data[i]),None)
def first(data,j):return next((i for i in range(j,j+12)if data[i]),None)
def testrecord(r,values,fee):
    start=idx(r['at']+3600);op,hi,lo,cl=values
    at=first(op,start)
    if r['reason']=='missing_entry':
        test(at is None,'unexpected entry');return
    test(at is not None and op[at]==r['opening']and CLOCK+300*at==r['bought'],'opening')
    # floor(exit micro-USD) must not exceed the threshold rounded down.
    barrier=(17*r['debit']+20*fee*6129)//2000000
    # Solve for the largest integer low price at which that event is possible.
    low_cut=((barrier+1)*op[at]*10**16-1)//(r['amount']*9680325452380952)
    for h in range(72):
        firstbar=start+h*12
        if not any(lo[firstbar:firstbar+12]):
            test(r['reason']=='unresolved','gap');return
        touch=next((u for u in range(firstbar,firstbar+12)if 0<lo[u]<=low_cut),None)
        if touch is not None:
            test(r['reason']=='stop'and r['sold']==CLOCK+touch*300 and r['closing']==lo[touch],'stop')
            return
    at_end=first(op,start+72*12)
    if at_end is None:test(r['reason']=='unresolved','missing timer')
    else:test(r['reason']=='timer'and r['sold']==CLOCK+at_end*300 and r['closing']==op[at_end],'timer')
def timing(v,values):
    op,hi,lo,cl=values
    days=[];results=Counter()
    for ts in range(END-60*86400,END,86400):
        begin=idx(ts+2700)
        if not all(op[begin:begin+78]):continue
        days.append(ts)
        entry=cl[begin+2];label='neither'
        for bar in range(begin+3,begin+75):
            if 100*lo[bar]<=85*entry:label='stop';break
            if 100*hi[bar]>=115*entry:label='target';break
        results[label]+=1
        results['green']+=int(label=='target'or label=='neither'and cl[begin+74]>entry)
    test(days==v['on']and all(results[key]==v['observed'][key]for key in ('green','target','stop','neither')),'day counts')
    return len(days)
def verify():
    raw=(BASE/'Paths.json').read_bytes()
    test(hashlib.sha256(raw).hexdigest()=='364d7465d1ba243509fab624925f9641ad249ec7a5604e61bf6dd570d94d7337','study')
    full=json.loads(raw)
    coins=['JUP','PYTH','RAY'];schedule=full['schedule']
    screens={at['at']:{}for at in schedule}
    count=0;timepoints=0
    for q in ('USDC','USDT'):
        for c in coins:
            tape=series(c,q,full['coverage'][q]['files'])
            if q=='USDT':
                for t,quotes in screens.items():quotes[c]=[previous(tape[-1],t-86400*j)for j in (0,1,28)]
                timepoints+=timing(full['clock'][c],tape)
            for group in full['ledgers']:
                z=group['summary']
                if z['quote']!=q:continue
                for r in group['events']:
                    if r['asset']!=c or r['reason']not in ('missing_entry','timer','stop','unresolved'):continue
                    testrecord(r,tape,z['fee']);count+=1
            del tape
    for r in schedule:
        current=screens[r['at']]
        test(all(all(k)for k in current.values()),'missing indicator')
        ranking=[]
        for x,(a,b,c)in current.items():
            if a>c:ranking.append((Fraction(c,a),x,a<b))
        ranking.sort()
        pick=next((k for _,k,ok in ranking if ok),None)
        test(r['pullback']==pick and r['trend']==(ranking[0][1]if ranking else None),'choice')
        for j in (1,2):test(r['rotation'+str(j)]==(coins[(coins.index(pick)+j)%3]if pick else None),'control')
    out=dict(files=138,decisions=len(schedule),paths=len(full['ledgers']),positions=count,clock=timepoints)
    p=BASE/'Check.json';b=json.dumps(out,sort_keys=True).encode()
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    test(p.read_bytes()==b,'match')
    print(out)
if __name__=='__main__':verify()
