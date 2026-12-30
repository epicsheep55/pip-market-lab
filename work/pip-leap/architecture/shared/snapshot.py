"""Manually take just one eligible snapshot, using the existing public localhost reader."""
from pot import *
import sys,time

QA=ROOT.parents[2]/'pip-market-qa'
APP=ROOT.parents[3]/'outputs/crypto_consensus'
def version(p):
    actual={name:digest(safe(APP/name)) for name in p['before']}
    ok,=[k for k in ('before','upgrade')if p[k]==actual]
    return ok

def project(p,which,v,now,label):
    stop=p['split']if which=='a'else p['end']
    m=v['metrics']
    need(m['saved']is True and 0<=exact(now)-exact(m['as_of'])<=120,'stale report')
    need({t['team'] for t in v['teams']}==set(TEAMS)|{'other','stable'},'universe')
    events=[{k:x[k]for k in NAMES}for x in v['events']if p['start']<=x['at']<stop]
    data=dict(phase=which,version=label,retrieved=now,digest=digest(dump(v)),protocol=LOCK,
              health={k:m[k]for k in META},events=events)
    packet(p,which,data)
    return data

def collect(which):
    need(which in ('a','b')and __debug__,'select')
    p=protocol()
    stop=p['split']if which=='a'else p['end']
    dest=ROOT/('snapshot-'+which+'.json')
    need(not dest.exists()and dest.resolve()==dest,'existing sample')
    need(p['wait']<=time.time()-stop <p['wait']+p['window'],'time gate')
    need(digest(safe(QA/'checkteams.py'))==p['source'],'reader')
    state=version(p)
    sys.path.insert(0,str(QA))
    from checkteams import live
    payload=live()
    now=time.time()
    need(version(p)==state,'changed build')
    result=project(p,which,payload,now,state)
    with dest.open('xb')as f:f.write(dump(result))
    need(safe(dest)==dump(result),'verification')
    print(which,digest(safe(dest)),stamp(now),state,len(result['events']),result['health'])
    if which=='b'and (ROOT/'snapshot-a.json').is_file():
        summary(dict(a=load(safe(ROOT/'snapshot-a.json')),b=result))
        print('Prior sample matches')

if __name__=='__main__':collect(sys.argv[1])
