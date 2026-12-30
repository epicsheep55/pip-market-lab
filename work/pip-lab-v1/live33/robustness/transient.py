"""Invented monotonic clock and second responses. No outside calls or timers."""
import asyncio
from contextlib import asynccontextmanager
from email.utils import formatdate
from itertools import permutations
from recovery import Gate, retry


WALL=2_000_000_000
DATE=formatdate(WALL,usegmt=True)
FIRST=(None,None,'ConnectTimeout')


@asynccontextmanager
async def virtual(deadline):
    assert deadline<=105.
    yield


async def scenario(order=(2,1,0),*,schedule=None,first_seconds=4.,latency=.25,
                   until=0.,deadline=135.,result='valid',gate=None,all_ok=False,bad_peer=None):
    gate=gate or Gate()
    r=gate.begin(order,100.,deadline)
    now=[100.+first_seconds]
    attempts=[]
    async def inspect(i):
        mint='invented-'+str(i)
        async def second():
            attempts.append(i)
            now[0]+=latency
            if result=='timeout':
                raise TimeoutError
            data=dict(mint=mint,risks=[])
            if result=='wrong': data['mint']='unrelated'
            fields={'valid':([DATE],[]),'old':([DATE],['601']),'future':([formatdate(WALL+1,usegmt=True)],[]),
                    'missing':([],[]),'cached':([DATE],['600'])}
            dates,ages=fields.get(result,([DATE],[]))
            if result=='invalid': return None,None,'invalid report',dates,ages
            if result=='503': return None,None,'HTTP 503',dates,ages
            return data,WALL,'OK',dates,ages
        first=({'mint':mint},WALL,'OK') if all_ok else FIRST
        if i==order[-1] and bad_peer:
            first=(None,None,bad_peer)
        got=await retry(r,i,mint,first,second,cooldown=lambda:until,wall_time=lambda:WALL,
                       clock=lambda:now[0],timeout_at=virtual)
        return i,got
    try:
        rows=dict(await asyncio.gather(*(inspect(i) for i in (schedule or order))))
        assert len(attempts)<=1 and (not attempts or attempts==[order[0]])
        assert set(rows)==set(order)
        return attempts,rows
    finally:
        r.finish()


async def exercise():
    for schedule in permutations((0,1,2)):
        sent,values=await scenario(schedule=schedule)
        assert sent==[2] and values[2][2]=='OK' and values[0]==values[1]==FIRST
    denied=[]
    for why,params in [('sibling 429',dict(bad_peer='HTTP 429')),('same-host cooldown',dict(until=105)),
                       ('malformed sibling',dict(bad_peer='invalid report')),
                       ('5 s exhausted',dict(first_seconds=5.)),('outer cap exhausted',dict(deadline=104.))]:
        sent,values=await scenario(**params)
        assert not sent and values[2]==FIRST
        denied.append(why)
    late=[]
    for why,params in [('at fetch limit',dict(latency=1.)),('after fetch limit',dict(latency=1.01)),
                       ('outer deadline',dict(deadline=104.1)),('outer timeout raised',dict(result='timeout')),
                       *[(s,dict(result=s)) for s in ('wrong','old','future','missing','invalid','503')]]:
        sent,values=await scenario(**params)
        assert sent==[2] and values[2]==FIRST
        late.append(why)
    sent,values=await scenario(result='cached')
    assert sent==[2] and values[2][1]==WALL-600
    g=Gate()
    attempted=[]
    accepted=[]
    for params in [dict(result='timeout'),{}, {},dict(all_ok=True),{}]:
        sent,values=await scenario(gate=g,**params)
        attempted.append(len(sent))
        accepted.append(sum(row[2]=='OK' for row in values.values()))
    assert attempted==[1,0,0,0,1] and accepted==[0,0,0,3,1]
    return dict(orders=6,first_seconds=4,recovered_after_seconds=4.25,priority=2,
                denied_before_attempt=denied,failed_second_attempt=late,
                cached_observation_age=600,retry_counts=attempted,
                accepted_transport_results=accepted,trade_approvals=0)


def run():
    return asyncio.run(exercise())
