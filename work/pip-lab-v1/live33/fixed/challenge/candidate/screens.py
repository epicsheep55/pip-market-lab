"""Drive the sealed safety caller through the operator session and its actual fence."""
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import runpy
import time

HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[1]
FIXTURE = FIXED / 'execution/screen/stop_gap/fixtures.py'
FIXTURE_HASH = '2b9298d7fc037e6cdcb228664ba2a7a2adf7ea8bfe7b61eb0d6efe46dc25d317'
PROBE = runpy.run_path(str(HERE/'probe.py'))


async def verify(env):
    assert sha256(FIXTURE.read_bytes()).hexdigest() == FIXTURE_HASH
    fixtures=runpy.run_path(str(FIXTURE))
    httpx = env['httpx']
    answers = {}
    for status in (200,401,403,418,429,451):
        calls = []
        fixture = fixtures['Fixture'](batch=True)
        candidates = fixtures['candidates'](time.time())[:2]
        async def answer(req):
            reply = fixture(req)
            calls.append(fixture.calls[-1])
            # The first report is valid. The second report is returned by the same provider.
            code = status if len(calls)==2 else reply.status_code
            return httpx.Response(code,headers=reply.headers,stream=httpx.ByteStream(reply.content))
        now = env['us']()
        scope = env['Fence'](httpx.MockTransport(answer),now-1000,now+60000000,PROBE['Folder'](),offline=True)
        scope.begin(1)
        scope.phase='safety'
        scope.new=tuple(candidates)
        async with env['session'](scope) as client:
            outcomes=await env['safety'].screen(client,candidates,position=1,
                cycle_started=scope.base[1]/1e9,warnings={})
        assert calls[:2]==['rug','rug']
        answers[str(status)] = dict(after_second_report=calls[2:], outcome=[x.reason for x in outcomes],
                                    stopped=scope.stop, suspended=len(scope.suspended))
    return answers


if __name__=='__main__':
    print(json.dumps(asyncio.run(verify(PROBE['load']())),sort_keys=True))
