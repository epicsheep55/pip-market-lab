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
x['exercise_timing']=runpy.run_path(str(RESEARCH/'progress50/evidence/round29/discovery.py'))['exercise']
runner=runpy.run_path(str(HOME/'receipt.py'))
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
        elif scenario=='payment':
            return httpx.Response(402)
        elif scenario=='backoff':
            return httpx.Response(503,headers={'retry-after':'20'})
        else:
            data=dummy(req)
            if scenario=='wrong_pool':
                data['routePlan'][0]['swapInfo']['ammKey']=WSOL
            if scenario in ('positive','threshold','under','floor','earlier','partial'):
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
    start=(us()//1000)*1000-(1_000_000 if scenario=='positive' else 21_000_000)
    pre={'purpose':'fixture-only','orders':0}
    pre['synthetic']=True
    pre.update(sealed_us=start-5_000_000,start_us=start,until_us=start+30_000_000)
    store(folder/'Research.json',pre)
    async def select(client,pos,s):
        c=replace(fake.candidate(time.time()),liquidity_usd=51000. if scenario=='large' else 49000.)
        cs=[] if scenario=='empty' else [c]
        h=dict(slots='1'if cs else'',state='selected'if cs else'empty',ranked=len(cs))
        if scenario=='rank' and pos==1:h['ranked']=2
        if scenario=='partial':h['state']='partial'
        if scenario=='earlier':
            def fake_name(i):return str(migration.Pubkey.from_bytes(bytes([i])*32))
            cs=[replace(c,mint=fake_name(17),pair=fake_name(19),contract_safe=False),c,
                replace(c,mint=fake_name(21),pair=fake_name(23),contract_safe=False)]
            h.update(ranked=3,slots='1,2,3')
        return cs,h
    async def watch(client,cs,*,cycle_started):
        t=time.time()
        tape=[replace(c,flow_at=t,sale_at=None if scenario=='sale_missing' else t,
                seller_wallets=1,btc_change_pct=.5,sol_change_pct=1.,volatility_pct=4.,macro_at=time.time())for c in cs]
        # Model a finite delivery time for the fixture, without adding time to any stamp.
        # Give the synthetic tape at least two Windows 15.625 ms clock ticks.
        # Do not change a single clock, budget, or deadline in the scanner.
        await asyncio.sleep(.050)
        return tape
    with patch.object(discover,'discover',select),patch.object(observe,'observe',watch):

        outcome,digest=await runner['collect'](x,folder,pre,httpx.MockTransport(reply),synthetic=True)
        src=json.loads((folder/'Observations.json').read_bytes())
        count=src['counts']
        cycle=src['cycle']
        step=(cycle.get('rows') or [{}])[0]
        attempt=step.get('attempt') or {}
        yes=[a['tally'] for a in src['full_ballots']]
        net=[a['immediate'] and a['immediate']['net_micro'] for a in src['full_ballots']]
        report=dict(case=scenario,entry=outcome['entry_requests'],sale=outcome['sale_requests'],
                    preflight=step.get('preflight'),assigned=cycle.get('assigned_slots',[]),
                    first_causes=[d['reason'] for d in src['diagnostics'] if 'reason' in d],
                    flags=[d['flags'] for d in src['diagnostics'] if 'flags' in d],
                    dispatches=[d['dispatches'] for d in src['details'] if 'dispatches' in d],
                    selected=outcome.get('selected'),roles=sum(len(b['ballot']) for b in src['full_ballots']),
                    independent=outcome['verified_review'],paired=outcome['prices_verified'],
                    match=outcome['market_matches'],hold=outcome['hold'],reason=attempt.get('reason'),
                    amount=step.get('amount'),votes=yes,net_micro=net,guard=src['guards'],
                    orders=outcome['orders'],credit=outcome['market_credit'])
        need(outcome['orders']==outcome['market_credit']==outcome['eligible_sales']==outcome['price_credit']==0)
        if cycle.get('rows'):
            for row in cycle['rows']:
                need(row['started']==any(a['slot']==row['slot'] and a['kind']=='entry' for a in src['requests']))
        for p in folder.glob('*.json'):
            # Arbitrary mint-like values and verbatim provider payloads are out of scope.
            check=p.read_text(encoding='ascii')
            need(not re.search(r'"[1-9A-HJ-NP-Za-km-z]{32,44}"',check))
            need(not any(label in check for label in ('inputMint','outputMint','ammKey','requestId','quoteId')))
        return report
if __name__=='__main__':
    if not sys.argv[1:]:raise ValueError('select offline fixture')
    with tempfile.TemporaryDirectory() as tmp:
        for name in sys.argv[1:]:
            if not re.fullmatch('[a-z_]{1,24}',name):raise ValueError('controls only')
            print(json.dumps(asyncio.run(test(Path(tmp)/name,name)),sort_keys=True),flush=True)
