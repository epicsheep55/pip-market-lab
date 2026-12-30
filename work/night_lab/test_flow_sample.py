"""The external observation is read-only and must match its public ballot exactly."""
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase
import json
import flow_sample

T=1800000000.
M='a'*18
YES=['RUG_GUARD','MACRO_CHIEF','POSITION_SIZER','LIQUIDITY_WARDEN','EXIT_MANAGER','SNIPER_EXEC',
     'VOLUME_ANALYST','MIGRATION']


class FlowCase(TestCase):
    def setUp(self):
        p=TemporaryDirectory()
        self.addCleanup(p.cleanup)
        self.root=Path(p.name)
        self.item=dict(seconds=300,lookups=1,whale='no_significant_net_flow',
              smart_trader='no_data',top_pnl='no_significant_net_flow',ticker='SOLC',
              checked=T+4,cycle=669,token=M,at=T,amount=.82,gap=2.89,raw='PRIVATE')
        self.row=dict(cycle=669,at=T,token=M,faults=0,reference=False,approved=False,
              vetoes=[],yes=8,progress=[13,545],gap=2.89,amount=.82,coverage=dict(quote=True),
              pool='market',votes=list(YES),values=dict(whale_wallets=3,whale_net_usd=2015.32,whale_dominance_pct=73.02))
        self.p=dict(at=T,cycle=669,pool='market',horizons={'300':dict(observed=T+310,received=T+311,move=-3.1)})
        self.d=dict(reviews=[self.row],points={'clear-'+M:self.p},last=T+555,cutoff=T+6600)

    def inspect(self,**kw):
        (self.root/'nansen-check.json').write_text(json.dumps(dict(self.item,**kw)),'utf8')
        return flow_sample.check(self.d,self.root)

    def test_no_matching_lookup_or_no_identical_ballot_means_no_claim(self):
        self.assertIsNone(flow_sample.check(self.d,self.root))
        for fields in (dict(checked=T+.1+15),dict(seconds=1800),dict(lookups=2),
                       dict(smart_trader='no_significant_net_flow'),dict(cycle=9),dict(token='x')):
            self.assertIsNone(self.inspect(**fields))
        self.row['votes'][3]='X_SENTIMENT'
        self.assertIsNone(self.inspect())

    def test_no_raw_text_and_no_future_price(self):
        result=self.inspect()
        self.assertEqual(result['follow'],{'five':-3.1})
        html=flow_sample.panel(dict(independent=result))
        self.assertNotIn('PRIVATE',html)
        self.assertIn('73.0%',html)
        self.assertIn('no Smart Trader data',html)
        self.assertNotIn('15 minutes',html)

    def test_pool_switch_or_late_mark_is_not_a_match(self):
        self.p['horizons']['300']['received']=T+360
        self.assertIsNone(self.inspect()['follow']['five'])
        self.p['pool']='different'
        self.assertEqual(self.inspect()['follow'],{})
