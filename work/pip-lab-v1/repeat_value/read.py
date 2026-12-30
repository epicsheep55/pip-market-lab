"""Extend two frozen studies with public counts only. No live imports or provider calls."""
import sys,time,json,hashlib
from fractions import Fraction as F
from pathlib import Path
from importlib.util import spec_from_file_location,module_from_spec
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
PIN='7de09188d103f8b5806ee02cbe2a9d68a58b444d954b46b19976eda5fb2cb8ee'
ORACLE='2b0758298faafb69279395e875777d7e44df3cf0f13e8f7a2b952fbcf94ade80'
FIRST=1798471800
def need(ok):
    if not ok:raise ValueError('verification failed')
def sha(data):return hashlib.sha256(data).hexdigest()
def raw(f):
    f=LAB/f
    need(f.resolve()==f and f.is_relative_to(LAB)and f.stat().st_size<3000000)
    return f.read_bytes()
def read(f,key=None):
    b=raw(f)
    if key is not None:need(sha(b)==key)
    return json.loads(b)
def put(name,v):
    f=HERE/name
    out=(json.dumps(v,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')
    need(f.parent==HERE and f.resolve()==f)
    if not f.exists():
        with f.open('xb')as g:g.write(out)
    need(raw(f)==out)
    return sha(out)
def load(name,f):
    s=spec_from_file_location(name,LAB/f)
    m=module_from_spec(s)
    s.loader.exec_module(m)
    return m
design=read('repeat_value/Design.json',PIN)
need(design['frozen']<FIRST)
pins=design['inputs']
for f,h in pins.items():need(sha(raw(f))==h)
mod=load('rv122','repeat_value/method.py')
second='teams/repeat_value_review/verify.py'
need(sha(raw(second))==ORACLE)
other=load('confirm122',second)
parent=load('family82','approval_path/run.py')
PP=pins['approval_path/Design.json']
GP=pins['approval_groups/Code.json']
parent.verify(PP)
need(parent.WINDOWS[5][0]==FIRST)
method=parent.method
def references(i,p,g):
    v=read(f'approval_path/Block-{i}.json',p)
    u=read(f'approval_groups/Groups-{i}.json',g)
    a,b=parent.WINDOWS[i]
    need(v==dict(pin=PP,index=i,start=a,end=b,through=b+3600,result=v['result']))
    need(u['i']==i and u['pin']==GP and u['block']==p)
    parent.validate(v['result'])
    t=f'teams/approval_path_check/Checked-Block-{i}.json'
    z='teams/repeat_critique/Checked-'+('0-1-2'if i<=2 else str(i))+'.json'
    pv=read(t)
    need(pv['sha256']==p and pv['design']==PP and pv['verified']is True and not pv['missing'])
    gv=read(z)
    group,=[r for r in gv['blocks']if r['i']==i]
    need(group['references']=='/'.join([g,p,u['notice']]))
    need(group['totals']=={k:v for k,v in u['values'].items()if k!='matrix'})
    return v['result'],u['values'],[sha(raw(t)),sha(raw(z))]
def aggregate(records,a,b,target):
    out={}
    for horizon,(low,high)in method.LIMITS.items():
        sets={k:[]for k in method.SETUPS}
        for rows in records.values():
            picks=[x for x in rows if a<=x['at']<b and x['approved']]
            if not picks:continue
            values={k:[]for k in method.SETUPS}
            for x in picks:
                start=F(str(x['at']))
                endpoint=next((F(str(y['at'])) for y in rows if low<=F(str(y['at']))-start<=high),None)
                why,q=method.follow(rows,x,low,high)
                v=method.inspection(parent.prices,x,q,why,low,high)
                if q is not None:need(endpoint==F(str(q['at'])))
                for k in method.SETUPS:
                    status=v[k]['exact']
                    valid=status in ('low','over') and v['sale_time']=='inside'
                    if valid:
                        need(q is not None and why=='paired' and v['quantity']=='same'and v['decimals']=='both'and v[k]['input']=='screen')
                        need(low<=F(str(q['lot']['sale']))-start<=high)
                    values[k].append((start-a,x['cycle'],None if endpoint is None else endpoint-a,status if valid else 'unknown'))
            for k in sets:sets[k].append(values[k])
        out[horizon]={}
        for k,rows in sets.items():
            answer=mod.totals(rows,high)
            need(answer==other.totals(rows,high))
            allrows=answer['all']
            need(allrows['pools']==target['pools'] and allrows['approvals']==target['approvals'])
            need(allrows['short']==target['additional']and allrows['groups']==target['groups'])
            out[horizon][k]=answer
    return out
def observe(i,p,g):
    a,b=parent.WINDOWS[i]
    need(time.time()>=b+3630)
    reference,groups,checked=references(i,p,g)
    reader=parent.day.gate.visits()
    parse=reader.parse
    base=parent.base
    maps=base.constants()
    reader.parse=lambda v:parent.prices.decorate(v,lambda record:base.lot.item(parse,record),maps)
    rows,excluded=reader.source(a,b+3600)
    visits,audit=base.lot.prepare(reader,rows,excluded,a,b+3600)
    public=method.summary(parent.prices,visits,a,b,audit)
    if public!=reference:raise ValueError('parent count cannot be reproduced from retained visits')
    result=aggregate(visits,a,b,groups)
    for h,by in result.items():
        for k,vals in by.items():
            first=reference[h]['first'][k]['exact']
            need(vals['all']['first_exact']<=first.get('over',0)+first.get('low',0))
            need(vals['all']['first_over']<=first.get('over',0))
    parent.verify(PP)
    return checked,result
def combine(available,indices):
    missing=[i for i in indices if i not in available]
    rows=[available[i] for i in indices if i in available]
    obj=dict(missing=missing,observations=len(rows),counts=None)
    if not rows:return obj
    full={}
    for h in method.LIMITS:
        d={}
        for k in method.SETUPS:
            both={}
            for name in ['all','interior']:
                z=mod.blank()
                for x in rows:mod.merge(z,x[h][k][name])
                mod.check(z);both[name]=z
            d[k]=both
        full[h]=d
    obj['counts']=full
    return obj
def trial():
    from decimal import Decimal as D
    def synthetic(cycle,t,approved=False,cash=618000,units=100,scale=6):
        return dict(approved=approved,at=t,cycle=cycle,pool=('example',),clean=True,quote_kind='bound',proposed=620000,
          lot=dict(buy=D(t-2),sale=D(t-1),entry=620000,units=units,proceeds=cash,cost=D(3000),scale=scale,par=False,price=D(1)),
          observed=dict(observed_at=t-1,price=1))
    n=0
    for section,(lo,hi)in method.LIMITS.items():
        for gap in [120,121]:
            flag='short' if gap==120 else 'later'
            for offset,amount,q,scale,expected in [(0,626001,100,6,'missing'),(1,626001,100,6,'over'),
                (1,626000,100,6,'low'),(1,626001,99,6,'missing'),(1,626001,100,None,'missing'),(1,626001,101,6,'missing')]:
                rows=[synthetic(1,500,True),synthetic(2,500+gap,True),synthetic(3,500+lo,False,626001),
                      synthetic(4,500+gap+lo+offset,False,amount,q,scale)]
                info=aggregate({0:rows},0,10800,dict(pools=1,groups=1+int(gap>120),additional=int(gap==120),approvals=2))
                v=info[section]['none']['all']
                need(v['eligible']==1 and v['still_missing']==int(expected=='missing'))
                need(v['new_'+flag]==int(expected!='missing')and v['over_'+flag]==int(expected=='over'))
                n+=1
            rows=[synthetic(1,500,True,units=101),synthetic(2,500+gap,True),
                  synthetic(3,501+gap+lo,False,626001)]
            info=aggregate({0:rows},0,10800,dict(pools=1,groups=1+int(gap>120),additional=int(gap==120),approvals=2))
            need(info[section]['none']['all']['shared_only']==1)
            n+=1
    need(n==28)
    return n
def main(args):
    need(sys.version_info[:2]==(3,12)and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode)
    spec=dict(plan=PIN,independent=ORACLE,examples=trial(),code=sha(raw(Path(__file__).resolve())),algorithm=sha(raw('repeat_value/method.py')))
    if args==['test']:print('controls',mod.controls(other.totals));return
    if args==['seal']:
        need(not (HERE/'Code.json').exists()and time.time()<FIRST)
        print('sealed',put('Code.json',dict(at=int(time.time()),spec=spec,tests=mod.controls(other.totals))));return
    mode,pin,*args=args
    code=read('repeat_value/Code.json',pin)
    need(code['spec']==spec and code['at']<FIRST and code['tests']==5188)
    if mode=='take':
        idx,p,g=args
        i=int(idx);need(0<=i<7)
        checked,counts=observe(i,p,g)
        x=dict(i=i,code=pin,approval=p,groups=g,checks=checked,counts=counts)
        digest=put(f'Period-{i}.json',x)
        print('period',i,digest,counts['quarter']['none']['all'])
    elif mode=='sum':
        need(len(args) in (5,7))
        present={}
        for i,triple in enumerate(args):
            if triple=='missing':continue
            h,p,g=triple.split('/')
            v=read(f'repeat_value/Period-{i}.json',h)
            reference,groups,checked=references(i,p,g)
            need(v==dict(i=i,code=pin,approval=p,groups=g,checks=checked,counts=v['counts']))
            present[i]=v['counts']
        d=dict(descriptive=combine(present,range(5)))
        if len(args)==7:
            d.update(fresh5=combine(present,[5]),fresh6=combine(present,[6]),fresh=combine(present,[5,6]))
        for name,x in d.items():print(name,x['missing'],x['counts']['quarter']['none']['all']if x['counts'] else None)
        print('sum',put('Summary-'+str(len(args))+'.json',dict(code=pin,refs=args,results=d)))
    else:raise ValueError('mode')
if __name__=='__main__':main(sys.argv[1:])
