from types import SimpleNamespace
import unittest
import receipt_match as r


class TestReceiptMatching(unittest.TestCase):
    def setUp(self):
        self.s=dict(t=100,pool='a',tag='token',price=3)
        self.p=dict(obs=1000,t=1040,pool='a',token='token',p=4,good=True)
        self.c=SimpleNamespace(quote_full=True,quote_status='verified',quote_pool='a',pair='a',
                               quote_mint_in_scope='b',mint='b',tokens_quote_raw=15,return_quote_raw=14)

    def test_exact_amount_only(self):
        self.assertEqual(r.compare(15,r.units(self.c)),'Same quantity')
        self.assertEqual(r.compare(16,r.units(self.c)),'Different quantity')

    def test_incomplete(self):
        self.c.quote_full=False
        self.assertEqual(r.compare(15,r.units(self.c)),'No resale preview')

    def test_wrong_pool_cannot_match(self):
        self.c.pair='c'
        with self.assertRaises(ValueError):
            r.units(self.c)

    def test_missing_and_waiting(self):
        self.assertEqual(r.first(self.s,[],15,1389),'waiting')
        self.assertEqual(r.compare(15,r.first(self.s,[],15,1390)),'No price')

    def test_only_first_observation(self):
        later=dict(self.p,t=1050,p=9)
        self.assertEqual(r.first(self.s,[dict(self.p,obs=999),dict(self.p,pool='b'),
                                         dict(self.p,good=False),self.p,later],15,1490),self.p)

    def test_publication_cutoff(self):
        last=dict(self.p,obs=1300,t=1390)
        self.assertEqual(r.first(self.s,[last],15,1500),last)
        self.assertEqual(r.first(self.s,[dict(last,t=1390.001)],15,1500),'missing')
