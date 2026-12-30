"""Synthetic early wakes exercise the staged guarded preview, never a socket."""
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock,patch
from data import entry_quotes as q
from core.models import Candidate,Plan

async def run(wakes=(6,2,0),*,resolution=.015625,until=20.,valid_for=20.,
              freeze=False,rate_limited=False,denied=False,passing=True):
    sent, pauses, checks=[],[],[]
    t=0.
    client=Mock(params={},auth=None,headers={})
    client.build_request.return_value.headers={}
    c=Candidate('mint-test','SIM',1.,1000.,quote_mint=q.USDC)
    p=q._Pace()
    p.due=2.1
    cool={}
    async def sleep(delay):
        nonlocal t
        i=len(pauses)
        if i>=len(wakes):raise AssertionError('excess waits')
        pauses.append(round(delay*1e6))
        if not freeze:t+=max(0.,delay-wakes[i]/1000.)
        if rate_limited:cool[client]={'api.jup.ag':100.0}
    def validate(candidate,usd):
        checks.append(round(t*1e6))
        return candidate is c and t<valid_for and passing
    async def read(*args,**kwargs):
        sent.append(round(t*1e6))
        if denied:raise q.Unavailable('refused')
        return {'outAmount':'500000'}
    timer=NS(monotonic=lambda:t,time=lambda:1000.+t,
             get_clock_info=lambda what:NS(resolution=resolution))
    preview=NS(eligible=lambda *_:True,BUILD=q.route_preview.BUILD,
               params=q.route_preview.params,measure=lambda *_a,**_kw:(496250,0.1))
    why='received'
    with patch.multiple(q,time=timer,asyncio=NS(sleep=sleep),_COOL=cool,route_preview=preview,
                        _request=read,_route=lambda *_:None):
        try:
            await q._leg(client,p,c,q.USDC,c.mint,500000,plan=Plan(.50,.1),
                         deadline=until,reference_guard=validate,preview_point='synthetic',usdc=1.)
        except (q.Unavailable,TimeoutError) as exc:
            why='deadline' if isinstance(exc,TimeoutError) else str(exc)
    return dict(sent=sent,wait_us=pauses,why=why,proof_us=checks)

class GuardedWake(unittest.IsolatedAsyncioTestCase):
    async def test_one_wake_needs_no_extra_delay(self):
        r=await run((0,))
        self.assertEqual(r['sent'],[2_100_000])
        self.assertEqual(r['wait_us'],[2_100_000])
    async def test_two_early_returns_with_progress(self):
        for sequence in [(6,2,0),(9,5,2),(12,4,1)]:
            r=await run(sequence)
            self.assertEqual(len(r['sent']),1)
            self.assertGreaterEqual(r['sent'][0],2_100_000)
            self.assertLessEqual(r['sent'][0],2_116_000)
            self.assertLessEqual(len(r['wait_us']),3)
    async def test_deadline_and_evidence_both_age(self):
        for args in (dict(until=2.099),dict(valid_for=2.098),dict(passing=False)):
            r=await run(**args)
            self.assertEqual(r['sent'],[])
    async def test_frozen_or_repeatedly_early_is_bounded(self):
        for args in (dict(freeze=True),dict(wakes=(6,2,50),resolution=.000001)):
            r=await run(**args)
            self.assertEqual(r['sent'],[])
            self.assertLessEqual(len(r['wait_us']),3)
    async def test_no_request_during_new_cooldown(self):
        r=await run((0,),rate_limited=True)
        self.assertEqual(r['sent'],[])
    async def test_one_refusal_stops_the_read(self):
        r=await run(denied=True)
        self.assertEqual(r['why'],'refused')
        self.assertEqual(len(r['sent']),1)
    async def test_resolution_never_extends_deadline(self):
        for until in (2.1,2.100001,2.104,2.13):
            r=await run(until=until)
            self.assertTrue(all(2_100_000<=s<until*1e6 for s in r['sent']))
