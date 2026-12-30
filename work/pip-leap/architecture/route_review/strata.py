"""One anonymous count per mint, for a held-back B-only reliability test."""
from collections import defaultdict,Counter
from pathlib import Path
import json,sys,time
from support import need,v,ref,main,issue,VETO,HOME,sources,categorize
PIN='bd00baf0818b46774ceae2b65302bbeebe4500bc86fab9292ab069feab4e7aaa'
OUT=HOME/'strata-b.json'
DESIGN=HOME/'Strata.json'
FIELDS=('exactly2_total','exactly2_both_sides','three_plus_total','three_plus_both_sides')
COMPLETE=('cost','full_impact')

def counts(entries,baseline):
    bins=defaultdict(lambda:[0,0,0,0])
    reasons=defaultdict(v.Counts)
    for mint,number,kind in entries:
        need(type(number)is int and 2<=number<=4 and type(mint)is str and len(mint)>0,'bad factor')
        need(kind in baseline['route']['all'],'unexpected status')
        reasons['factors'].add(str(number),mint)
        reasons['all'].add(kind,mint)
        offset=0 if number==2 else 2
        bins[mint][offset]+=1
        bins[mint][offset+1]+=int(kind in COMPLETE)
    for k in ('all','factors'):
        need(reasons[k].save()==baseline['route'][k],'source totals')
    records=[dict(zip(FIELDS,values,strict=True))for values in sorted(bins.values())]
    need(len(records)==baseline['mints']and
          sum(r[FIELDS[0]]+r[FIELDS[2]]for r in records)==baseline['reviews'],'mint and row totals')
    return records

def narrow(rows,reasons):
    past=defaultdict(list)
    flagged=set()
    for row in rows:
        c=row.coin
        if ref.warning(c):flagged.add(c.mint)
        key=ref.identity(c)if ref.usable_time(row)else None
        prev=[p for p in past[key]if p.at>=row.at-3600]if key else []
        bits,_,factor=ref.signals(row,prev,c.mint in flagged)
        if key:past[key]=prev+[row]
        if bits['through_holder']and factor>=2:
            need(factor==sum(int(bits[k])for k in ('smart','volume','strength','depth')),'evidence count')
            reason=reasons[row.cycle,c.mint]|dict(at=row.at)
            yield c.mint,factor,issue.status(row.signals,c,reason)

def design():
    need(v.digest(HOME/'Support.json')==PIN and sources()==json.loads(v.read(HOME/'Support.json'))['files'],'support')
    return {name:v.digest(HOME/name)for name in ('strata.py','Strata.md','Support.json','test_strata.py')}
def write(path,b):
    need(path.resolve()==path,'file')
    if path.exists():need(v.read(path)==b,'prior bytes')
    else:
        with path.open('xb')as stream:stream.write(b)
def freeze():
    end=v.verify()['study'][1][1]
    now=time.time()
    need(now<end and not OUT.exists()and not(HOME/'support-b.json').exists()and not DESIGN.exists(),'timing')
    write(DESIGN,v.encode(dict(at=now,files=design())))
    print(v.digest(DESIGN))
def release(pin):
    need(v.digest(DESIGN)==pin,'design lock')
    lock=json.loads(v.read(DESIGN))
    need(lock['files']==design(),'design')
    start,end,_,warm=v.ready_for('b',VETO)
    need(lock['at']<end<time.time(),'closed')
    file=HOME/'support-b.json'
    base=json.loads(v.read(file))
    need(base['label']=='b'and base['lock']==PIN and base['input']==v.digest(HOME/'detail-b.json'),'block')
    rows,_,reasons=main.sample(start,end)
    need(categorize(rows,reasons,warm['stats'],end)==base['groups'],'full comparison')
    result=counts(narrow(rows,reasons),base['groups']['aligned'])
    write(OUT,v.encode(result))
    print(v.digest(file),v.digest(OUT),len(result),[sum(r[k]for r in result)for k in FIELDS])
if __name__=='__main__':
    if sys.argv[1:]==['freeze']:freeze()
    elif len(sys.argv)==3 and sys.argv[1]=='b':release(sys.argv[2])
    else:raise SystemExit('options')
