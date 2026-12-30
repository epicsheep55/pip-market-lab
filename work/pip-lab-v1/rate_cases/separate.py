"""Replay two archived public periods. No current data, private inputs, or writes to originals."""
from pathlib import Path
from collections import Counter
import hashlib, sys, json, itertools
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE),str(ROOT/'opening_trial')]
from dated import held,revalue
import subprocess
sys.path.insert(0,str(ROOT/'pump_trial'))
import collect as prior
model=prior.m
PINS = {
  'late':('pump_trial','Design.json','Replay.json',
          '207e9380a5bf8ea2ad1096084509679a2fcbd940b827bc3d784b305786fe6ce1','d3c9388f5bec702928248188001385fa1f6453d53e192e214ef40b53b638a93a'),
  'early':('opening_trial','Design-2.json','Replay-2.json',
          'ba12f5b793f0a10dd84f7a51ff744cc715394b7bee41dc03fd8efb2742c02df2','db622475f436c4e77f9b894ac374541ba134d0ae2a4a73ec4a611f5fda7af864')
}
def check(v,reason):
    if not v: raise ValueError(reason)
def digest(b): return hashlib.sha256(b).hexdigest()
def enc(obj):return (json.dumps(obj,indent=2,sort_keys=True)+'\n').encode()
def save(name,b,allow):
    f=HERE/name
    if f.exists(): check(f.read_bytes()==b,'conflict '+name)
    else:
        check(allow,'no result '+name)
        with f.open('xb') as h:h.write(b)
    return digest(b)
def sources():
    x={}
    for folder,d,s,ds,rs in PINS.values():
        for name,pin in [(d,ds),(s,rs)]:
            check(digest((ROOT/folder/name).read_bytes())==pin,'old evidence')
    for file in [HERE/n for n in ['Plan.md','evaluate.py','dated.py','test.py','Change.md','separate.py','Design.json']]+[
         ROOT/'teams/storage_dates/Sensitivity.json', ROOT/'controls/amounts.json']:
        x[str(file.relative_to(ROOT).as_posix())]=digest(file.read_bytes())
    check(prior.sha(prior.enc(prior.design()))==PINS['late'][3],'late design')
    check(digest((HERE/'Design.json').read_bytes())=='c4e03d6b971402283a9212550d5afcc4d26683081efc3464b3491c4a5ff615b1','first result')
    return dict(files=x,archives=PINS)

def original(name):
    folder,_,data,_,_=PINS[name]
    seals=json.loads((ROOT/folder/data).read_bytes())
    if name=='early':
        import revised
        check(revised.sha(revised.encode(revised.design()))==PINS['early'][3],'early design')
    old=model.session
    calls=[]
    # The legacy parser evaluates observations in the same order for all 18 cases.
    def capture(row,unit,g,kind,first,last):
        result=old(row,unit,g,kind,first,last)
        calls.append((unit,g,kind,row['modern'],first,last,result))
        return result
    model.session=capture
    try:
        baseline=(prior.run if name=='late' else revised.evaluate)()
    finally:
        model.session=old
    check(json.loads(enc(baseline))==seals['results'],'baseline not identical')
    n=baseline['summary']['choices']
    check(len(calls)==18*n,'coverage count')
    return baseline,calls

def product(baseline,calls):
    output=[]
    n=baseline['summary']['choices']
    for index,s in enumerate(baseline['scenarios']):
        dated=[];transitions=Counter()
        for unit,g,kind,modern,first,last,z in calls[n*index:n*(index+1)]:
            check((unit,g,kind)==(s['input'],s['case'],s['accounts']),'order')
            before,after=(held(kind,modern,first,r)for r in (2575,5080))
            new=revalue(z,unit,before,after)
            check((new['locked']==after and new['budget']==(new['reserve']<=model.CAP)
                   and new['fees']==z['fees'] and new['opening']==z['opening']),'case')
            if new['result']!=z['result']:
                check(new['result']=='capacity' and z['result']in ('priced','unpriced'),'transition')
            transitions[z['result']+' to '+new['result']]+=1
            dated.append(new)
        coverage=model.combine(dated)
        check(sum(coverage['outcomes'].values())==sum(transitions.values())==n,'totals')
        first_case=dated[0]
        single=s['single']
        when_blocked=None
        if first_case['result']=='capacity' and single['result']=='priced':
            when_blocked=single['economic']-first_case['locked']
        check(first_case['result'] in ('unpriced','priced','capacity','unavailable'),'outcome')
        output.append(dict(input=s['input'],case=s['case'],accounts=s['accounts'],
                           single=first_case,coverage=coverage,transitions=dict(transitions),
                           hypothetical_if_ignored=when_blocked))
    return dict(prices=[calls[0][4],calls[0][5]],summary=baseline['summary'],scenarios=output)

def main(args):
    if not __debug__:raise RuntimeError('requires enabled checks')
    before=enc(sources())
    if len(args)==3 and args[0]=='sample':
        check(digest(before)==args[1] and args[2] in PINS,'isolated sample')
        data=original(args[2])
        check(before==enc(sources()),'source changed')
        sys.stdout.buffer.write(json.dumps(data,separators=(',',':')).encode())
        return
    if args==['seal']:
        print(save('Design-2.json',before,True));return
    check(len(args)==2 and args[0]in ('score','verify') and
          args[1]==digest(before) and (HERE/'Design-2.json').read_bytes()==before,'design')
    samples={}
    for key in PINS:
        proc=subprocess.run([sys.executable,'-I','-B',str(Path(__file__).resolve()),'sample',args[1],key],
                            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,check=True,timeout=260)
        samples[key]=json.loads(proc.stdout)
        check(samples[key][0]==json.loads((ROOT/PINS[key][0]/PINS[key][2]).read_bytes())['results'],'original')
        print('matched original',key,len(samples[key][1]))
    periods={k:product(*v)for k,v in samples.items()}
    check(before==enc(sources()),'changed')
    out=enc(dict(seal=args[1],rate=5080,periods=periods))
    print(save('Dated-2.json',out,args[0]=='score'))
    for name,value in periods.items():
        for s in value['scenarios']:
            if s['case']=='standard':
                print(name,s['input'],s['accounts'],s['single']['result'],s['single']['reserve'],
                      s['single'].get('spendable'),s['hypothetical_if_ignored'],
                      s['coverage']['outcomes'],s['coverage']['spendable']['gains'])
if __name__=='__main__':main(sys.argv[1:])
