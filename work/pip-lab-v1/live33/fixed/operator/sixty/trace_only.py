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
x=runpy.run_path(str(HOME/'v2.py'))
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
    start=us()-1_000_000
    pre=specification()
    pre['synthetic']=True
    pre.update(sealed_us=start-5_000_000,start_us=start,until_us=start+900_000_000)
    store(folder/'Research.json',pre)
    async def select(client,pos,s):
        c=replace(fake.candidate(time.time()),liquidity_usd=49000. if scenario=='small' else 51000.)
        cs=[c]if pos in(1,2)else []
        h=dict(slots='1'if cs else'',state='selected'if cs else'empty',ranked=len(cs))
        if scenario=='rank' and pos==1:h['ranked']=2
        return cs,h
    async def watch(client,cs,*,cycle_started):
        return [replace(c,flow_at=time.time(),sale_at=None if scenario=='sale_missing' else time.time(),
                seller_wallets=1,btc_change_pct=.5,sol_change_pct=1.,volatility_pct=4.,macro_at=time.time())for c in cs]
    with patch.object(discover,'discover',select),patch.object(observe,'observe',watch):
        x,y=await acquire(folder,pre,httpx.MockTransport(reply),True)
    first=x['cycles'][0]
    detail=y['diagnostics'][:1]
    r=first['rows'][0]if first['rows']else {}
    e=r.get('attempt')or{}
    if scenario=='positive':
        need(all(x['cycles'][n]['rows']==[]for n in range(2,12)))
        need(y['diagnostics'][1]['reason']=='repeat')
    return dict(case=scenario,positions=len(x['cycles']),halt=y['halt'],starts=[k['kind']for k in y['requests']],
        reason=e.get('reason'),admission=detail[0]['reason']if detail else None,minimum=e.get('minimum'),
        bps=y['details'][0].get('entry_bps') if y['details']else None,
        fresh=bool(y['details'] and y['details'][0].get('fresh_all')),rejections=y['guard'])
async def main():
    tasks=['positive','impact','missing','stale','access','wrong','excess','scope','reverse','rank','safety','sale_missing','small','sale_bps','sale_impact','off_band']
    import traceback
    g=acquire.__globals__
    def note(condition):
        if not condition:
            stack=traceback.extract_stack()
            print([(i.name,i.lineno)for i in stack[-7:]],file=sys.__stdout__,flush=True)
            raise ValueError("bound check failed")
    g['need']=note
    save=HOME/'trace_only'
    need(not save.exists())
    save.mkdir()
    with contextlib.redirect_stdout(io.StringIO()):
        for case in tasks:
            outcome=await test(save/case,case)
            store(save/(case+'.json'),outcome)
            print(outcome,file=sys.__stdout__,flush=True)
if __name__=='__main__':asyncio.run(main())
