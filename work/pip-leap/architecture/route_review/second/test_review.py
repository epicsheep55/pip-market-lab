"""Synthetic strings and voting possibilities only."""
from review import *
from types import SimpleNamespace
import unittest
def c(s,f=False):
    return SimpleNamespace(quote_status=s,quote_full=f)

class Cases(unittest.TestCase):
    def test_early(self):
        for text,reason in EARLY.items():
            self.assertEqual(label(c(text)),'skip_'+reason)
            self.assertEqual(label(c(text+'!')),'unknown')
            self.assertEqual(label(c(text,True)),'conflict')
    def test_exact(self):
        msg='Impact 1.34% exceeds the 1% cap'
        self.assertEqual(label(c(msg+' on entry · exit quote skipped')),'impact_entry')
        self.assertEqual(label(c('Jupiter estimate · '+msg+' on exit')),'impact_exit')
        self.assertEqual(label(c('entry '+msg)),'impact_entry')
        self.assertEqual(label(c(msg.replace('1.34','1.00'))),'conflict')
        self.assertEqual(label(c('entry '+msg+' on exit')),'conflict')
        self.assertEqual(label(c('text '+msg)),'unknown')
        self.assertEqual(label(c(msg.replace('1.34','1.00000001'))),'impact_unspecified')
    def test_complete(self):
        self.assertEqual(label(c('verified',True)),'complete')
        self.assertEqual(label(c('verified',False)),'conflict')
        for x in ('',None,123,'other'):self.assertEqual(label(c(x)),'unknown')
        for label1,group in [(UNSUPPORTED,'unsupported_'),(MISSING,'incomplete_')]:
            for z in label1:
                for head in ('','entry ','exit '):
                    self.assertEqual(label(c(head+z)),group+(head.strip()or 'unspecified'))
    def test_ceilings(self):
        for n in range(512):
            seats={a for i,a in enumerate(RESEARCH)if (n>>i)&1}
            for upgraded in (False,True):
                expected=sum(a in seats or a==MACRO or (upgraded and a==LIQ) for a in RESEARCH)+3
                self.assertEqual(ceiling(seats,upgraded),expected)
        for seats in ([RUG,RUG],['DEV'],[MACRO,'EXIT_MANAGER']):
            with self.assertRaises(ValueError):ceiling(seats,True)
    def test_partial(self):
        rows=[SimpleNamespace(coin=SimpleNamespace(mint='coin',quote_full=True,quote_status='verified'),
                     cycle=i,signals=RESEARCH[:i]+(MACRO,)) for i in range(1,9)]
        why={(i,'coin'):{}for i in range(1,9)}
        x=compute(rows,why)
        self.assertEqual(x['counts']['all']['reviews'],{'checks':8,'mints':1})
        self.assertEqual(x['counts']['complete']['pair']['checks'],4)
        self.assertEqual(n(x['counts']['all'],'both_total'),4)
        self.assertEqual(n(x['counts']['all'],'risk_total'),3)
if __name__=='__main__':unittest.main()
