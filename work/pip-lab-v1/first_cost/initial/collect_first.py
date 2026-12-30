"""Aggregate only from the exact sealed period on the public scanner. No wallet or network."""
from pathlib import Path
import json,sys,time,re
ROOT=Path(__file__).resolve().parent
SOURCE=ROOT.parent/'screen_size'
sys.path[:0]=[str(ROOT),str(SOURCE)]
import bound as b,measure as base
check=base.check
day=base.day
LOCK='42977f943f97585b44521957d9d50aa62199b4094cf00d66991483e0151ba828'
check(Path(base.__file__).resolve()==SOURCE/'measure.py')
check(Path(b.__file__).resolve()==ROOT/'bound.py')
def save(name,thing):
    p=ROOT/name;check(p==p.resolve()and p.parent==ROOT)
    body=day.reader.enc(thing)+b'\n'
    if not p.exists():
        with p.open('xb')as f:f.write(body)
    check(body==day.blob(p),'conflicting output')
    return day.sha(body)
def method():
    base.verify(LOCK)
    return dict(source=LOCK,files={n:day.sha(day.blob(ROOT/n))for n in ['Plan.md','bound.py','collect_first.py','test.py']},
                groups=list(b.GROUPS),cases=[b.name(c)for c in b.CASES])
def guard(pin):
    prior=day.confirmed(ROOT/'Design.json',pin)
    check(prior['method']==method()and prior['at']<base.BLOCKS[0][0])
def parent(i,pin):
    w=day.confirmed(SOURCE/f'Block-{i}.json',pin)
    check(w['index']==i and w['pin']==LOCK and (w['start'],w['end'])==base.BLOCKS[i])
    base.validate(w['result'])
    return w['result']
def compute(i,recorded):
    start,end=base.BLOCKS[i]
    assets=base.constants()
    reader=day.gate.visits()
    parse=reader.parse
    reader.parse=lambda v:base.prices.decorate(v,lambda z:base.lot.item(parse,z),assets)
    try:rows,skipped=reader.source(start,end)
    finally:reader.parse=parse
    visits,audit=base.lot.prepare(reader,rows,skipped,start,end)
    rebuilt=base.prices.count_groups(reader,visits,start,end,audit)
    check(day.reader.enc(rebuilt)==day.reader.enc(recorded),'historical counts changed')
    out=b.sample(visits,set(reader.VETOES))
    day.fixed_only(out)
    b.matches(out,recorded)
    return out
def report(o):
    for tag in ('approved','all_approvals','risk','quoted'):
        print(tag,[o[tag][k]['n']for k in b.KINDS])
def take(pin,i,old):
    guard(pin)
    check(0<=i<10)
    start,end=base.BLOCKS[i]
    check(time.time()>=end+30 and not (ROOT/f'Block-{i}.json').exists())
    src=parent(i,old)
    out=compute(i,src)
    guard(pin)
    check(src==parent(i,old))
    value=dict(index=i,pin=pin,parent=old,start=start,end=end,counts=out)
    print('block',i,save(f'Block-{i}.json',value))
    report(out)
def total(pin,parent_pin,hashes):
    guard(pin)
    n=len(hashes)
    check(n in (5,10) and time.time()>=base.BLOCKS[n-1][1]+30)
    main=day.confirmed(SOURCE/f'Review-{n}.json',parent_pin)
    check(main['pin']==LOCK and main['periods']==len(main['ids'])==n)
    record=[];compared=[]
    for i,h in enumerate(hashes):
        path=ROOT/f'Block-{i}.json'
        if h=='missing':
            check(not path.exists())
            continue
        row=day.confirmed(path,h)
        check(row['index']==i and row['pin']==pin and row['parent']==main['ids'][i])
        check((row['start'],row['end'])==base.BLOCKS[i])
        obj=parent(i,row['parent'])
        b.matches(row['counts'],obj)
        compared.append(obj);record.append(row['counts'])
    out=b.merge(record) if record else None
    if out:
        combined=base.merge(compared)
        combined['scan']['gap_ceiling']=max(row['scan']['gap_ceiling']for row in compared)
        base.validate(combined);b.matches(out,combined)
        if len(record)==main['available']:check(combined==main['summary'])
    cells=b.project(out)if out else None
    day.fixed_only(out);day.fixed_only(cells)
    obj=dict(ids=hashes,pin=pin,available=len(record),parent=parent_pin,counts=out,projections=cells)
    print('total',n,save(f'Summary-{n}.json',obj))
    if out:report(out)
def main(args):
    check(sys.version_info[:2]==(3,12)and __debug__)
    if args==['freeze']:
        plan=method()
        check(time.time()<base.BLOCKS[0][0]and not(ROOT/'Design.json').exists())
        print('pin',save('Design.json',dict(at=time.time(),method=plan)))
    elif len(args)==4 and args[0]=='take':take(args[1],int(args[2]),args[3])
    elif args[0]=='total':total(args[1],args[2],args[3:])
    else:raise ValueError('usage')
if __name__=='__main__':main(sys.argv[1:])
