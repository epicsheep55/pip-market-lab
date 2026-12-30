"""Post-hoc circular displacement of pause dates. It deliberately uses hindsight."""
import sys,json,csv,io,statistics
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import replay as r
from market import *
from completion import verify_original
from engine import Book,Blocked,Sale,Daily
from reportdata import rows,PIN
N=152

class Permutation(Book):
    def review(self):
        if self.day in self.pause:return
        # All 12 using today's strictly historical ranking, independent of the artificial pause sequence.
        old=self.mode
        try:
            self.mode='all'
            super().review()
        finally:
            self.mode=old

def plan():
    verify_original()
    require(digest(load_blob(ROOT/'Receipt.json'))==PIN,'original receipt')
    return {n:digest(load_blob(ROOT/n))for n in ('Pauses.md','timing.py','reportdata.py','completion.py','Receipt.json')}

def run():
    tape,minimum=read()
    dates=tuple(weekly(*WINDOWS['later']))
    require(len(dates)==N,'window')
    obs={d:record(tape,d)for d in dates}
    flags=[not screen(obs[d])[2]for d in dates]
    require(sum(flags)==23,'pause frequency')
    reference={a['case']:a for a in rows('Summary.csv')}
    out=[]
    results=[]
    for bp in (20,50):
        key='later/'+str(bp)+'/matched'
        seen=[]
        for shift in range(N):
            pause={d for i,d in enumerate(dates)if flags[(i-shift)%N]}
            require(len(pause)==23,'timing set')
            current=Permutation(key,tape,minimum,obs)
            current.pause=pause
            line=dict(bp=bp,offset=shift,state='complete',sales='',cost='',net='',day='',name='',reason='')
            try:current.run()
            except Blocked as exc:
                require(shift!=0,'unexpected original block')
                _,d,n,fault=exc.spec
                line.update(state='blocked',day=d,name=n,reason=fault)
            else:
                result=current.summary
                line.update(sales=result.sales,cost=result.cost,net=result.net)
                if shift:
                    seen.append(result.net)
                else:
                    require({k:str(v)for k,v in result._asdict().items()}==reference[key],'original summary')
                    for file,cls,items in [('Sales.csv',Sale,current.sales),('Daily.csv',Daily,current.days)]:
                        expect=[list(q.values())for q in rows(file)if q['case']==key]
                        require([list(map(str,t))for t in items]==expect,'original '+file)
            out.append(line)
        original=int(reference[key]['net'])
        allweeks=int(reference['later/'+str(bp)+'/all']['net'])
        require(seen,'no complete offsets')
        results.append(dict(bp=bp,assessed=len(seen),blocked=N-1-len(seen),
                        median_micro=statistics.median(seen),at_least_original=sum(t>=original for t in seen),
                        profitable=sum(t>0 for t in seen),beat_all=sum(t>allweeks for t in seen),
                        original=original,allweeks=allweeks))
    return out,results

if __name__=='__main__':
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and
            sys.version_info[:2]==(3,12)and __debug__,'isolated Python 3.12')
    if sys.argv[1:]==['seal']:
        print('TimingSeal.json',r.emit('TimingSeal.json',r.enc(dict(utc=r.now(),files=plan()))))
    elif len(sys.argv)==5 and sys.argv[1]in ('score','check'):
        cmd,own,other,other_pin=sys.argv[1:]
        require(other==Path(other).name and other.endswith('.json'),'peer name')
        require(digest(load_blob(ROOT/'independent'/other))==other_pin,'peer lock')
        lock=load_blob(ROOT/'TimingSeal.json')
        require(digest(lock)==own and json.loads(lock)['files']==plan(),'timing lock')
        save=cmd=='score'
        doc=dict(lead=own,peer=other,peer_pin=other_pin)
        if save:r.emit('TimingStart.json',r.enc(dict(**doc,utc=r.now())))
        start=json.loads(load_blob(ROOT/'TimingStart.json'))
        require({k:start[k]for k in doc}==doc,'start')
        records,stats=run()
        require(json.loads(lock)['files']==plan(),'changed')
        result=r.emit('Timing.csv',r.objects(records),save)
        print('Timing.json',r.emit('Timing.json',r.enc(dict(**doc,started=start['utc'],table=result,results=stats)),save))
        print(stats)
    else:raise SystemExit('seal / score|check lead_pin peer_name peer_pin')
