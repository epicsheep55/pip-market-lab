"""Four one-off public chart lookups between idle watch-only scans, never an order or wallet lookup."""
from pathlib import Path
import sys,json,time,datetime as dt,hashlib,re
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'pip-strategy-lab'))
from prices import request_bars,safe_pool
from records import LIVE,quiet
from core.storage import locked
def public_inputs():
    tape=(here/'frozen.jsonl').read_bytes()
    assert hashlib.sha256(tape).hexdigest()=='679af4e3cacf0a2146c1610c3cbd417b9d0358dc92998fbe4406f9e6d870b2b5'
    spec={}
    for row in map(json.loads,tape.splitlines()):
        if row['event']!='approval' or row['approved'] is not True:continue
        rec={k:row['evidence'][k]for k in ('mint','pair','quote_mint','dex_id')}
        assert safe_pool(rec)
        key=row['symbol']
        assert key in ('SOLC','JOB','TAPP','Freenet') and spec.setdefault(key,rec)==rec
    assert len(spec)==4
    return spec
def inactive():
    return ((LIVE/'DISARM').is_file() and not (LIVE/'STOP').exists()
            and not any(locked(LIVE/k)for k in ('execution.lock','active.lock')))
def capture():
    stop=time.monotonic()+460
    before=int(dt.datetime(2026,12,26,16,55,tzinfo=dt.timezone.utc).timestamp())
    assert before<time.time()
    root=here/'bars';root.mkdir(exist_ok=True)
    log=root/'observations.jsonl'
    receipts=[json.loads(r)for r in log.read_bytes().splitlines()]if log.exists() else []
    for n,r in public_inputs().items():
        file=root/(n+'.json')
        if file.exists():continue
        while True:
            if time.monotonic()>stop or not inactive():return
            if receipts and (receipts[-1]['status'] in ('HTTP 429','HTTP 401','HTTP 403','HTTP 451') or len(receipts)>=4):return
            if not quiet(LIVE,time.time(),10) or (receipts and time.time()-receipts[-1]['at']<62):
                time.sleep(2)
                continue
            current=json.loads((LIVE/'status.json').read_bytes())
            if current['portfolio'].get('authorized') is not False or not inactive():return
            if not re.search(r'primary limited for 0\b',current.get('sources',{}).get('Trade samples','')):
                time.sleep(3);continue
            status,item=request_bars(r,5,before=before,count=1000,quiet_gaps=9)
            if status=='busy':continue
            safe=dict(at=time.time(),until=before,asset=n,status=status)
            if item:
                raw=json.dumps(item,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
                with file.open('xb')as f:f.write(raw)
                safe.update(sha256=hashlib.sha256(raw).hexdigest(),bars=len(item['bars']))
            print(n,status,safe.get('bars'),flush=True)
            with log.open('ab')as f:f.write(json.dumps(safe).encode()+b'\n')
            receipts.append(safe)
            break
if __name__=='__main__':capture()
