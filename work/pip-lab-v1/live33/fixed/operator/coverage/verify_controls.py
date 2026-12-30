from pathlib import Path
import sys,asyncio,runpy,json,time,contextlib,tempfile,io,random
from email.utils import formatdate
from itertools import product
HERE=Path(__file__).resolve().parent
def no_external(e,a):
    if e in ('socket.connect','socket.getaddrinfo','socket.sendto','socket.gethostbyname','socket.bind'):
        where=a[0] if e in ('socket.getaddrinfo','socket.gethostbyname') else a[-1]
        host=where[0] if isinstance(where,tuple) else where
        if host not in ('127.0.0.1','::1','localhost',b'127.0.0.1'):raise PermissionError
sys.addaudithook(no_external)
x=runpy.run_path(str(HERE/'headroom.py'))
base=x['base'];httpx=x['httpx']; ev=x['protocol']['evaluate'];pick=x['decide']
fixture=base['load']('input_fixture','execution/fixture/fixture.py')
def check(x):
    if not x:raise ValueError('invalid evidence')

def row(n,**kw):
    return dict(dict(coin=n,pool=10+n,tier=2,canonical=True,valid=True,direct=False,
                     ready=False,surge=False),**kw)
def edgebounds():
    rows=[row(i)for i in range(1,7)]
    original=[1,2,3]
    combos=0
    for old,ready,surge,direct,incoming,valid,canon,late in product((False,True),repeat=8):
        prior={1,2}
        if old:prior.add(3)
        spare=set() if not late else {3}
        r=[row(1),row(2,ready=True),row(3,ready=ready,surge=surge,direct=direct),
            row(4,direct=incoming,canonical=canon,valid=valid)]
        outcome,edges=pick(r,original,prior,prior,spare)
        want=old and not ready and not surge and not late and (not direct or incoming) and valid and canon
        check(outcome==[1,2,4 if want else 3] and edges==int(want))
        combos+=1
    for tier,repl in product(range(4),repeat=2):
        r=[row(1),row(2,ready=True),row(3,tier=tier),row(4,tier=repl)]
        a,n=pick(r,original,{1,2,3},{1,2,3},set())
        check((a[2]==4)==bool(tier<3 and repl>=max(1,tier)))
        combos+=1
    check(pick(rows,original,set(),set(),set())==([1,2,3],0))
    check(pick(rows,original,{1,2,3},{1,2,3},set())[0]==[1,2,4])
    randomizer=random.Random(109)
    for attempt in range(300):
        trace=[]
        prior=set();alt=set();protect=set()
        for p in range(1,13):
            ids=randomizer.sample(list(range(1,20)),10)
            r=[row(n,tier=randomizer.randrange(4),ready=randomizer.choice([0,0,1])==1,
                   surge=randomizer.random()<.1,direct=randomizer.random()<.2) for n in ids]
            a=ids[:3];b,k=pick(r,a,prior,alt,protect)
            check(a[0]==b[0] and set(a)-prior<=set(b) and not (set(a)-set(b))&protect)
            check(sum(u!=v for u,v in zip(a,b))<=1 and not (set(b)-set(a))&alt)
            trace.append(dict(position=p,baseline=a,chosen=b,edges=k,rows=r,state='partial'))
            prior.update(a);alt.update(b)
            protect.update(z['coin'] for z in r if z['coin'] in a and (z['ready'] or z['surge'] or z['tier']==3))
        report=ev(trace)
        check(report['additional']==len(alt-prior) and report['control_lost']==0 and report['upper']>=len(alt-prior))
        trace[6]=dict(position=7,rows=None)
        try:ev(trace)
        except ValueError:pass
        else:raise AssertionError('accepted restart')
    return combos

class Stream(httpx.AsyncByteStream):
    def __init__(self,b):self.b=b
    async def __aiter__(self):
        yield self.b

async def test(folder,denied):
    now=time.time()
    stamp=base['us']()
    c=fixture.build(now,time.monotonic_ns())[0]
    cfg=x['config']()
    cfg.update(start_us=stamp-100_000,until_us=stamp+60_000_000,sealed_us=stamp-4_100_000)
    folder.mkdir()
    base['store'](folder/'Research.json',cfg)
    count={}
    def respond(req):
        path=req.url.path
        count[path]=count.get(path,0)+1
        if denied and count[path]==2 and 'profiles' in path:return httpx.Response(429,headers={'Retry-After':'60'})
        check(req.method=='GET' and req.url.host in (base['GECKO'],base['DEX']) and not req.content)
        if req.url.host==base['GECKO']:payload={'data':[]}
        elif path=='/token-profiles/latest/v1':payload=[dict(chainId='solana',tokenAddress=c.mint)]
        elif path=='/token-boosts/latest/v1':payload=[]
        else:
            check(path=='/tokens/v1/solana/'+c.mint)
            payload=[dict(chainId='solana',pairAddress=c.pair,dexId=c.dex_id,
                baseToken=dict(address=c.mint,symbol='FIXTURE'),quoteToken=dict(address=c.quote_mint),
                priceUsd='1.0',pairCreatedAt=int((now-1800)*1000),priceChange=dict(m5=2.,h1=3.),
                volume=dict(m5=3000.,h1=12000.),txns=dict(m5=dict(buys=28,sells=12)),
                liquidity=dict(usd=40000.))]
        return httpx.Response(200,stream=Stream(json.dumps(payload).encode()),
                              headers={'Date':formatdate(usegmt=True),'Age':'0'})
    with contextlib.redirect_stdout(io.StringIO()):
        data=await x['window'](folder,cfg,httpx.MockTransport(respond),synthetic=True)
    r=ev(data['events'])
    if r['positions']!=(1 if denied else 12):raise AssertionError((data['halt'],r['positions'],data['activity'],data['http'],data['rejections']))
    check(r['control']==r['rotated']==1 and r['additional']==r['upper']==0 and r['slots']==r['positions'])
    check(all(c.mint not in q.read_text() and c.pair not in q.read_text() for q in folder.glob('*.json')))
    return r['positions']

async def main():
    n=edgebounds()
    check('health[\'invalid\']==0' in (HERE/'headroom.py').read_text())
    # Return authentic selections with a held identity elsewhere in the full set.
    temp=x['discover'].discover
    async def unsafe(client,order,opaque):
        pair,h=await temp(client,order,opaque)
        h['invalid']=1
        return pair,h
    with tempfile.TemporaryDirectory() as tmp:
        clean=await test(Path(tmp)/'a',False)
        early=await test(Path(tmp)/'b',True)
        with x['patch'].object(x['discover'],'discover',unsafe):
            try:await test(Path(tmp)/'c',False)
            except AssertionError as exc:
                check(exc.args[0][1]==0 and exc.args[0][0]['position']==1)
            else:raise AssertionError('held identity allowed')
    result={'config':x['config'](),'pass':True,'boundaries':n,'window_tests':300,'normal':clean,'before_DENY':early}
    if sys.argv[1]=='seal':
        base['store'](HERE/'Preflight.json',result)
    else:check(json.loads((HERE/'Preflight.json').read_bytes())==result)
    print('Passed',n,'boundaries, 300 ordered tests, mock streams',clean,early)
if __name__=='__main__':asyncio.run(main())
