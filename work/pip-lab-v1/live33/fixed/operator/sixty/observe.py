"""Inspect a signed-off offline gate or run the non-repeating read-only observation."""
from pathlib import Path
import sys,json,hashlib,re,runpy,asyncio
H=Path(__file__).resolve().parent
BASE=H.parents[1]
PIN={"v4.py":"c649862aeb6ae6d13737f9af40f22fbd14a40ae953da05776a1c734758d9387f","controls4.py":"3622e26295c966c4d3f80e71df708c2a17a9438afc151639a05b7b9f6cf7be38","Sources.json":"b218a5faa3f500e153a1b2bdd7c26773b98c68b287fb27d51c4305f23a3d6917","Plan.md":"700a0261ac6c516826917e4ec9912fde5ebf4cf38f2dc62c1b8ac7344c960860"}
def require(c):
    if not c:raise ValueError('hold, preflight or one-shot limit')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read():
    require(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.dont_write_bytecode)
    require(len(sys.argv)==3 and sys.argv[1] in ('check','observe') and re.fullmatch('[0-9a-f]{64}',sys.argv[2]))
    require(not (H/'one').exists() and not (H/'STOP').exists())
    p=H/'Preflight.json'
    raw=p.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==sys.argv[2])
    g=json.loads(raw)
    require(g['launcher']==sha(Path(__file__)) and g['pins']==PIN)
    require(g['eligible'] is True and g['trade_permission'] is False and g['external_attempts']==0)
    require(g['cases']==16 and g['wrong_branches']==[] and g['late']==0)
    require(sorted(g['checks'])==['authority','denominator','timing','trace'])
    for name,claim in g['checks'].items():
        require(claim['accepted'] is True and len(claim['proof'])>=1)
        for rel,digest in claim['proof'].items():
            file=(BASE/rel).resolve()
            require(file.is_relative_to(BASE) and file.is_file() and sha(file)==digest)
    for name,digest in PIN.items():
        require(sha(H/name)==digest)
    x=runpy.run_path(str(H/'v4.py'))
    pre=x['specification']()
    require(x['obj'](g['release'])==x['obj'](pre) and x['disarmed']())
    require(pre['code']==PIN['v4.py'] and pre['plan']==PIN['Plan.md'] and 'synthetic' not in pre)
    return x,pre

async def once(x,pre):
    httpx=x['httpx']
    require(x['disarmed']() and not (H/'STOP').exists() and not (H/'one').exists())
    dest=H/'one'
    dest.mkdir(exist_ok=False)
    seal=x['us']()
    pre.update(sealed_us=seal,start_us=seal+5_000_000,until_us=seal+905_000_000)
    receipt=x['store'](dest/'Research.json',pre)
    require(receipt==sha(dest/'Research.json') and not (dest/'STOP').exists() and not (H/'STOP').exists())
    print('Registered single public observation',receipt,flush=True)
    backend=httpx.AsyncHTTPTransport(retries=0,trust_env=False,verify=True,
              limits=httpx.Limits(max_connections=9,max_keepalive_connections=6,keepalive_expiry=20))
    require(x['us']()<pre['start_us'] and x['disarmed']())
    await x['acquire'](dest,pre,backend,offline=False)
if __name__=='__main__':
    x,pre=read()
    if sys.argv[1]=='observe':asyncio.run(once(x,pre))
    else:print('Read-only gate confirmed. No requests made.')
