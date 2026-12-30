"""Explicit switch with a double observation of a between-scan gap. Use only after owner authorization."""
import sys,os,contextlib,time,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from deploy_files2 import *
import subprocess
STOP=STATE/'STOP'
DISARM=STATE/'DISARM'
def fresh(t,now,age):
    return type(t)in(int,float) and 0<=now-t<age
def flat(v):
    return isinstance(v,dict) and v.get('positions')==[] and v.get('pending')is False
def lockset(names):
    return tuple(locked(STATE/(n+'.lock')) for n in names.split())
def account():
    v=read(STATE/'account-view.json')
    check(flat(v),'account busy or unavailable')
    check(v.get('funded') is True,'no public account state')
    return v
def checked_out(v):
    return flat(v)and v.get('armed')is False and v.get('authorized')is False
def state():
    return read(STATE/'status.json')
def inactive_rows(s):
    rows=s.get('scans')
    return (isinstance(rows,list)and 0<len(rows)<=3 and
        all(isinstance(r,dict) and r.get('cycle')==s.get('cycle') and r.get('approved')is False
        and r.get('entered')is False and isinstance(r.get('votes'),list)and len(r['votes'])==12 for r in rows))
def gap(reserved=False):
    s=state();v=account();u=s.get('portfolio',{})
    p=read(STATE/'supervisor.json');g=read(STATE/'guardian.json')
    b=read(STATE/'signals.json');h=health(STATE);now=time.time()
    check(not (STATE/'STOP').exists(),'manual stop')
    check(s.get('mode')=='live'and s.get('paper')is False and s.get('interval')==30,'configuration changed')
    check(flat(u) and p.get('positions')==0,'positions or unavailable')
    if s.get('phase')!='watching' or not fresh(s.get('at'),now,22) or s.get('next_scan_at',0)<now+7:return None
    check(inactive_rows(s),'approval or unconfirmed decision')
    if not (s.get('run_id') and s['run_id']==p.get('run_id')==b.get('run_id')
            and type(s.get('cycle')) is int and s['cycle']==p.get('cycle')==b.get('cycle')
            and s.get('pid')==p.get('worker_pid') and g.get('guardian_id')
            and p.get('guardian_id')==g['guardian_id'] and fresh(b.get('at'),now,30)):return None
    if not(h.get('healthy')is True and h.get('workers_online')==h.get('workers_with_recent_ballots')==12
            and h.get('guardian_fresh')and h.get('supervisor_fresh')):return None
    if lockset('guardian supervisor worker')!=(True,True,True):return None
    if not ((STATE/'DISARM').is_file() and checked_out(v) and checked_out(u) and u.get('connected') is False):
        return None
    if lockset('launch execution active')!=(reserved,)*3:return None
    if not (fresh(v.get('as_of'),now,40) is False and not s.get('fault_streak')):return None
    x=state()
    if not (x.get('phase')=='watching'and x.get('run_id')==s['run_id']and x.get('cycle')==s['cycle']
            and inactive_rows(x)and checked_out(x.get('portfolio')) and x.get('next_scan_at',0)>time.time()+6
            and not STOP.exists() and DISARM.is_file()):return None
    return (s['cycle'],s['run_id'],g['guardian_id'])
def double_gap():
    until=time.monotonic()+100
    while time.monotonic()<until:
        a=gap()
        if a:
            time.sleep(.2)
            if gap()==a:return a
        time.sleep(.35)
    raise RuntimeError('no healthy idle window')
def warnings():
    store=open_index(STATE)
    seed=json.loads(blob(ROOT/'work/pip-strategy-lab/market-warning-seed.json','dc10fcb7ffe54a262fa6d1c312ad9ad03ac551e39365fdbdd982ff796407a519'))
    check(set(seed['mints'])<=set(store),'missing warning')
    return set(store)
def state_fingerprint(path):
    st=path.stat()
    check(path.is_file() and path.resolve()==path and st.st_ino and st.st_nlink==1,'unexpected stop file')
    return (st.st_dev,st.st_ino,st.st_mtime_ns,st.st_size,sha(blob(path)))

def park():
    # On Windows rename refuses an existing target. Prepare a distinct mtime
    # before publication so even a same-tick Path.touch() is unambiguous.
    check(os.name=='nt' and not STOP.exists() and DISARM.is_file(),'watch only')
    seed=STATE/('pause-'+os.urandom(12).hex()+'.tmp')
    with seed.open('xb') as handle:
        handle.write(b'watch-only source update\n')
        handle.flush();os.fsync(handle.fileno())
    mark=946684800000000000
    os.utime(seed,ns=(mark,mark))
    proof=state_fingerprint(seed)
    check(proof[2]==mark,'timestamp unsupported')
    os.rename(seed,STOP)
    check(state_fingerprint(STOP)==proof,'stop ownership uncertain')
    return proof

