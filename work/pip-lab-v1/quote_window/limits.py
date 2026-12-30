"""Hypothetical times only. No order handling or live inputs."""
from pathlib import Path
import hashlib,itertools,sys,time,json,collections
HERE=Path(__file__).resolve().parent
TRIAL=HERE.parent/'entry_clock'
ARCH=TRIAL/'boundary3'/'scratch'
BIND='0fb7893892e0d3537234b1f094945bd8233d3eeb32f0d369352fa7c7b8c56fae'
def need(v):
    if not v:raise ValueError('inconsistent trial')
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
    need(p.resolve()==p and p.is_relative_to(HERE.parent) and p.is_file() and p.stat().st_size<1024*1024)
    return p.read_bytes()
def seal():
    declaration=read(TRIAL/'Trial-3.json')
    need(sha(declaration)==BIND)
    hashes=json.loads(declaration)
    paths=['data/feeds.py','live/admission.py','live/exchange.py','live/orders.py','live/routes.py','live/session.py']
    for p in paths:need(sha(read(ARCH/p))==hashes[p])
    return dict(source={p:hashes[p]for p in paths},trial=BIND,
        local={n:sha(read(HERE/n))for n in ('Plan.md','tests.py','limits.py')})
def archive(n,data):
    p=HERE/n;need(p.parent==HERE and p.resolve()==p)
    b=(json.dumps(data,ensure_ascii=True,allow_nan=False,indent=2,sort_keys=True)+'\n').encode()
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    need(read(p)==b)
    return sha(b)
def state(offset,age_ms,first,extra):
    need(all(type(x)is int for x in (offset,age_ms,first,extra)))
    need(0<=offset<=9000 and 0<=age_ms<=10000 and 250<=first and extra>=0)
    clock=min(-offset,250-age_ms)
    need(250-clock<=10000)
    if first+extra>1500 or extra>750:return 'outside'
    if first-clock>10000:return 'lost_before'
    if first+extra-clock>10000:return 'lost_during'
    return 'inside'
def within_count(t):
    """Age is tested at +250, Date at start. Count allowable integer seconds separately."""
    dates=len(range(0,1+min(9,(10000-t)//1000)))
    ages=len(range(0,1+min(10,(10250-t)//1000)))
    return dates*ages
def grid():
    times=list(itertools.product(range(250,1501,125),range(0,751,125)))
    total=collections.Counter();groups=collections.Counter()
    for first,d in times:
        nums=collections.Counter(state(r*1000,a*1000,first,d)for r in range(10)for a in range(11))
        need(sum(nums.values())==110)
        if first+d>1500:need(nums['outside']==110)
        else:
            need(nums['inside']==within_count(first+d))
            need(nums['lost_before']==110-within_count(first))
            need(nums['lost_during']==within_count(first)-within_count(first+d))
            key=('mixed'if nums['inside']and nums['inside']<110 else 'fully_covered'if nums['inside']==110 else 'all_expired')
            groups[key]+=1
        total.update(nums)
    return dict(hypothetical=True,grid=len(times)*110,groups=groups,counts=total)
def protective(*,original=10000,observed=10000,dated=0,at=1100,vote=-12000,delay=500,
               age=0,offset=0,matched=True,depth=25000,approval=True,
               exits_clear=True,cancelled=False,monotonic=True,route_clock=True):
    """Necessary conditions for a lab comparison only. Never an entry verdict."""
    if any(type(x)is not bool for x in (matched,approval,exits_clear,cancelled,monotonic,route_clock)):return 'invalid'
    if cancelled or not monotonic or not exits_clear or not approval:return 'stop'
    if not route_clock:return 'unknown_route_age'
    if state(offset,age,at-delay,delay)!='inside':return 'time'
    if dated is None or type(dated)is not int or not vote<=dated<=at or at-dated>30000:return 'mark_time'
    if not matched or depth<25000:return 'pool'
    if not original*97<=observed*100<=original*103:return 'price'
    return 'assumptions_only'
def examples():
    # Each case starts with the same favourable assessment and changes only the listed field(s).
    d={'illustrative':{},'unchanged':dict(dated=-14000),'new_but_older':dict(dated=-13000),
       'worse':dict(observed=10301),'unsupported_date':dict(dated=None),'diff_pool':dict(matched=False),
       'diff_vote':dict(approval=False),'urgent_holding':dict(exits_clear=False),'cancel':dict(cancelled=True),
       'clock_back':dict(monotonic=False),'lost_time':dict(route_clock=False),'less_depth':dict(depth=24999),
       'old_body':dict(age=10000),'slower':dict(delay=751),'late':dict(at=1501),'future':dict(dated=1101)}
    outcomes={k:protective(**q)for k,q in d.items()}
    need([k for k,v in outcomes.items()if v=='assumptions_only']==['illustrative'])
    return outcomes
def timeline():
    # All timestamps invented in ms, anchored to one hypothetical vote decision.
    stamp=-8000;logged=6500
    out=[]
    for check_start,checked,quote in ((5700,6400,-9000),(3000,6400,-23000)):
        need(check_start<=checked<=logged and checked-30000<=quote<stamp)
        out.append(dict(decision=0,notice=logged,market_stamp=stamp,route_start=check_start,
            reference=quote,assessment=checked,gap=stamp-quote,elapsed=checked-check_start,
            possible_time_only=checked-check_start+500<=1500))
    return out
def main(x):
    need(sys.version_info[:2]==(3,12)and sys.flags.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site)
    if x=='seal':
        need(not (HERE/'Design.json').exists())
        print('method',archive('Design.json',dict(stamp=int(time.time()),inputs=seal())));return
    raw=read(HERE/'Design.json')
    need(sha(raw)==x and json.loads(raw)['inputs']==seal())
    result=dict(method=x,calculation=grid(),examples=examples(),illustrations=timeline())
    need(json.loads(raw)['inputs']==seal())
    print('evidence',archive('Grid.json',result),result['calculation'])
if __name__=='__main__':main(sys.argv[1])
