"""Synthetic-only checks. The four staged source files are read as inert text."""
from pathlib import Path
from itertools import product
from collections import Counter
from hashlib import sha256
import ast,json,runpy,sys

HERE=Path(__file__).resolve().parent
SNAPSHOT=HERE.parents[1]/'entry_clock'/'boundary3'/'scratch'
PINS={
    'agents/strength.py':'47e51f3f76c1b10b28ac01be78a84bf2c99ee498df4fb03c94319d52c2a43036',
    'core/market_history.py':'09d61c6646e6871d9977d3ace3b0d6a96686ee140f859beaacd5ae52b4f92aac',
    'data/creator.py':'53268d07fd61e51f15ef632a4fa7ac0a5cc05f4f93df5983847ec707d3188438',
    'data/evidence.py':'3bcaf8eabb82ac15178cbd616a6b300d02aee6adf16ed8da49e578bc3903f40b',
}
METHOD='b8b51bc9ec8e32d00ea5bb163f365c1c948e366b898f3895294f79e450332769'

def check(ok):
    if not ok:raise ValueError('synthetic mismatch')

def pin(path):
    check(path==path.resolve())
    return sha256(path.read_bytes()).hexdigest()

def main():
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    check(METHOD==pin(HERE/'compare.py'))
    for k,v in PINS.items():check(pin(SNAPSHOT/k)==v)
    parsed=ast.parse((SNAPSHOT/'agents/strength.py').read_bytes())
    terms=next(ast.literal_eval(n.value)for n in parsed.body if isinstance(n,ast.Assign)
               and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='WARNINGS')
    local=runpy.run_path(str(HERE/'compare.py'))
    check(local['_TERMS']==terms and len(set(terms))==16)
    family=local['family']
    class SubInt(int):pass
    class SubString(str):pass
    flags=[None,0,1,5,10**50,-1,False,True,0.,1.,float('nan'),'0','',SubInt(1),[],{}]
    texts=[None,False,0,[],b'high risk','','clear','unknown','risk high','not HIGH RISK',
           'creator  sold','creator-sold','high\trisk','adversely','still active?',SubString('DuMpInG')]
    texts.extend('prefix'+t.upper()+'suffix'for t in terms)
    totals=Counter()
    for x,y,z in product(flags,flags,texts):
        counts=(x,y)
        # Complement of the staged warning predicate, expressed as valid clear evidence.
        clear=(isinstance(z,str) and all(v is None or (type(v)is int and v==0)for v in counts)
               and not any(t in z.lower()for t in terms))
        got=family(x,y,z)
        check((got=='none')==clear)
        types_ok=isinstance(z,str) and all(v is None or (type(v)is int and v>=0) for v in counts)
        if not types_ok:check(got=='invalid')
        else:
            i=any(v is not None and v>0 for v in counts)
            j=any(t in z.lower() for t in terms)
            check(got=={(False,False):'none',(False,True):'text',(True,False):'count',(True,True):'both'}[i,j])
        totals[got]+=1
    explicit=[
        (None,None,'','none'),(None,0,'unknown','none'),(1,None,'','count'),
        (0,2,'not HIGH RISK','both'),(0,0,'invalid prior risk flag','text'),
        (None,None,'adversely','text'),(None,None,'creator  sold','none'),
        (-1,0,'high risk','invalid'),(False,1,'high risk','invalid'),(1,1,None,'invalid'),
        (0,0,'warning retained','none'),(0,0,'creator sale or rug warning retained','text')]
    for x,y,z,want in explicit: check(family(x,y,z)==want)
    # Enumerate whether the observed warning could come from the durable set, recent
    # journal or the current predicate. False denotes absence from that source only.
    cases=list(product((False,True),repeat=3))
    explained=[(index,journal)for index,journal,current in cases if not current and (index or journal or current)]
    check(len(explained)==3 and (False,False)not in explained)
    proof=dict(synthetic=True,method=METHOD,sources=PINS,test=pin(Path(__file__)),
               terms=len(terms),grid=sum(totals.values()),outcomes=dict(totals),explicit=len(explicit),
               history_cases=len(cases),noncurrent_source_combinations=len(explained))
    raw=(json.dumps(proof,sort_keys=True,indent=2)+'\n').encode()
    target=HERE/'Proof.json'
    if not target.exists():
        with target.open('xb')as f:f.write(raw)
    check(target.read_bytes()==raw)
    print('Proof.json',pin(target),totals,len(explicit),len(cases))

if __name__=='__main__': main()
