"""Supplementary check against the pre-existing public risk reports. No votes."""
from bank import *
RISK=HERE/'risk_data'
TOKENS=('RAY','PYTH','JUP')
def request():
    guard()
    check(RISK.resolve()==RISK)
    RISK.mkdir(exist_ok=False)
    blocked=False;items=[]
    with httpx.Client(timeout=7,follow_redirects=False,trust_env=False)as cli:
        for idx,t in enumerate(TOKENS):
            start=time.time();data=bytearray();status='hold'
            if not blocked:
                try:
                    with cli.stream('GET','https://api.rugcheck.xyz/v1/tokens/'+KEYS[t]+'/report')as r:
                        status=str(r.status_code)
                        if status=='200':
                            for block in r.iter_bytes(8192):
                                if time.time()-start>12 or len(data)+len(block)>3500000:
                                    status='limit';data.clear();break
                                data.extend(block)
                        elif r.status_code in (401,403,418,429,451):blocked=True
                except httpx.HTTPError as e:status=type(e).__name__;data.clear()
            stop=time.time()
            put(RISK/(t+'.json'),bytes(data))
            items.append(dict(label=t,state=status,start=start,stop=stop,digest=sha(data)))
            print(t,status,len(data))
            if idx<2 and not blocked:time.sleep(4)
    note=pack(items);put(RISK/'index.json',note)
    print(sha(note))
if __name__=='__main__' and sys.argv[1:]==['study']:request()
