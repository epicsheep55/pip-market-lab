"""In-memory admission checks for the discovery, safety and observation phases."""
from collections import Counter
from email.utils import formatdate
from pathlib import Path


def rpc(keys,tag="0",commitment="finalized"):
    return dict(jsonrpc="2.0",id=tag*20,method="getMultipleAccounts",
                params=[list(keys),dict(encoding="base64",commitment=commitment)])


def memory(module,reply):
    httpx = module["httpx"]
    start = module["us"]()
    fence = module["Fence"](httpx.MockTransport(reply),start-1000,start+120_000_000,
                           Path(__file__).resolve().parent,offline=True)
    fence.begin(1)
    return fence


def requests(module,c):
    site = lambda key:"https://"+module[key]
    gecko = site("GECKO") + "/api/v2/networks/solana"
    kraken = site("KRAKEN") + "/0/public/OHLC"
    rpc_url = site("RPC")
    return {
        "profiles":("discovery","listing",site("DEX")+"/token-profiles/latest/v1",{}),
        "boosts":("discovery","listing",site("DEX")+"/token-boosts/latest/v1",{}),
        "dex":("discovery","dex_quotes",site("DEX")+"/tokens/v1/solana/"+c.mint,{}),
        "new":("discovery","gecko_lists",gecko+"/new_pools",{}),
        "trending":("discovery","gecko_lists",gecko+"/trending_pools",{}),
        "rug":("safety","rug",site("RUG")+"/v1/tokens/"+c.mint+"/report",{}),
        "mint":("safety","mint",rpc_url,dict(json=rpc([c.mint]))),
        "rate":("safety","price",site("JUP")+"/price/v3",
                dict(params={"ids":",".join((module["WSOL"],module["USDC"],c.mint))})),
        "migration":("safety","migration",rpc_url,dict(json=rpc(module["universe"](c),"1"))),
        "trades":("observations","sales",gecko+"/pools/"+c.pair+"/trades",{}),
        "btc":("observations","macro",kraken,dict(params=dict(pair="XBTUSD",interval="5"))),
        "sol":("observations","macro",kraken,dict(params=dict(pair="SOLUSD",interval="5"))),
    }


async def dispatch(client,url,options):
    return await client.request("POST" if "json" in options else "GET",url,**options)


