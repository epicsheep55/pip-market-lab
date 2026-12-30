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
x=runpy.run_path(str(HOME/'reader.py'))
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

async def test(folder,scenario):
    def reply(req):
        if req.url.path=='/price/v3':
            data={'ok':True}
        elif scenario=='access':
            return httpx.Response(403)
        else:
            data=dummy(req)
            if scenario=='impact':data['priceImpactPct']='0.0101'
            if scenario=='missing':data.pop('priceImpactPct',None)
            if scenario=='wrong':data['inAmount']='750000'
            if scenario=='excess':data['slippageBps']=75
            if scenario=='stale':return httpx.Response(200,json=data,headers={'date':formatdate(usegmt=True),'age':'15'})
            if scenario=='scope':data['transaction']='refuse'
            if scenario=='reverse' and req.url.params['inputMint']!=USDC:data['inAmount']='100'
        return httpx.Response(200,json=data,headers={'date':formatdate(usegmt=True)})
    folder.mkdir()
    start=us()-1_000_000
    pre=specification()
    pre.update(sealed_us=start-5_000_000,start_us=start,until_us=start+900_000_000)
    store(folder/'Research.json',pre)
    async def select(client,pos,s):
        c,_=fixture.build(*wall(),pos)
        cs=[c]if pos in(1,2)else []
        h=dict(slots='1'if cs else'',state='selected'if cs else'empty',ranked=len(cs))
        if scenario=='rank' and pos==1:h['ranked']=2
        return cs,h
    async def screen(client,cs,*,cycle_started,position,warnings):
        r=await client.get(checks.PRICE,params={'ids':','.join([WSOL,USDC,cs[0].mint])},
            headers={'cache-control':'no-cache'})
        need(r.status_code==200)
        c,proof=fixture.build(*wall(),position)
        c=replace(c,liquidity_usd=49000. if scenario=='small' else 51000.)
        if scenario=='safety':c=replace(c,largest_pct=80.)
        why=safety._eligibility(c,proof,position)
        return (safety._result(0,position,cycle_started,c,proof,why),)
    async def watch(client,cs,*,cycle_started):
        if scenario=='sale_missing':return [replace(c,sale_at=None)for c in cs]
        return cs
    with patch.object(discover,'discover',select),patch.object(safety,'screen',screen),patch.object(observe,'observe',watch):
        x,y=await acquire(folder,pre,httpx.MockTransport(reply),True)
    first=x['cycles'][0]
    detail=y['diagnostics'][:1]
    r=first['rows'][0]if first['rows']else {}
    e=r.get('attempt')or{}
    return dict(case=scenario,positions=len(x['cycles']),halt=y['halt'],starts=[k['kind']for k in y['requests']],
        reason=e.get('reason'),admission=detail[0]['reason']if detail else None,minimum=e.get('minimum'),
        bps=y['details'][0].get('entry_bps') if y['details']else None,
        fresh=bool(y['details'] and y['details'][0].get('fresh_all')),rejections=y['guard'])
async def main():
    cases=['positive','impact','missing','stale','access','wrong','excess','scope','reverse','rank','safety','sale_missing','small']
    for case in cases:
        with tempfile.TemporaryDirectory() as root:
            with contextlib.redirect_stdout(io.StringIO()):
                item=await test(Path(root)/case,case)
            print(item,flush=True)
            if case=='positive' and item['minimum']!=591153:return
if __name__=='__main__':asyncio.run(main())
