"""Exercise the sealed positive and adverse controls without any network or account."""
import runpy,sys,io,contextlib,asyncio,tempfile,json
from pathlib import Path
from email.utils import formatdate
from unittest.mock import patch
HOME=Path(__file__).resolve().parent
def offline(e,a):
    if e in ('socket.connect','socket.getaddrinfo','socket.sendto','socket.gethostbyname','socket.bind'):
        endpoint=a[0] if e in ('socket.getaddrinfo','socket.gethostbyname') else a[-1]
        host=endpoint[0] if type(endpoint) is tuple else endpoint
        if host in ('127.0.0.1','::1','localhost',b'127.0.0.1'):return
        raise PermissionError('offline, no external calls')
sys.addaudithook(offline)
x=runpy.run_path(str(HOME/'scanner.py'))
globals().update({k:v for k,v in x.items() if not k.startswith('_')})
fixture=load('fixture','execution/fixture/fixture.py')
from tests.test_direct_usdc_preview import direct_build
def dummy(req):
    sell=req.url.params['inputMint']!=USDC
    raw=int(req.url.params['amount'])
    qt=req.url.path.endswith('build')
    pt=req.url.params['taker'] if qt else preview.placeholder()
    data=direct_build(sell,raw,raw,pt,program=migration.TOKEN_PROGRAM)
    if not qt:
        data={k:v for k,v in data.items() if k in ('inputMint','outputMint','swapMode','inAmount','outAmount','slippageBps','priceImpactPct','otherAmountThreshold','routePlan')}
        data.update(router='metis',slippageBps=74,otherAmountThreshold=str((raw*9926+9999)//10000))
    return data

fake=load('reports','execution/sixty/stop_gap/reports.py')
async def test(folder,scenario):
    provider=fake.Reports('sibling_dump' if scenario=='safety' else 'clean')
    def reply(req):
        if req.url.host!=JUP or req.url.path=='/price/v3':
            return provider(req)
        elif scenario=='access':
            return httpx.Response(403)
        else:
            data=dummy(req)
            if scenario in ('positive','threshold','under','floor'):
                # Artificial prices stand on both sides of the exact net floor.
                nominal=(518839 if scenario in ('threshold','floor') else 518838 if scenario=='under' else 520000) if req.url.params['inputMint']!=USDC else 510000
                data['outAmount']=str(nominal)
                data['otherAmountThreshold']=str((nominal*9926)//10000 if scenario=='floor' else (nominal*9926+9999)//10000)
                data['routePlan'][0]['swapInfo']['outAmount']=data['outAmount']
            if scenario in ('impact','missing'):data.pop('priceImpact',None)
            if scenario=='impact':data['priceImpactPct']='0.0101'
            if scenario=='missing':data.pop('priceImpactPct',None)
            if scenario=='wrong':data['inAmount']='750000'
            if scenario=='excess':data['slippageBps']=75
            if scenario=='stale':return httpx.Response(200,json=data,headers={'date':formatdate(usegmt=True),'age':'15'})
            if scenario=='scope':data['transaction']='refuse'
            if scenario=='sale_bps' and req.url.params['inputMint']!=USDC:data['slippageBps']=75
            if scenario=='sale_impact' and req.url.params['inputMint']!=USDC:
                data.pop('priceImpact',None)
                data['priceImpactPct']='0.0105'
            if scenario=='off_band':
                data['outAmount']=str(int(req.url.params['amount'])*107//100)
                data['otherAmountThreshold']=str((int(data['outAmount'])*9926+9999)//10000)
                data['routePlan'][0]['swapInfo']['outAmount']=data['outAmount']
            if scenario=='reverse' and req.url.params['inputMint']!=USDC:data['inAmount']='100'
        return httpx.Response(200,json=data,headers={'date':formatdate(usegmt=True)})
    folder.mkdir()
    start=(us()//1000)*1000-1_000_000
    pre={'purpose':'fixture-only','orders':0}
    pre['synthetic']=True
    pre.update(sealed_us=start-5_000_000,start_us=start,until_us=start+30_000_000)
    store(folder/'Research.json',pre)
    async def select(client,pos,s):
        c=replace(fake.candidate(time.time()),liquidity_usd=51000. if scenario=='large' else 49000.)
        cs=[] if scenario=='empty' else [c]
        h=dict(slots='1'if cs else'',state='selected'if cs else'empty',ranked=len(cs))
        if scenario=='rank' and pos==1:h['ranked']=2
        return cs,h
    async def watch(client,cs,*,cycle_started):
        t=time.time()
        tape=[replace(c,flow_at=t,sale_at=None if scenario=='sale_missing' else t,
                seller_wallets=1,btc_change_pct=.5,sol_change_pct=1.,volatility_pct=4.,macro_at=time.time())for c in cs]
        # Model a finite delivery time for the fixture, without adding time to any stamp.
        await asyncio.sleep(.006)
        return tape
    with patch.object(discover,'discover',select),patch.object(observe,'observe',watch):
        f=Fence(httpx.MockTransport(reply),start,start+30_000_000,folder,offline=True)
        async with session(f) as client:
            study=Study(f,client)
            rec=await study.collect(1)
            return {'rows':rec['rows'],'votes':[x['yes'] for x in study.diagnostics],'checks':[i['review'] for i in study.binding],'reasons':[x['reason'] for x in study.diagnostics],'problems':dict(f.problems),'stops':dict(f.rejects),'legs':[t.get('reviewed_legs') for t in study.details],'held':[t.get('independent_hold') for t in study.details]}
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        for case in sys.argv[1:]:
            print(case,asyncio.run(test(Path(tmp)/case,case)),flush=True)
