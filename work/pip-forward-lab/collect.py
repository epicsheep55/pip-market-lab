"""One finite, manually requested batch of at most four read-only public snapshots.
No login, key, wallet RPC, signing or changes to Pip.
"""
from forward import *
import ctypes,re
from core.storage import locked,read
LIVE=ROOT.parents[1]/'outputs/crypto_consensus/runtime/mainnet'
sys.path.insert(0,str(ROOT.parent/'pip-strategy-lab'))
def boot():
    fn=ctypes.windll.kernel32.GetTickCount64;fn.restype=ctypes.c_ulonglong
    return time.time()-fn()/1000
def open_state(when):
    if boot()>when or (LIVE/'STOP').exists() or not (LIVE/'DISARM').is_file():
        return False
    try:
        if any(locked(LIVE/k)for k in ['active.lock','execution.lock']):return False
        s=read(LIVE/'status.json')
        p=s.get('portfolio',{})
        return (s.get('mode')=='live' and s.get('paper') is False and p.get('connected') is False and
           p.get('authorized') is False and p.get('armed') is False and p.get('pending') is False and
           p.get('positions')==[] and all(r.get('approved') is False and r.get('entered') is False for r in s.get('scans',[])))
    except (TypeError,AttributeError,OSError,ValueError):return False
def window(when):
    current=read(LIVE/'status.json')
    try:
        count=current.get('sources',{}).get('Trade samples','')
        moment=time.time()
        return (open_state(when) and re.search(r'primary limited for 0\b',count) and
                 current['phase']=='watching' and current['fault_streak']==0 and
                 current['next_scan_at']>moment+10 and 3<=moment-current['at']<25 and
                 current['scans'] and len(current['workers'])==12)
    except (KeyError,TypeError,OSError,AttributeError,ValueError):return False
def receipts():
    path=ROOT/'downloads.jsonl'
    return [json.loads(row) for row in path.read_bytes().splitlines()]if path.is_file() else []
def collect(which):
    s=verify()
    check(which in STOPS and time.time()>=STOPS[which]+30,'window not closed')
    check(open_state(s['when']),'not watch-only')
    if which=='a':check(not (ROOT/'prices-a.json').exists(),'first window frozen')
    if which=='b':check((ROOT/'prices-a.json').exists()and not (ROOT/'prices-b.json').exists(),'second window unavailable')
    from prices import request_bars,safe_pool
    folder=ROOT/which
    folder.mkdir(parents=False,exist_ok=True)
    check(folder.resolve()==folder)
    stop=time.monotonic()+960
    for name in NAMES:
        target=folder/(name+'.json')
        if target.exists():continue
        cur=receipts()
        old=[r for r in cur if r['symbol']==name and r['block']==which]
        if len(old)>=2:continue
        info=s['assets'][name]; check(safe_pool(info))
        if cur:
            last=cur[-1]
            if last['status'] in ('HTTP 401','HTTP 403','HTTP 418','HTTP 451'):return
            if last['status']=='HTTP 429' and last['at']+1800>time.time():return
        while time.monotonic()<stop:
            if not open_state(s['when']):return
            if (cur and cur[-1]['at']+75>time.time()) or not window(s['when']):
                time.sleep(2.4);continue
            status,packet=request_bars(info,5,before=STOPS[which],count=1000,quiet_gaps=9)
            if status=='busy':continue
            item=dict(at=time.time(),symbol=name,block=which,status=status)
            if packet is not None:
                o=valid_bars(packet,info,STOPS[which])
                item.update(n=len(o),hash=hashlib.sha256(raw(packet)).hexdigest(),cut=STOPS[which])
                save(target,dict(**item,data=packet))
            print(name,which,status,item.get('n'),flush=True)
            with (ROOT/'downloads.jsonl').open('ab')as f:f.write(json.dumps(item,allow_nan=False).encode()+b'\n')
            if status in ('HTTP 429','HTTP 401','HTTP 403','HTTP 418','HTTP 451'):return
            break
        else:return
if __name__=='__main__':collect(sys.argv[1])
