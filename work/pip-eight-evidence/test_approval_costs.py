"""Approved decisions must use the exact recorded cost row. No account access."""
from copy import deepcopy
from decimal import Decimal as D
import unittest

import approval_costs as ac
import opening_cost as m


class MatchedCostTest(unittest.TestCase):
    def setUp(self):
        self.a, self.b=m.PERIODS[3]
        self.vote=dict(t=self.a,stage='market',cycle=42,digest='a',approved=True,
                       yes=10,symbol='DEMO',veto=False,required=[])
        self.row=dict(cycle=42,hash='a',yes=10,approved=True,kind='included')
        self.set_prices(620000,620124)

    def set_prices(self,raw,ticket,bridge=True,rate=.9998):
        def calc(rent):
            floor=m.floor_raw(D(str(rate)),rent)
            code='blocked' if ticket<floor else 'resize' if raw!=ticket else 'fits'
            return dict(floor=floor,rent=rent,status=code)
        self.row['data']=dict(raw=raw,ticket=ticket,bridge=bridge,rate=rate,
                              primary=calc(m.EXTENDED+int(bridge)*m.STANDARD),single=calc(m.EXTENDED))

    def result(self):
        return ac.match([self.vote],[self.row],self.a,self.b)[0]

    def test_two_accounts_too_expensive_even_when_buy_fee_is_zero(self):
        x=self.result()
        self.assertEqual((x['floor'],x['accounts'],x['primary'],x['one']),
                         (709073,2,'Below minimum','New price needed'))
        self.assertTrue(x['below_without_buy_fee'])
        self.assertNotIn('hash',x)

    def test_full_and_zero_fee_are_separate(self):
        self.set_prices(700000,700000,rate=1.)
        x=self.result()
        self.assertEqual(x['primary'],'Below minimum')
        self.assertFalse(x['below_without_buy_fee'])

    def test_direct_route_counts_one_account(self):
        self.set_prices(420000,420000,False,1.)
        x=self.result()
        self.assertEqual((x['primary'],x['one'],x['accounts']),('Fits model','Fits model',1))
        self.assertFalse(x['below_without_buy_fee'])

    def test_missing_rate_never_becomes_affordable(self):
        self.row.pop('data')
        self.row['kind']='no_rate'
        x=self.result()
        self.assertEqual(x['reason'],'Missing rate')
        self.assertNotIn('ticket',x)

    def test_approval_is_mandatory_and_end_exclusive(self):
        for v in (self.row,self.vote):
            v['approved']=False
        extra=[dict(self.vote,t=self.b,approved=True),dict(self.vote,stage='watch')]
        self.assertEqual(ac.match(extra+[self.vote],[self.row],self.a,self.b),[])

    def test_duplicate_cycle_and_digest_rejected(self):
        with self.assertRaises(ValueError):
            ac.match([self.vote]*2,[self.row]*2,self.a,self.b)

    def test_two_same_token_and_cycle_need_their_own_evidence(self):
        other=dict(self.vote,t=self.a+30,digest='b')
        record=deepcopy(self.row)
        record['hash']='b'
        record['data']['ticket']=420085
        record['data']['raw']=420000
        rows=ac.match([other,self.vote],[record,self.row],self.a,self.b)
        self.assertEqual([r['ticket'] for r in rows],[620124,420085])

    def test_identity_checks(self):
        for bad in [dict(yes=11),dict(approved=False),dict(hash='b'),dict(cycle=32)]:
            with self.subTest(bad),self.assertRaises(ValueError):
                ac.match([self.vote],[dict(self.row,**bad)],self.a,self.b)

    def test_veto_or_bad_minimum_halts_report(self):
        self.vote['veto']=True
        with self.assertRaises(ValueError):
            self.result()
        self.vote['veto']=False
        self.row['data']['primary']['floor']-=1
        with self.assertRaises(ValueError):
            self.result()

    def test_changed_ticket_cannot_be_given_a_price(self):
        self.row['data']['single']['status']='fits'
        with self.assertRaises(ValueError):
            self.result()


class TestReceiptEvidence(unittest.TestCase):
    def setUp(self):
        self.start,self.end=m.PERIODS[4]
        self.v=dict(t=self.start,stage='market',cycle=1,digest='x',approved=True,yes=11,symbol='TEST')
        self.view=dict(time=ac.am.local(self.start),token='TEST',passed=True,yes=11)
        self.q=dict(cycle=1,hash='x',t=self.start,cohort='full',cost=dict(prior_hurdle=.05,hurdle=.28))

    def test_identical_symbol_different_decisions(self):
        second=dict(self.v,t=self.start+10,digest='y',cycle=2)
        second_view=dict(self.view,time=ac.am.local(second['t']))
        q2=dict(self.q,t=second['t'],cycle=2,hash='y',cost=dict(prior_hurdle=.049,hurdle=.20))
        ac.attach_receipts([self.view,second_view],[self.v,second],[q2,self.q],self.end)
        self.assertEqual(self.view['no_deposit'],.05)
        self.assertEqual(second_view['all_deposits'],.20)

    def test_time_cutoff_and_unpriced(self):
        ac.attach_receipts([self.view],[self.v,dict(self.v,t=self.end)],
                           [dict(self.q,t=self.end)],self.end)
        self.assertNotIn('no_deposit',self.view)

    def test_receipt_must_be_from_same_vote(self):
        with self.assertRaises(ValueError):
            ac.attach_receipts([self.view],[self.v],[dict(self.q,hash='b')],self.end)

    def test_multiple_receipts_rejected(self):
        with self.assertRaises(ValueError):
            ac.attach_receipts([self.view],[self.v],[self.q,self.q],self.end)

    def test_inverted_costs_fail(self):
        self.q['cost']['hurdle']=0
        with self.assertRaises(ValueError):
            ac.attach_receipts([self.view],[self.v],[self.q],self.end)

    def test_no_price_attached_to_blocked_vote(self):
        self.v['approved']=False
        self.view['passed']=False
        ac.attach_receipts([self.view],[self.v],[dict(self.q,cohort='near')],self.end)
        self.assertNotIn('all_deposits',self.view)

    def test_only_closed_quantities_are_reported(self):
        match={(1,'x',self.start):['No resale preview','Different quantity']}
        ac.attach_receipts([self.view],[self.v],[self.q],self.end,match)
        self.assertEqual(self.view['sale60'],'Different quantity')
        match[1,'x',self.start][1]='Pending'
        with self.assertRaises(ValueError):
            ac.attach_receipts([self.view],[self.v],[self.q],self.end,match)

    def test_unmatched_quantity_is_a_data_error(self):
        with self.assertRaises(ValueError):
            ac.attach_receipts([self.view],[self.v],[self.q],self.end,{})
