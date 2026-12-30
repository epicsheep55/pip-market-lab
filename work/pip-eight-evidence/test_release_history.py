"""Check the version boundary with fabricated evidence."""
import unittest
from types import SimpleNamespace
import native as n
import post_repair as pr
import frozen_study as fs
from repair_context import correlate
from core.storage import fingerprint

def record(cycle=3,when=100.):
    e=dict(source='live',mint='sample',symbol='test',price=.25,mint_decimals=6,quote_usdc_price=1.)
    return dict(cycle=cycle,at=when,mint='sample',symbol='test',price=.25,evidence=e,evidence_hash=fingerprint(e))
def call(x):
    return fs.project(x,99.,lambda _:None,SimpleNamespace,fingerprint)
def band():
    return dict(approved=False,entered=False,reference_only=False,
        evidence=dict(mint_decimals=6,quote_usdc_price=None,quote_full=False,quote_status='exit preview outside the 3% market price limit'))
class RecordTests(unittest.TestCase):
    def test_exact_input_hash_then_projection(self):
        x=record()
        result=call(x)
        self.assertEqual((result.symbol,result.price),('test',.25))
        self.assertFalse(hasattr(result,'quote_usdc_price'))
        self.assertEqual(fingerprint(x['evidence']),x['evidence_hash'])
        self.assertIn('mint_decimals',x['evidence'])
        x['evidence']['quote_usdc_price']=.996
        with self.assertRaises(ValueError):call(x)
    def test_metadata_and_release_boundaries(self):
        for field,bad in (('quote_usdc_price',True),('mint_decimals',True),('mint_decimals',19),('quote_usdc_price',.987)):
            x=record();x['evidence'][field]=bad;x['evidence_hash']=fingerprint(x['evidence'])
            with self.assertRaises(ValueError):call(x)
        with self.assertRaises(ValueError):call(record(when=95.))
        x=record();x['evidence'].pop('mint_decimals')
        with self.assertRaises(ValueError):call(x)
        x['evidence'].pop('quote_usdc_price')
        with self.assertRaises(ValueError):call(x)
        x['at']=95
        self.assertIsNone(call(x))
    def test_never_approve_failed_band(self):
        self.assertEqual(pr.tally([band()])['band_exit'],1)
        for k in ('approved','entered'):
            with self.assertRaises(ValueError):pr.tally([band()|{k:True}])
        for k,v in (('entry_quote_raw',1),('quote_full',True),('quote_usdc_price',1)):
            x=band();x['evidence'][k]=v
            with self.assertRaises(ValueError):pr.tally([x])
    def test_ambiguous_final_notice(self):
        self.assertEqual(correlate([(12,'sale'),(50,'read'),(60,'enabled')],[8]),([10],['sale']))
        for pts,events in (([8,10],[(12,'sale')]),([3],[(5,'sale'),(8,'market')]),
                ([3],[(35,'sale')]),([8],[(10,'buy'),(12,'read'),(22,'enabled')])):
            with self.assertRaises(ValueError):correlate(events,pts)