def unpark(proof):
    check(DISARM.is_file() and state_fingerprint(STOP)==proof,'owner stop or unknown state')
    saved=STATE/('consumed-'+os.urandom(12).hex()+'.tmp')
    try:
        os.rename(STOP,saved)
        check(state_fingerprint(saved)==proof and not STOP.exists(),'stop changed')
        saved.unlink()
        check(not STOP.exists() and DISARM.is_file(),"owner stop")
    except BaseException:
        try:STOP.touch(exist_ok=False)
        except FileExistsError:pass
        raise
    check(not STOP.exists() and DISARM.is_file(),'owner stop')
def reserved():
    return lockset('launch execution active')==(True,True,True)
def drained(previous,stamp,retained=False):
    check(reserved() and DISARM.is_file() and state_fingerprint(STOP)==stamp,'stop or lock changed')
    check(lockset('guardian supervisor worker')==(retained,)*3,'scanner locks')
    check(checked_out(account()),'account changed')
    s=state()
    check(s.get("cycle")==previous[0] and s.get("run_id")==previous[1] and inactive_rows(s)
          and s.get("phase")=="stopped" and checked_out(s.get('portfolio'))
          and s['portfolio'].get("connected")is False,'unconfirmed final snapshot')
    check(all(read(STATE/(n+".json")).get("state")=="stopped" for n in ("guardian","supervisor")),'stop status')

def snapshot(s,h,previous):
    import re,math
    rows=s["scans"]
    now=time.time()
    sources=s.get("sources",{})
    reports=re.fullmatch(r"([0-6])/([1-6]) reports?",str(sources.get("RugCheck","")))
    monitor=s.get("quote_monitor",{})
    current=(monitor.get("cycle")==s.get("cycle") and monitor.get("at")==s.get("at"))
    check(s.get("cycle")==previous+1 and current and type(rows) is list,'first batch missing or invalid')
    missing=len(rows)-int(reports[1]) if reports and int(reports[2])==len(rows) else (None if rows else 0)
    totals={"candidates":len(rows), "reports":None if missing is None else len(rows)-missing,
           "omissions":missing,"requested":monitor.get('requested'),"complete":monitor.get('complete'),
           "now_ms":math.ceil(now*1000),"fresh_until_ms":math.floor(monitor["fresh_until"]*1000),
           "workers":min(h["workers_online"],h["workers_with_recent_ballots"]),"risk_outage":s.get("risk_outage"),
           "holds":sum(bool(f) for f in (s.get("feed_outages"),s.get("fault_streak"),not h.get("connected")))}
    proof={"at":now,"published":s.get("at"),"cycle":s["cycle"],"counts":totals,
           "skipped":monitor.get("skipped"),"failed":monitor.get("failed"),
           "approved":sum(r.get("approved") is True for r in rows),
           "vote_counts":[len(r.get("votes",[])) for r in rows],
           "vetoed":sum(bool(r.get("vetoes")) for r in rows)}
    record("First.json",proof)
    print("First completed scan",proof,flush=True)

