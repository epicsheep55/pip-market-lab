"""Synthetic header timing and handoff tests. No instructions, clients or external data."""
import ast
import asyncio
from decimal import Decimal
from email.utils import formatdate, parsedate_to_datetime
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import SimpleNamespace as Box

FIXED = Path(__file__).resolve().parents[2]
NS = 10**9
BASE = 1_700_000_000
MARKET = '3112a83f42c7d31e0ff2592835ccc005e1e4bc6d3351692b46f90a4f53818a76'
COLLECTOR = '205554d8b1538b3b3ed04e3223f2405e601b4da931e1e3fc36490b48af1c8b7e'


class Refused(Exception):
    pass


class Wire:
    """Time advances without sleeping. Only a harmless numeric string is read."""
    def __init__(self, ns, preload):
        self.elapsed, self.preload, self.tick, self.calls = ns, preload, 0, 0
        self.status_code = 200
        self.headers = {'date':formatdate(BASE,usegmt=True), 'age':'7'}

    def stream(self, method, parsed, **kwargs):
        assert method == "GET" and kwargs['follow_redirects'] is False
        self.calls += 1
        return self

    async def __aenter__(self):
        if self.preload:
            self.tick += self.elapsed
        return self

    async def __aexit__(self, *args):
        return False

    async def aiter_bytes(self, size):
        yield b'{"priceImpact":1.000000000000000001}'
        if not self.preload:
            self.tick += self.elapsed


async def read(ns, preload):
    source = (FIXED / 'operator/trial02/data/market_checks.py').read_bytes()
    assert sha256(source).hexdigest() == MARKET
    nodes = [n for n in ast.parse(source).body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))
             and n.name in ('_unique','_request')]
    assert len(nodes)==2
    wire = Wire(ns,preload)
    url = lambda _:Box(scheme='https',host='inert.invalid',userinfo='',fragment='')
    env = dict(_COOL={}, _LIMIT=196608, QUOTE='order', PRICE='price', Unavailable=Refused,
               Decimal=Decimal, json=json, parsedate_to_datetime=parsedate_to_datetime,
               asyncio=asyncio, httpx=Box(URL=url,HTTPError=OSError,InvalidURL=ValueError),
               time=Box(time=lambda:BASE, monotonic=lambda:wire.tick / NS),
               _response_clock=lambda:wire.tick)
    exec(compile(ast.Module(body=nodes,type_ignores=[]),'<timing-only>','exec'),env)
    try:
        data = await env['_request'](wire,'GET','order',ttl=8)
        assert data['priceImpact']==Decimal('1.000000000000000001')
        accepted = True
    except Refused as exc:
        assert str(exc)=='stale or invalid response'
        accepted = False
    assert wire.calls==1 and wire.tick==ns
    return accepted


def verify():
    results = [[asyncio.run(read(NS+delta,buffer)) for delta in (-1,0,1)] for buffer in (False,True)]
    assert results==[[True,True,False],[True,True,True]]
    path = FIXED / 'dataset/field/collector.py'
    assert sha256(path.read_bytes()).hexdigest() == COLLECTOR
    Pair = runpy.run_path(str(path))['Pair']
    nominal = 500000
    # A recorder is not the send gate. The operator must veto a stale attempt before it starts.
    stale = Pair('order',nominal,BASE,0)
    stale.start('entry','order',74,nominal,BASE+20_000_000,20*NS)
    assert stale.last_dispatch == (BASE+20_000_000,20*NS)
    failed = stale.fail('expired','batch_elapsed')
    assert failed['event']=='expired' and stale.measures() is None
    for gap in (2_100_000_000 - 1, 2_100_000_000):
        other = Pair('order',nominal,BASE+20_000_000,20*NS,previous=stale.last_dispatch)
        try:
            other.start('entry','order',74,nominal,BASE+22_100_000,20*NS+gap)
        except ValueError:
            assert gap < 2_100_000_000
        else:
            assert gap == 2_100_000_000
    return dict(at_seven_seconds_age=dict(native_stream=results[0],prebuffered_stream=results[1]),
                stale_attempt_recordable=True, carried_failed_dispatch=True, actual_requests=0)


if __name__ == '__main__':
    print(json.dumps(verify(),sort_keys=True))