async def check(module,candidate):
    httpx = module["httpx"]
    calls = []
    def reply(request):
        calls.append(1)
        return httpx.Response(200,headers={"date":formatdate(usegmt=True)},
                              stream=httpx.ByteStream(b"{}"))
    c = candidate
    expected = requests(module,c)
    normal = memory(module,reply)
    normal.new = normal.ready = (c,)
    revised = hasattr(normal,"batches")
    if revised:
        normal.batches.add("/tokens/v1/solana/"+c.mint)
    async with module["session"](normal) as client:
        for key,(phase,kind,url,options) in expected.items():
            normal.phase = phase
            n = normal.counters[kind]
            try:
                response = await dispatch(client,url,options)
            except Exception as exc:
                raise AssertionError((key,type(exc).__name__)) from None
            assert response.status_code==200 and response.json()=={},key
            assert normal.counters[kind] == n+1 and not normal.stop,key
    assert normal.counters == Counter(item[1] for item in expected.values())
    assert normal.sends.total()==0 and not normal.rejects and len(calls)==12
    # Start each refusal in a fresh scope to ensure a prior hold cannot mask it.
    adverse = []
    for name,(phase,_,url,opts) in expected.items():
        adverse.append((name+"_phase","safety" if phase!="safety" else "discovery",url,opts))
    for name,edits in (
        ("btc",dict(params=dict(pair="BTCUSD",interval="5"))),
        ("sol",dict(params=dict(pair="SOLUSD",interval="15"))),
        ("sol",dict(params=[("pair","SOLUSD"),("pair","SOLUSD"),("interval","5")])),
        ("trades",dict(params={"page":2})),
        ("new",dict(params={"network":"solana"})),
        ("rate",dict(params={"ids":",".join((module["USDC"],module["WSOL"],c.mint))})),
        ("rate",dict(params={"ids":",".join((module["WSOL"],module["USDC"],c.pair))})),
        ("mint",dict(json=rpc([c.mint,c.mint]))),
        ("mint",dict(json=rpc([c.pair]))),
        ("mint",dict(json=rpc([c.mint],commitment="processed"))),
        ("migration",dict(json=rpc(tuple(reversed(module["universe"](c)))))),
        ("rug",dict(headers={"Accept-Encoding":"gzip"})),
        ("rug",dict(headers={"X-Fake-Option":"extra"})),
    ):
        phase,_,url,options = expected[name]
        adverse.append((name,phase,url,options|edits))
    adverse.extend([
        ("unknown_report","safety",expected["rug"][2].replace(c.mint,c.pair),{}),
        ("unknown_pool","observations",expected["trades"][2].replace(c.pair,c.mint),{}),
        ("http","discovery",expected["profiles"][2].replace("https:","http:"),{}),
        ("wrong_host","discovery","https://test.invalid/token-boosts/latest/v1",{}),
    ])
    for name,phase,url,opts in adverse:
        blocked = memory(module,reply)
        blocked.new = blocked.ready = (c,)
        blocked.phase = phase
        async with module["session"](blocked) as client:
            try:
                await dispatch(client,url,opts)
            except httpx.RequestError:
                assert blocked.rejects["envelope"] == 1 and blocked.stop,name
                assert not blocked.counters and len(calls)==12,name
            else:
                raise AssertionError(("unexpected admission",name))

    # A repeated public report after a timeout has the same URL and body.
    attempts = []
    def timeout(request):
        attempts.append(1)
        raise httpx.ConnectTimeout("synthetic")
    repeat = memory(module,timeout)
    repeat.new = (c,)
    repeat.phase = "safety"
    async with module["session"](repeat) as client:
        try:
            await client.get(expected["rug"][2])
        except httpx.ConnectTimeout:
            pass
        else:
            raise AssertionError("first call did not time out")
        try:
            await client.get(expected["rug"][2],headers={"Cache-Control":"no-cache"})
        except httpx.RequestError:
            assert repeat.rejects["scope_or_time"] == 1
        else:
            raise AssertionError("duplicate unexpectedly sent")
    assert len(attempts)==1 and repeat.states["rug_transport"]==1
    # Supply legal request shapes but break each required dependency in isolation.
    # Replay changes the JSON RPC id only, after all normal prerequisites.
    first_calls = {}
    for label,names,target in (
            ("unbound_dex",(),"dex"),
            ("premature_migration",(),"migration"),
            ("missing_price",("mint",),"migration"),
            ("missing_mint",("rate",),"migration"),
            ("changed_rpc_id",("mint","rate","migration"),"migration"),
            ("sol_first",(),"sol")):
        probe = memory(module,reply)
        probe.new = probe.ready = (c,)
        async with module["session"](probe) as client:
            for name in names:
                probe.phase,_,url,opts = expected[name]
                await dispatch(client,url,opts)
            probe.phase,_,url,opts = expected[target]
            if label=="changed_rpc_id":
                opts = dict(json=rpc(module["universe"](c),"2"))
            before = len(calls)
            try:
                await dispatch(client,url,opts)
            except httpx.RequestError:
                assert probe.rejects["scope_or_time"]==1 and len(calls)==before,label
                first_calls[label] = "blocked"
            else:
                assert len(calls)==before+1,label
                first_calls[label] = "admitted"
        assert first_calls[label] == ("blocked" if revised else "admitted"),label
    return dict(accepted=len(expected),kinds=dict(normal.counters),envelope_holds=len(adverse),
                sequence_controls=first_calls,
                timed_out_report_backend_calls=1,repeat_held=True,route_calls=0,network_calls=0,
                limit="Admission only. A report timeout cannot be recovered by a repeated request within one cycle.")