def launch(previous, upgraded):
    check(reserved() and DISARM.is_file() and not STOP.exists(),'restart conflict')
    check(checked_out(account()) and not any(lockset('guardian supervisor worker')),'restart interlock')
    then=time.time()
    # Same watch-only child as main.start(), retaining the three custody locks
    # and the stop-respecting command line through its first publication.
    flags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    args=[sys.executable,'-B','-X','utf8',str(SRC/'main.py'),'supervise',
          '--interval','30','--limit','3','--preserve-stop']
    child=subprocess.Popen(args,cwd=SRC,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL,creationflags=flags)
    until=time.monotonic()+126
    observed=None
    while time.monotonic()<until:
        check(reserved() and DISARM.is_file() and not STOP.exists() and checked_out(account()),'stop or account changed')
        check(child.poll() is None,'new watch process stopped')
        s=state()
        g=read(STATE/'guardian.json')
        p=read(STATE/'supervisor.json')
        if (s.get("at",0)>=then and s.get('phase')=='watching' and s.get('run_id') not in (None,"",previous[1])):
            h=health(STATE)
            generation=(g.get("guardian_id"),p.get("run_id"),g.get("pid"),p.get("pid"),s.get("pid"))
            check(observed in (None,generation),'scanner changed after first reading')
            if not main.started(then-1,g,p,s) or g.get('guardian_id')==previous[2]:
                time.sleep(.08)
                continue
            if observed is None and upgraded:
                check(h.get("connected") and reserved() and DISARM.is_file() and not STOP.exists(),
                      "first scan unlinked")
                snapshot(s,h,previous[0])
                observed=generation
            v=s.get('portfolio',{})
            if (main.started(then-1,g,p,s) and g.get('guardian_id')!=previous[2] and
                    checked_out(v) and v.get('connected') is False and
                    all(lockset('guardian supervisor worker')) and h.get('connected')
                    and h.get('workers_online')==h.get('workers_with_recent_ballots')==12
                    and inactive_rows(s)):
                if upgraded:
                    check(child.poll() is None and generation==observed and reserved() and DISARM.is_file()
                          and not STOP.exists() and checked_out(account()),"ready guard")
                    record('ready.json',dict(at=time.time(),watch_only=True,verified=sha(manifest),
                           first_observed_cycle=previous[0]+1,independent_readiness=True,
                           cycle=s['cycle'],ballots=[len(x['votes']) for x in s['scans']],
                           healthy=h['healthy'],warnings=len(warnings())))
                print('Watch-only scanner resumed, cycle',s['cycle'],'upgrade',upgraded,flush=True)
                return
        time.sleep(.26)
    raise RuntimeError("startup not confirmed")

def install():
    tests=receipt()
    check(not(HERE/'installed.json').exists(),'already upgraded')
    verify_copy()
    initial=warnings()
    gap_id=double_gap()
    with exclusive(STATE/'launch.lock'),exclusive(STATE/'execution.lock'),exclusive(STATE/'active.lock'):
        check(gap(True)==gap_id,'no longer idle')
        account_hash=sha(blob(STATE/'account-view.json'))
        check(gap(True)==gap_id,'decision changed')
        stamp=park()
        timeout=time.monotonic()+35
        while any(lockset('guardian supervisor worker')) and time.monotonic()<timeout:
            time.sleep(.12)
        drained(gap_id,stamp)
        fault=None
        with exclusive(STATE/'guardian.lock'),exclusive(STATE/'supervisor.lock'),exclusive(STATE/'worker.lock'):
            def preserved():
                drained(gap_id,stamp,True)
                check(warnings()>=initial,'prior warnings')
                check(sha(blob(STATE/'account-view.json'))==account_hash,'account changed')
            preserved()
            def confirm():
                preserved()
                record("installed.json",dict(before_cycle=gap_id[0],stopped_between_scans=True,disarmed=True,
                      manifest=sha(manifest),changed=list(FILES),at=time.time(),tests=tests,
                      prior_warning_count=len(initial),verified_sources=len(new),unchanged_account_while_copying=True))
            try:
                verify_copy()
                apply(confirm)
            except Exception as exc:
                verify(SRC,old)
                check(not (HERE/'installed.json').exists(),'ambiguous update receipt')
                preserved()
                fault=exc

            preserved()
            unpark(stamp)
        launch(gap_id,fault is None)
        if fault:raise fault

    verify(SRC,new)
def boot():
    check(len(sys.argv)==2 and sys.argv[1]in('preflight','watch-only-upgrade','verify'),'choose action')
    review=sys.argv[1]=='verify'
    verify(SRC,new if review else old)
    sys.path.insert(0,str(SRC))
    global locked,read,exclusive,health,main,open_index
    import main
    from core.storage import locked,read,exclusive
    from core.health import health
    from core.market_history import open_index
    check(main.STATE==STATE,'other scanner')
    if review:
        check(json.loads(blob(HERE/'installed.json'))['manifest']==sha(manifest),'installed digest')
        s=state();h=health(STATE)
        check(checked_out(account())and not any(lockset('execution active')) and lockset('guardian supervisor worker')==(True,True,True),'not watch only')
        check((STATE/'DISARM').exists() and not (STATE/'STOP').exists() and h['connected']and h['workers_online']==h['workers_with_recent_ballots']==12,'watch health')
        check(s['cycle']>json.loads(blob(HERE/'installed.json'))['before_cycle'],'no fresh cycle')
        print('verified installation, watch only, cycle',s['cycle'],'ballots',len(s.get('scans',[])),[len(x['votes'])for x in s.get('scans',[])])
    elif sys.argv[1]=='preflight':
        verify_copy()
        print('retained issuer history',len(warnings()),'verified')
        r=double_gap()
        print('gap available',r[0],'all checks passed')
    else:install()
if __name__=='__main__':boot()
