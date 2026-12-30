"""Public network parameters. A separate manual invocation is required for each."""
from storage_proof import *
import time,sys
import httpx
PIP=BASE.parents[3]/'outputs/crypto_consensus'
OTHER=BASE.parents[2]/'pip-marks'
def once(path,record):
    need(path.resolve()==path and not path.exists(),'existing file')
    with path.open('xb')as f:f.write(canonical(record))
def plan():
    names=('live/admission.py','live/exchange.py','live/preflight.py','live/tokens.py')
    inputs={n:dig(PIP/n)for n in names}
    need(inputs=={n:dig(OTHER/n)for n in names},'code differs')
    inputs.update({n:dig(BASE/n)for n in ('Fit.md','storage_proof.py','observe_storage.py','test_storage.py','boundary.py')})
    return dict(queries=[body(s)for s in SIZES],url=URL,start=DUE,until=END,sources=inputs,depth=DEPTH_PIN)
def available():
    path=PIP/'runtime'
    need((path/'mainnet/DISARM').is_file() and not any((path/m).exists() for m in ('STOP','mainnet/STOP')),'watch sentinel')
def previous():
    sys.path.insert(0,str(BASE.parent/'depth'))
    import extract as prior
    need(prior.PIN==DEPTH_PIN and prior.URL==URL and prior.dig(prior.LOCK)==DEPTH_PIN,'prior')
    for key,due in prior.DUE.items():
        if due>=DUE:continue
        t=prior.ticket(key)
        if not t.exists():
            need(not t.with_suffix('.start').exists(),'prior incomplete')
            continue
        need(not any(job['stop']for job in prior.read(key,DEPTH_PIN)['jobs'].values()),'provider stop')
def check(pin):
    obs=verify(pin)
    need(canonical(plan())==bytesof(LOCK),'code changed')
    previous()
    available()
    return obs
def ask(client,query):
    with client.stream("POST",URL,json=query)as r:
        if r.status_code!=200:return 'refused',None
        buf=bytearray()
        for piece in r.iter_bytes(2048):
            if len(buf)+len(piece)>16384:return 'malformed',None
            buf.extend(piece)
        try:
            raw=bytes(buf)
            amount(raw)
            return 'ok',strict(raw)
        except (ValueError,TypeError,KeyError):return 'malformed',None
def measure(size,pin,mode):
    need(mode=='watch','watch-only required')
    query=body(size)
    obs=check(pin)
    need(obs[SIZES.index(size)]['status']=='no observation','already attempted')
    if size==170:
        need(obs[0]['status']=='ok' and time.time()>=obs[0]['end']+3,'previous reading')
    else:need(obs[1]['status']=='no observation','out of order')
    a,r=files(size)
    with httpx.Client(follow_redirects=False,transport=httpx.HTTPTransport(retries=0,trust_env=False),
                      trust_env=False,timeout=4.0)as client:
        now=time.time()
        need(DUE<=now<END-10,'window')
        at=dict(begin=now,request=query,lock=pin,watch=True)
        available()
        once(a,at)
        try:
            state,obj=ask(client,query)
            if state=='ok'and size==170 and obj['result']<obs[0]['value']:
                state,obj='malformed',None
            try:available()
            except ValueError:state,obj='changed',None
        except Exception:state,obj='failed',None
        end=time.time()
        if not check_stamp(end)or end-now>8:state,obj='late',None
        once(r,dict(end=end,status=state,result=obj,start_sha=sha(canonical(at))))
    print(json.dumps(verify(pin),separators=(',',':')))
if __name__=='__main__':
    cmd=sys.argv[1:]
    if cmd==['seal']:
        available()
        previous()
        need(time.time()<DUE and all(not f.exists()for size in SIZES for f in files(size)),'time')
        once(LOCK,plan())
        print(dig(LOCK))
    elif len(cmd)==2 and cmd[0]=='status':print(json.dumps(check(cmd[1])))
    elif len(cmd)==4 and cmd[0]=='measure':measure(int(cmd[1]),*cmd[2:])
    else:raise SystemExit('Invalid arguments')
