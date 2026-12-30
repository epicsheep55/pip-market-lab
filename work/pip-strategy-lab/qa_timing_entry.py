"""Synthetic two-interval test, including independent wallet re-evaluation. Offline only."""
from pathlib import Path
import sys, time, unittest
from unittest.mock import patch
region=sys.argv.pop(1)
if region not in ('pip-strength-v1','pip-strength-preview'):raise ValueError('fixture version')
stage=Path(__file__).resolve().parent.parent/region
sys.path.insert(0,str(stage))
from tests import test_market_entry as fixtures
from tests import test_balance_integration as f
from core.models import Batch
from core.pipeline import Pipeline
from data.mock import strong

class TimingEntry(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        fixtures.MarketFlow.setUp(self)
        self.enterContext(patch('socket.socket.connect',side_effect=AssertionError('no network')))

    async def proof(self, *, rising=True, warning=False, stale=False):
        t=self.fx
        await t._fund()
        t.broker=t.session.rpc=t._bank(buy=f.STRONG_BUY,bridge=True)
        t.session.market=True
        t.session.publish('Synthetic ballot',available=True)
        now=time.time()
        price=f.STRONG_BUY*1000/f.END
        for offset,scale in [(990,.97 if rising else .87),(391,.98),(331,.99)]:
            stamp=now-offset
            c=strong(stamp,source="live",mint=f.JUP,symbol="TEST",pair=f.POOL,ticket=.80,
                  price=price*scale,token_program=f.TOKEN_PROGRAM,mint_check="verified",
                  quote_mint=f.WSOL,dev_status="unresolved project risk"if warning and offset==990 else "")
            p=Pipeline(t.state,t.writer,run_id=f.RUN)
            await p.process(Batch(candidates=[c],source="live"),now=stamp)
        if stale:t.session.enabled_at=time.time()+180
        weak=dict(x_mentions=None,x_at=None,tg_mentions=None,tg_at=None,dev_rugs=None,dev_at=None,
                  dev_prior_launches=None,quote_mint=f.WSOL,whale_net_usd=45,volume_median_5m=25000)
        row=await t._scan(f.STRONG_BUY,693_000,bridge=True,liquidity=120_000,target=800_000,adverse=weak)
        await t.session.tick()
        printed=[region,int(row['yes']),bool(row['approved']),int(t.send.await_count)]
        if not warning and rising and not stale:
            print('Synthetic window, YES, approved, inert sends',*printed)
            if region=='pip-strength-preview':
                self.assertEqual(printed[1:],[10,True,1])
                self.assertEqual(t.session.journal.pending['intent']['raw'],f.STRONG_BUY)
            else:
                self.assertEqual(printed[1:],[9,False,0])
        else:
            t._never_submitted()

    async def test_missing_interval(self):await self.proof()
    async def test_excessive_gain(self):await self.proof(rising=False)
    async def test_stale_ballot(self):await self.proof(stale=True)
    async def test_warning(self):await self.proof(warning=True)

if __name__=='__main__':unittest.main()
