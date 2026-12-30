"""PIP-187 independent selection upper bound. Run with isolated Python 3.12."""
from collections import Counter
from datetime import UTC,datetime
from itertools import combinations,product
from math import floor
from pathlib import Path
from struct import Struct
import hashlib,json,sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
PINS={
    'protocol.json':'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0',
    'run01/receipt.json':'d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e',
    'teams/week_reference/Screen.json':'b71350adcbe47608de97e83bd1e5528b653ce77a156a04762469ef97adbed654',
}
RATES={'standard':(20,3100),'stress':(50,6200)}
HOUR=3600

def require(ok,why):
    if not ok: raise ValueError(why)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def read(path,expected):
    data=(LAB/path).read_bytes()
    require(sha(data)==expected,'changed '+str(path))
    return data

def utc(month):
    return int(datetime.fromisoformat(month+'-01T00:00:00+00:00').timestamp())

def changes(size,ratio):
    result={}
    for label,(basis,fee) in RATES.items():
        factor=(10000-basis)/10000
        gross=floor(size*(factor**2)*ratio)
        result[label]=gross-(size+2*fee)
    require(result['standard']>=result['stress'],'cost dominance')
    return result

class Hours:
    triple=Struct('<3d')
    def __init__(self,group,pins):
        at='inputs/'+group+'.'
        info=json.loads(read(at+'json',pins['json']))
        self.start=info['start']
        self.count=info['hours']
        self.symbols=info['symbols']
        self.data=read(at+'bin',pins['bin'])
        require(info['group']==group and info['sha']==pins['bin'] and
                len(self.data)==len(self.symbols)*self.count*56,'hour inventory')
    def get(self,asset,stamp):
        offset,extra=divmod(stamp-self.start,HOUR)
        require(extra==0 and 0<=offset<self.count,'hour range')
        loc=(self.symbols.index(asset)*self.count+offset)*56
        start,_,low=self.triple.unpack_from(self.data,loc)
        return start,low

def settle(series,symbol,decision,hold):
    buy=decision+HOUR
    due=buy+HOUR*hold
    p=series.get(symbol,buy)[0]
    if p<=0:
        return ('canceled',buy,None)
    for t in range(buy,due,HOUR):
        start,low=series.get(symbol,t)
        if start<=0:
            return ('unresolved',t,None)
        if low<=.85*p:
            return ('stop',t,min(.85,start/p))
    q=series.get(symbol,due)[0]
    return ('time',due,q/p) if q>0 else ('unresolved',due,None)

def check_calendar(series,calendar,authority,hold):
    """Fix every original attempt in time and size. Ignore the earlier weekly gate."""
    cash=8_000_000
    left,right=utc(authority['start']),utc(authority['end'])
    last=left-1
    priced=[]
    all_rows=[]
    counts=Counter()
    open_lot=None
    for decision,symbol,size,status,_ in calendar['events']:
        require(open_lot is None and left<=decision and decision%21600==0 and decision>last,
                'overlap or additional decision after interruption')
        require(decision+(hold+1)*HOUR<right,'expiry outside calendar')
        require(size==max((t for t in range(420000,620001,10000)
                           if 10*(t+6200)<=cash and t+6200<=820000),default=0) and size,
                'original standard stake')
        reason,stamp,r=settle(series,symbol,decision,hold)
        last=stamp
        counts[status]+=1
        if status=='canceled':
            require(reason=='canceled','canceled purchase')
        elif status=='unresolved':
            require(reason=='unresolved','missing exit')
            open_lot=dict(decision=decision,asset=symbol,entry=decision+HOUR,unknown=stamp,size=size)
        else:
            require(status=='closed' and reason in ('time','stop'),'sale classification')
            net=changes(size,r)
            cash+=net['standard']
            expected=[decision,symbol,decision+HOUR,stamp,reason,size,round(r,12),net['standard'],cash]
            require(expected==authority['trades'][len(priced)],'original sale')
            priced.append(dict(decision=decision,symbol=symbol,stake=size,exit=stamp,reason=reason,
                               **net))
        all_rows.append([decision,symbol,size,reason,stamp,net['standard'] if r is not None else None,
                         net['stress'] if r is not None else None])
    require(all(calendar[k]==counts[k] for k in ('closed','canceled','unresolved')),'schedule counts')
    require(authority['unresolved']==open_lot and authority['audit'].get('no_entry',0)==counts['canceled'],
            'unpriced inventory')
    require(authority['n']==len(priced)==len(authority['trades']) and
            cash-8_000_000==authority['closed_net'],'standard reconciliation')
    require(authority['net']==(cash-8_000_000 if open_lot is None else None),'terminal reconciliation')
    return all_rows

