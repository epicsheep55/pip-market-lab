"""Synthetic-only tests. No observations or generated references saved."""
from hashlib import sha256
from itertools import product
from math import nextafter, inf, nan
from pathlib import Path
from collections import Counter
import json, runpy, sys

HERE = Path(__file__).resolve().parent
SNAPSHOT = HERE.parents[1]/'entry_clock'/'boundary3'/'scratch'
METHOD = 'dbd521cfd9900766a0e65e48f324602ae123eb88cdf22914b3f7fa650bae658d'
PINS = {
    'agents/strength.py':'47e51f3f76c1b10b28ac01be78a84bf2c99ee498df4fb03c94319d52c2a43036',
    'core/storage.py':'05aa5782f3628dc4530c3799d7a5dad59d0d677362c491d23f39671079b49948',
    'live/admission.py':'c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea',
    'live/session.py':'04a6460617d5530a12dcc7ee2c3ca9eb9528f19998dcc12725d205957d320ac6',
    'live/exchange.py':'a5c5816dcd0466f17b1d33ab13029d0101cb17cc0e48a3f11392259ad1dfde11',
    'dashboard/execution_notes.py':'946a29e43175a7b255c6b6e02a6ec4b62424a27876620972666b7f19208ec489',
}
SOL='Buy skipped. The trial swap would move unexpected SOL.'
OLD='Entry quote was older than the price used for the vote.'

def require(x):
    if not x:raise ValueError('check failed')

def pin(p):
    require(p==p.resolve())
    return sha256(p.read_bytes()).hexdigest()

def run():
    require(pin(HERE/'compare.py')==METHOD)
    require(all(pin(SNAPSHOT/k)==v for k,v in PINS.items()))
    classify=runpy.run_path(str(HERE/'compare.py'))['classify']
    # Assemble canonical bytes independently. The two synthetic list items test
    # dictionary sorting, escaped Unicode, whitespace, order and full content.
    evidence,market=[sha256(bytes([n])).hexdigest() for n in (3,7)]
    votes=[dict(z=n,a=chr(233))for n in range(2)]
    d=dict(roster='strength-pool-v1',evidence_hash=evidence,market_hash=market,
           cycle=1,at=1000.5,votes=votes)
    bracket='['+','.join('{"a":"\\u00e9","z":'+str(i)+'}'for i in range(2))+']'
    packet='["strength-pool-v1","'+evidence+'","'+market+'",'+bracket+']'
    key=sha256(packet.encode('ascii')).hexdigest()
    ref=dict(blocked_ballot=key,blocked_cycle=1)
    ok=dict(ref,at=1001,armed=False,pending=False,message=SOL)
    class S(str):pass
    class N(int):pass
    counts,groups=Counter(),Counter()
    def check(group,want,items,decision=d):
        before=repr((decision,items))
        got=classify(decision,items)
        if type(got) is not str or got!=want or before!=repr((decision,items)):
            raise ValueError((group,groups[group],want,got))
        counts[got]+=1
        groups[group]+=1
    check('canonical','sol',[ok])
    check('canonical','sol',[ok],dict(d,votes=[dict(reversed(list(x.items())))for x in votes]))
    check('canonical','absent',[ok],dict(d,votes=votes[::-1]))
    check('canonical','absent',[ok],dict(d,votes=votes+[{}]))
    check('canonical','absent',[ok],dict(d,market_hash=evidence))
    check('canonical','absent',[ok],dict(d,evidence_hash=market))
    check('canonical','sol',[ok],dict(d,at=1001))
    check('canonical','absent',[ok],dict(d,cycle=2))
    for k,v in [('cycle',True),('cycle',1.),('cycle',0),('roster','another-version'),
                ('votes',None),('votes',[nan]),('market_hash',''),('evidence_hash',False),
                ('at',True),('at',inf),('at','1000.5')]:
        check('contract','unresolved',[ok],dict(d,**{k:v}))
    check('unlinked','absent',[])
    check('unlinked','absent',[None,{},[],5,dict(message=SOL,at=1000.5)])
    for k,v in [('blocked_cycle',True),('blocked_cycle',1.),('blocked_cycle','1'),
                ('blocked_cycle',N(1)),('blocked_cycle',2),('blocked_ballot',key.upper()),
                ('blocked_ballot',key[:-1]),('blocked_ballot',key[:10]),('blocked_ballot',S(key)),
                ('blocked_ballot',key+' '),('blocked_ballot',None),('blocked_ballot',[])]:
        other=dict(ok,**{k:v})
        check('unlinked','absent',[other])
        check('unlinked','sol',[other,ok,other])
    for name in ('message','armed','pending','at'):
        check('gates','unresolved',[{k:v for k,v in ok.items() if k!=name}])
    for name in ('armed','pending'):
        for val in (0,True,'false',None,[],0.):
            check('gates','unresolved',[dict(ok,**{name:val})])
    for at in (True,'1001',None,nan,inf,-inf,N(1001),nextafter(1000.5,-inf),nextafter(1060.5,inf)):
        check('gates','unresolved',[dict(ok,at=at)])
    for at,msg in product((1000.5,nextafter(1000.5,inf),1001,nextafter(1060.5,-inf),1060.5),(SOL,OLD)):
        check('gates','sol' if msg==SOL else 'old',[dict(ok,at=at,message=msg)])
    for msg in (None,False,[],{},S(SOL),SOL.lower(),SOL+' ',OLD[:-1],' '+OLD,
                'Entry quote changed pools or predates the ballot evidence',
                'Entry quote did not match the approved pool.',
                'Buy skipped. The SOL balance changed.',
                'Exit delayed. The trial swap would move unexpected SOL.',
                'Buy skipped. The trial swap returned unexpected token amounts.',
                'Buy skipped. The trial swap would move unexpected SOL. Extra detail.',
                'Submitted. New orders paused until final confirmation.'):
        check('other','unresolved',[dict(ok,message=msg)])
    other=dict(ok,blocked_cycle=2,message=OLD)
    check('adjacent','sol',[dict(message=OLD),ok,other,dict(message=SOL)])
    check('adjacent','old',[other,dict(ok,message=OLD),dict(ok,blocked_cycle=3)])
    check('adjacent','absent',[dict(message=OLD,at=d['at']),other,dict(ok,blocked_cycle=3)])
    variants=[ref,ok,dict(ok,message=OLD),dict(ok,at=0),dict(ok,at=999999),
              dict(ok,pending=True),dict(ok,armed=0),dict(ok,message='new reason'),dict(ok,at=nan)]
    for left,right in product(variants,repeat=2):
        check('multiple','ambiguous',[other,left,{},right,other])
    check('multiple','ambiguous',[ok,ok,ok])
    require(set(counts)==set('absent unresolved ambiguous old sol'.split()))
    return dict(method=METHOD,sources=PINS,test=pin(Path(__file__)),synthetic_only=True,
                cases=sum(counts.values()),groups=dict(groups),results=dict(counts))

if __name__=='__main__':
    require(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode)
    result=run()
    raw=(json.dumps(result,sort_keys=True,indent=2)+'\n').encode()
    path=HERE/'Proof.json'
    if not path.exists():
        with path.open('xb')as f:f.write(raw)
    require(path.read_bytes()==raw)
    print(result['cases'],result['results'],pin(path))
