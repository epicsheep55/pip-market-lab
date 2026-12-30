"""Adapt only closed, attested slots for the timing illustration."""
from collections import defaultdict
import sys
from pathlib import Path
import summary_tick as a
import ballot_tick as b
import observe_tick as o
import timing_math as m

PLAN='a1ce040731b6756ed3fd44c07ca737261115ef5664981de94acfa96d4126f381'
DIR=Path(__file__).resolve().parent
def packet(t,k,i,z):
    p=o.name(k,i)
    m.require(p.name in z)
    if z[p.name] is None:
        m.require(not p.exists());return None
    m.require(o.digest(p.read_bytes())==z[p.name])
    d=o.load_sample(t,k,i,a.LOCK)
    return d if d['status']=='ready' else None

def get_choices(z):
    hashes=dict(z['source'])
    rows=defaultdict(list);pools={};decisions={}
    for r in z['rows']:rows[r['slot']].append(r)
    for i in range(z['n']):
        t=o.START+i*o.FREQ
        d=packet(t,'tick',i,hashes)
        slot=z['slots'][str(i)]
        if d is None:
            m.require(slot['status']=='missing' and not rows[i])
            pools[str(i)]=None
            continue
        m.require(slot['status']=='ready' and slot['received']==d['received'])
        decisions[str(i)]=d['received']
        meta=packet(t-(i%3)*o.FREQ-120,'info',i//3,hashes)
        indexes,selected,_=b.table(meta,d)
        m.require(sorted(r['symbol'] for r in rows[i])==selected)
        pool=[]
        for r in rows[i]:
            if not r.get('passed'):continue
            s=indexes[r['symbol']][0]
            m.require(not r['vetoes'] and r['yes']==r['mask'].count('1') and len(r['mask'])==12)
            m.require(all(r['mask'][j]=='1' for j,k in enumerate(b.panel.AGENTS) if k in b.CORE))
            m.require(r['decision']==d['received'] and r['team']==b.teams.team_for(s.base))
            m.require(all(r[k]==getattr(s,k) for k in ['bid','ask','at','base','quote','minimum']))
            pick={k:r[k] for k in ('symbol','at','base','team','quote','ask','bid','yes','minimum','slot','decision')}
            pool.append(pick|dict(volume=s.volume))
        pools[str(i)]=m.choose(pool)
    return pools,decisions

def selected_history(z,pools):
    needed={(x[0]['symbol'],x[0]['team']) for x in pools.values() if x}
    history=defaultdict(list)
    hashes=dict(z['source'])
    for t,k,i in o.grid():
        if k!='local' or o.name(k,i).name not in hashes:continue
        d=packet(t,k,i,hashes)
        if d is None:continue
        found=set()
        for symbol,team,at,price,bid,ask in d['data']['rows']:
            key=(symbol,team)
            if key not in needed:continue
            m.require(key not in found);found.add(key)
            m.require(at<=d['data']['at']<=d['received'] and 0<bid<ask and price>0)
            history[key].append([d['received'],at,price,bid,ask])
    return history

def run(n):
    check_lock()
    z,digest=a.read_result(n)
    pools,decisions=get_choices(z)
    h=selected_history(z,pools)
    rows=[];evidence={}
    for i in range(n):
        pool=pools[str(i)]
        if not pool:continue
        choice=pool[0]
        window=m.q(choice['decision'])
        obs=[v for v in h[choice['symbol'],choice['team']] if window<=m.q(v[0])<=window+1020]
        evidence[str(i)]=obs
        rows.append(m.measure(choice,obs))
    data=dict(n=n,plan=PLAN,sample=digest,candidates=pools,received=decisions,marks=evidence,rows=rows,
              results=m.report(rows))
    a.retain(a.RESULTS/f'Timing-{n:02d}.json',a.J(data))
    x=data['results']['all']
    print({k:x[k] for k in ['picks','matched','first','later','difference','size','disputes']})

def lock():
    files=['Timing.md','timing.py','timing_math.py','test_timing.py','analysis-lock.json','evidence-lock.json']
    code={fn:o.digest((DIR/fn).read_bytes()) for fn in files}
    m.require(code['Timing.md']==PLAN and code['analysis-lock.json']==a.ANHASH)
    return a.J(code)

def check_lock():
    m.require((DIR/'timing-lock.json').read_bytes()==lock())

if __name__=='__main__':
    if sys.argv[1]=='freeze':
        import time
        m.require(time.time()<o.START)
        v=lock();o.record(DIR/'timing-lock.json',v);print(o.stamp(time.time()),o.digest(v))
    else:
        run(int(sys.argv[1]))