def dynamic(amounts):
    """For each exact cardinality, maximize sum. Prefer earlier events on ties."""
    cells=[(0,())]
    for i,amount in enumerate(amounts):
        cells.append(None)
        for k in range(i+1,0,-1):
            old,indices=cells[k-1]
            updated=old+amount
            if cells[k] is None or updated>cells[k][0] or (
                updated==cells[k][0] and indices+(i,)<cells[k][1]):
                cells[k]=updated,indices+(i,)
    return cells

def optimistic(frontier,minimum):
    if minimum>=len(frontier):
        return None
    return max(frontier[minimum:],key=lambda p:(p[0],-len(p[1])))

def exhaustive(values):
    best=[]
    for length in range(len(values)+1):
        eligible=[(sum(values[i] for i in locations),locations)
                  for locations in combinations(range(len(values)),length)]
        best.append(max(eligible,key=lambda x:x[0]))
    return best

def synthetic():
    checked=0
    for size in range(7):
        for values in product((-2,0,3),repeat=size):
            table=dynamic(values)
            brute=exhaustive(values)
            require(table==brute,'exhaustive exact counts')
            for least in range(size+2):
                want=max(brute[least:],key=lambda p:p[0],default=None)
                require(optimistic(table,least)==want,'minimum count')
            checked+=1
    require(optimistic(dynamic([6]*99),100) is None,'too few sales')
    require(optimistic(dynamic([1]*101),100)[0]==101,'more than 100 profitable')
    require(optimistic(dynamic([-1]*100),100)[0]==-100,'forced losses')
    require(optimistic(dynamic([0]*103),100)==(0,tuple(range(100))),'tie and zero')
    require(optimistic(dynamic([1]*99+[-10,-2]),100)[0]==97,'choose smallest loss')
    require(changes(620000,1)=={'standard':-8678,'stress':-18585},'charges at par')
    require(changes(620000,.85)['standard']==-101306,'stop price change')
    class Fake:
        touched={}
        @classmethod
        def get(cls,s,t):
            return cls.touched.get(t//HOUR,(10.,9.))
    fixtures=[({1:(10.,8.5)},('stop',HOUR,.85)),({1:(0.,0.)},('canceled',HOUR,None)),
              ({4:(0.,0.)},('unresolved',4*HOUR,None)),({13:(0.,0.)},('unresolved',13*HOUR,None)),
              ({13:(12.,4.)},('time',13*HOUR,1.2)),({5:(7.,6.)},('stop',5*HOUR,.7))]
    for prices,want in fixtures:
        Fake.touched=prices
        require(settle(Fake,'virtual',0,12)==want,'timing fixture')
    return dict(exhaustive_arrays=checked,thresholds=5,charges=2,timing=len(fixtures))

def retain(name,data):
    path=HERE/name
    if not path.exists():
        with path.open('x',encoding='ascii',newline='\n') as fp:
            json.dump(data,fp,sort_keys=True,separators=(',',':'),allow_nan=False)
            fp.write('\n')
    require(json.loads(path.read_bytes())==data,'prior evidence '+name)
    return sha(path.read_bytes())

def recorded(name,details,new=False):
    p=HERE/name
    if new and not p.exists():
        retain(name,{'utc':datetime.now(UTC).isoformat(),'bound':details})
    require(json.loads(p.read_bytes())['bound']==details,'record changed '+name)
    return sha(p.read_bytes())

def inventory():
    meta=json.loads(read('protocol.json',PINS['protocol.json']))['data']
    receipt=json.loads(read('run01/receipt.json',PINS['run01/receipt.json']))
    require(receipt['plan']==PINS['protocol.json'],'receipt plan')
    require(all([case,bp,fee] in meta['scenarios'] for case,(bp,fee) in RATES.items()),'cost terms')
    reference=json.loads(read('teams/week_reference/Screen.json',PINS['teams/week_reference/Screen.json']))
    bars={g:Hours(g,meta['sources'][g]) for g in ('majors','solana')}
    verified={}
    for r in receipt['records']:
        rule=r['worker']
        archive=json.loads(read(f'run01/arm-{rule:02}.json',r['sha']))
        require(archive['arm']==rule and archive['plan']==PINS['protocol.json'],'archived identity')
        for group,series in bars.items():
            official=archive['books'][group]
            hold=meta['hours'][rule-1]
            require(hold==official['duration'],'scheduled period')
            for actual in official['outcomes']:
                if actual['phase']=='explore' or actual['scenario']!='standard':
                    continue
                phase=actual['phase']
                key=f'{group}|{rule}|{phase}'
                j={'validation':1,'later':2}[phase]
                require([actual['start'],actual['end']]==meta['periods'][group][j:j+2] and
                        key not in verified and actual['id']==rule and actual['group']==group,
                        'account or chronology')
                schedule=reference[key]
                rows=check_calendar(series,schedule,actual,hold)
                verified[key]=schedule,rows
    require(len(verified)==48 and reference.keys()==verified.keys(),'all original tracks')
    return verified

def describe(values):
    """A separate optimization for each cost rate on each complete history."""
    n=len(values)
    frontier=dynamic(values)
    positive=max((i for i,(cash,_) in enumerate(frontier) if cash>0),default=0)
    selected=optimistic(frontier,100)
    out=dict(all_net=sum(values),wins=sum(a>0 for a in values),flat=values.count(0),
             losses=sum(a<0 for a in values),count_shortfall=max(0,100-n),
             maximum_profitable_count=positive,minimum_losses_removed=n-positive if positive else None,
             minimum_removed_at_100=n-positive if positive>=100 else None,
             profitable_count_shortfall=max(100-positive,0))
    if selected is None:
        out.update(dict.fromkeys(('best_count','best_net','strict_shortfall','best_gain',
                                 'without_best','remaining_count')))
    else:
        optimum,subset=selected
        gain=max([0]+[values[j] for j in subset])
        require(sum(values[j] for j in subset)==optimum and len(subset)>=100,'subset')
        require((optimum>0)==(positive>=100),'threshold consistency')
        out.update(best_count=len(subset),best_net=optimum,strict_shortfall=max(0,1-optimum),
                   best_gain=gain,without_best=optimum-gain,remaining_count=len(subset)-int(gain>0))
    return out

def record(schedule,rows):
    gap=next((i for i,x in enumerate(rows) if x[3] in ('canceled','unresolved')),len(rows))
    clear=gap==len(rows)
    require(clear==(schedule['canceled']+schedule['unresolved']==0),'gap handling')
    result={k:schedule[k] for k in ('scheduled','closed','canceled','unresolved')}
    require(len(rows)==result['scheduled'],'scheduled count')
    result.update(status='COMPLETE' if clear else 'UNRESOLVED',prefix=gap,
                  first_gap=None if clear else rows[gap][0],rows=rows,
                  standard=describe([r[5] for r in rows]) if clear else None,
                  higher=describe([r[6] for r in rows]) if clear else None)
    return result

def thresholds():
    all_zero=describe([0]*100)
    require(all_zero['strict_shortfall']==1 and all_zero['remaining_count']==100 and
            all_zero['minimum_losses_removed'] is None,'no strictly positive subset')
    short=describe([3]*99)
    require(short['best_net'] is None and short['maximum_profitable_count']==99 and
            short['minimum_losses_removed']==0 and short['minimum_removed_at_100'] is None,'count')
    split=describe([110]+[-1]*109+[-1000])
    require(split['maximum_profitable_count']==110 and split['minimum_removed_at_100']==1
            and split['best_net']==11 and split['best_count']==100 and
            split['without_best']==-99 and split['remaining_count']==99,'two optimizations')
    stop=describe([1]+[-1]*99)
    require(stop['strict_shortfall']==99 and stop['maximum_profitable_count']==1,'negative allowed')
    tie=describe([1]+[0]*99+[-1])
    require(tie['maximum_profitable_count']==100 and tie['minimum_losses_removed']==1 and
            tie['all_net']==0 and tie['strict_shortfall']==0,'strict improvement')
    known=[[i,'X',620000,'time',i+1,1,1] for i in range(103)]
    for reason in ('canceled','unresolved'):
        rows=known[:15]+[[15,'X',620000,reason,16,None,None]]+known[16:]
        plan=dict(scheduled=103,closed=102,canceled=int(reason=='canceled'),unresolved=int(reason=='unresolved'))
        result=record(plan,rows)
        require(result['standard'] is None and result['higher'] is None and
                result['first_gap']==15 and result['prefix']==15,'unknown remains unknown')
    return 7

def seal(create):
    checks=synthetic()
    checks['summaries']=thresholds()
    pins={name:sha((HERE/name).read_bytes()) for name in
          ('ceiling.py','Design.md','../Plan.md','../Schema.md')}
    return recorded('Frozen.json',dict(inputs=PINS,files=pins,synthetic=checks),create)

def main():
    require(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode,'use Python 3.12 -I -S -B')
    require(len(sys.argv)==2 and sys.argv[1] in ('seal','score'),'seal or score')
    locked=seal(sys.argv[1]=='seal')
    if sys.argv[1]=='seal':
        print(locked)
        return
    rows=inventory()
    results={key:record(*rec) for key,rec in rows.items()}
    require(seal(False)==locked,'source changed')
    document=retain('Bounds.json',results)
    info=dict(seal=locked,result=document,calendars=len(results),
              complete=sum(r['status']=='COMPLETE' for r in results.values()),
              attempted=sum(len(r['rows']) for r in results.values()),
              verified_sales=sum(r['closed'] for r in results.values()))
    print(recorded('Result-check.json',info,True),info)

if __name__=='__main__':
    main()




