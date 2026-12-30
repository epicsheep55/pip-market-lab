"""Offline admission bounds and counterfactual exits following fixed public observations."""
from pathlib import Path
import sys,json,io,csv,zipfile,hashlib
from collections import Counter,defaultdict
from fractions import Fraction as F
HOME=Path(__file__).resolve().parent
TRIAL=HOME.parent/'pump_trial'
COST=HOME.parent/'teams/pump_admission'
sys.path[:0]=[str(HOME),str(TRIAL)]
import stage
import collect as trial
import marks
from value import ENT,OUT,Snapshot,GAS,session,charge,liquidation
from marks import D,sha,enc
from stage import ck
DESIGN='207e9380a5bf8ea2ad1096084509679a2fcbd940b827bc3d784b305786fe6ce1'
ARCHIVE='d3c9388f5bec702928248188001385fa1f6453d53e192e214ef40b53b638a93a'
REVIEW='169d3df174ce5747bda1576f039d8bcef1fdc3779c007d6e208f3267b093b043'
BIND='e5b771ae98f2f27abd6355e9e5ce7a1c7c433f6b34fc6c4cda614d93c9ac9133'
def packet(p):
    return json.loads(p.read_bytes())
def signed(p,h):
    b=p.read_bytes()
    ck(sha(b)==h)
    return json.loads(b)
def put(f,result):
    p=HOME/f
    ck(p==p.resolve()and p.parent==HOME)
    b=enc(result)
    if not p.exists():
        with p.open('xb')as h:h.write(b)
    ck(b==p.read_bytes())
    return sha(b)
def original():
    ck(sha(enc(trial.design()))==DESIGN)
    p=signed(TRIAL/'Replay.json',ARCHIVE)
    ck(p['seal']==DESIGN)
    signed(COST/'Checks.json',REVIEW)
    signed(HOME.parent/'teams/pump_replica/comparison.json',BIND)
    return p['results']
def code():
    original()
    src=HOME.parents[2]/'outputs/crypto_consensus'
    return dict(active={k:sha((src/k).read_bytes())for k in ('core/limits.py','live/admission.py','live/book.py','live/preflight.py')},
        study=ARCHIVE,admission=REVIEW,comparison=BIND,implementation={k:sha((HOME/k).read_bytes())for k in (
           'Plan.md','track.py','track_v2.py','Change.md','Design.json','stage.py','test.py','odd-first.txt')})
def bars():
    marks.extract(False)
    _,raw=marks.files()
    with zipfile.ZipFile(io.BytesIO(raw))as z:
        s=list(csv.reader(io.StringIO(z.read(z.namelist()[0]).decode('ascii')),strict=True))
    out={}
    for r in s:
        n=D(r[4])*1000000
        ck(n==int(n)>0 and int(r[8])>0)
        out[(int(r[6])+1)//1000000]=int(n)
    return out
def build():
    slots=defaultdict(set)
    deals=defaultdict(set)
    before={};program={}
    seen=[];winner=None
    for t,d in trial.past.feed(Counter()):
        if trial.past.canon(t,d)!='kept':continue
        p=t.pool
        if t.ts<ENT-5:
            slots[p].add(t.slot);deals[p].add((t.slot,t.idx));program[p]=t.token_2022
            before[p]=trial.interpret(t,d)
            continue
        if winner is None:
            winner=min(slots,key=lambda p:(-len(slots[p]),-len(deals[p]),p))
        if p!=winner:continue
        event=trial.interpret(t,d)
        obs=trial.observation(before[p],event)
        before[p]=event
        if ENT<=t.ts<OUT+60:seen.append((t.ts,obs))
    ck(winner and seen and ENT<=seen[0][0]<ENT+60 and type(seen[0][1])is Snapshot)
    return dict(modern=program[winner],slots=len(slots[winner]),transactions=len(deals[winner])),seen
def picks(events,interval,marks,stop):
    entry=events[0][0]
    cursor=1
    for start in range(entry+interval,stop,interval):
        while cursor<len(events)and events[cursor][0]<start:cursor+=1
        if cursor==len(events)or events[cursor][0]>=min(start+interval,stop):
            yield start-entry,None,'blank_interval',None
        else:
            sec,view=events[cursor]
            yield start-entry,sec-start,view,marks[(sec//60)*60]
def price_exit(snap,lot,price):
    haircut,g=GAS['standard']
    tag,raw=liquidation(snap,lot,price,haircut)
    return tag,raw,charge(price,g)
def reserve(price):
    # Dollars per SOL are in micros. Keep fractions before any rounding.
    first=F(price*5050000,10**9)
    return [dict(minimum=q,provisional=str(first),required=str(first+q),limit=800000,fit=first+q<=800000)
             for q in (400000,420000)]
def results():
    record=original();stats,observed=build()
    ck(stats==record['summary']['lead'])
    prices=bars();ref=trial.inputs()[1];entry,opening=observed[0]
    late=next(v for t,v in observed if t>=OUT)
    ck(isinstance(late,Snapshot))
    probes=reserve(ref[0])
    ck(not any(v['fit']for v in probes))
    account={**stats,'buy':opening,'sell':late}
    windows={n:list(picks(observed,n,prices,OUT+60))for n in (10,30)}
    output=[]
    for s in record['scenarios']:
        if s['case']!='standard':continue
        key=s['accounts'];face=s['input']
        original_terms=session(account,face,'standard',key,*ref)
        ck(original_terms==s['single']and original_terms['result']=='priced')
        base=face+charge(ref[0],50000)+original_terms['locked']
        for n,checks in windows.items():
            position=stage.Position(original_terms['quantity'],face,base)
            data=stage.simulate(position,checks,price_exit)
            output.append(dict(accounts=key,principal=face,cadence=n,timed=original_terms['spendable'],
               passive=original_terms['passive'],scanned=len(checks),path=data))
    ck(len(output)==12)
    return dict(acquisition_prohibited=True,reserve=probes,lead=stats,buy_delay=entry-ENT,paths=output)
def main(args):
    ck(__debug__ and sys.version_info[:2]==(3,12))
    if args==['freeze']:
        ck(not (HOME/'Paths-2.json').exists())
        print(put('Design-2.json',code()))
    else:
        ck(len(args)==2 and args[0]in('score','verify'))
        v=code()
        ck(sha(enc(v))==args[1]and signed(HOME/'Design-2.json',args[1])==v)
        out=dict(seal=args[1],results=results())
        ck(v==code())
        if args[0]=='score':print(put('Paths-2.json',out))
        else:
            ck((HOME/'Paths-2.json').read_bytes()==enc(out))
            print('confirmed',sha(enc(out)))
        print(out['results']['reserve'])
        for z in out['results']['paths']:
            r=z['path'];s=r['conditional']
            print(z['principal'],z['accounts'],z['cadence'],r['counts'],s['closed_change'],s['remaining'],s['available_change'])
if __name__=='__main__':main(sys.argv[1:])
