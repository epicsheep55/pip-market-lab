"""Run once per command. No market access. Frozen input digests are checked before reading any prices."""
import gc,sys
from bars import *
from clockstudy import study
def execute(pin):
    verify(pin)
    results=[];inputs={};timing={};choices=[]
    for quote in QUOTES:
        tapes,sessions,coverage=load(quote)
        inputs[quote]=coverage
        print(quote,'historical hours missing',coverage['missing'],'delayed opens',coverage['delays'])
        if quote=='USDT':
            choices=[decision(at,tapes)for at in STARTS]
            for coin in COINS:
                timing[coin]=study(sessions[coin])
                print('time machine',coin,timing[coin]['full_days'])
        results.extend(cases(choices,tapes,quote))
        del tapes,sessions
        gc.collect()
    need(len(choices)==167,'periods')
    gate=compare(results)
    out=dict(study=pin,checks=gate,schedule=choices,coverage=inputs,clock=timing,ledgers=results)
    binary=once(HERE/'Paths.json',out)
    compact=dict(source=binary,study=pin,checks=gate,clock=timing,coverage={k:{a:b for a,b in v.items()if a!='files'}for k,v in inputs.items()},
       ledgers=[x['summary']for x in results])
    tiny=once(HERE/'Summary.json',compact)
    print(binary,tiny)
    print(gate)
    print('primary',compact['ledgers'][0])
if __name__=='__main__':
    need(len(sys.argv)==2,'usage')
    if sys.argv[1]=='freeze':lock()
    else:execute(sys.argv[1])
