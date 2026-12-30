"""Manual collection of one closed price history for a fixed Solana pair. No service loop."""
from pathlib import Path
import time,sys,json,hashlib
import native as n
OLD=n.ROOT.parent/'pip-strategy-lab'
PUBLIC=n.ROOT/'pool-data'
IDENTITY=n.ROOT/'four-seal.json'
DATES={'first':n.stamp('2026-12-26T01:05'),'last':n.stamp('2026-12-26T12:05')}
NAMES={'SOLC','CLAUDIA','JOB','TWO'}
def snapshot():
    allrows=json.loads((OLD/'design.json').read_bytes())
    data={}
    for fname in sorted((OLD/'fixed'/'fixed').glob('*.json')):
        content=fname.read_bytes();v=json.loads(content)
        r=next(x for x in allrows if x['pair']==v['pair'] and x['mint']==v['mint'])
        n.ok(v['quote']==r['quote_mint'] and v['venue']==r['dex_id']=='pumpswap' and v['quote'].startswith('So11')
            and r['token_program'].startswith('Tokenz') and v['interval']==5,'different asset')
        data[r['label']]=dict(mint=v['mint'],pair=v['pair'],quote_mint=v['quote'],dex_id=v['venue'],old=n.sha(content))
    n.ok(set(data)==NAMES,'expected four')
    return data
def source():
    s=n.read('four-seal.json')
    n.ok(n.hashes(s['hashes'])==s['hashes'] and snapshot()==s['originals'],'changed setup')
    return s['originals']
def seal():
    n.check_seal()
    start=n.stamp('2026-12-25T15:00')
    now=time.time()
    n.ok(start>now,'window already open')
    print(n.write('four-seal.json',dict(originals=snapshot(),at=now,hashes=n.hashes(
        ['Protocol.md','pools.py','four.py','native.py','machine.py','../pip-strategy-lab/prices.py','../pip-strategy-lab/archives.py']))))
def pick(stage):
    confirmed=source()
    dest=PUBLIC/stage
    n.ok(stage in DATES and DATES[stage]+5<=time.time()and dest.resolve()==dest,'early or wrong series')
    dest.mkdir(parents=True,exist_ok=True)
    left=[k for k,r in sorted(confirmed.items(),key=lambda x:x[1]['mint'])if not(dest/(k+'.json')).exists()]
    if not left:return 'complete'
    log=PUBLIC/'results.jsonl'
    if log.exists():
        z=json.loads(log.read_bytes().splitlines()[-1])
        n.ok(z['status']not in ('HTTP 401','HTTP 403','HTTP 418','HTTP 451'),'provider unavailable')
        remain=z['time']+(1800 if z['status']=='HTTP 429' else 185)-time.time()
        if remain>0:return f'cooldown {remain:.0f}s'
    sys.path.insert(0,str(OLD))
    from archives import ready_to_sample
    from prices import request_bars
    from records import LIVE
    n.ok(LIVE.resolve()==n.ROOT.parents[1]/'outputs'/'crypto_consensus'/'runtime'/'mainnet','wrong public scanner')
    start=time.monotonic()
    while time.monotonic()-start<=540:
        if (LIVE/'STOP').exists()or not (LIVE/'DISARM').exists():return 'manual stop'
        if ready_to_sample():
            name=left[0];row=confirmed[name]
            status,packet=request_bars(row,5,before=DATES[stage],count=1000,quiet_gaps=12)
            if status!='busy':
                obs=dict(time=time.time(),stage=stage,symbol=name,status=status,cut=DATES[stage],
                         bars=len(packet['bars'])if packet else 0,hash=n.sha(n.dump(packet))if packet else None)
                with log.open('ab')as f:f.write(n.dump(obs)+b'\n')
                if packet:n.write('pool-data/'+stage+'/'+name+'.json',packet)
                print(name,stage,status,obs['bars'],'remain',len(left)-bool(packet),flush=True)
                return status
        time.sleep(2)
    return 'waiting for an idle scan'
if __name__=='__main__':
    if sys.argv[1]=='seal':seal()
    else:print(pick(sys.argv[1]))
