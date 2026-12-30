"""Independent invented inputs and expected values. Python 3.12 -B -I -S test_audit.py."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("fees_audit47", Path(__file__).with_name("audit.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def native(n=5, value=None, embedded=False):
    return dict(units=n, denomination="lamports", micro_usdc=value, included=embedded)


def invented():
    return dict(principal=500000, sale_minimum=490000, rent=112000,
                entry_fees=dict(network=native(20000, 7000), priority=300, setup=500, other=200),
                exit_fees=dict(network=7000, priority=native(5,None,True), setup=0, other=0))


def expected():
    return dict(principal=500000, sale_minimum=490000, entry_fee=8000, exit_fee=7000,
                combined_fees=15000, rent=112000, debit=620000, net_minimum=483000,
                net_recovery=475000, entry_room=0, required_sale=490000, fee_room=0,
                change_excluding_rent=-25000, cash_after_entry=7380000,
                cash_after_pair_before_refund=7863000, cash_change=-137000,
                break_even_sale=627000, cap_met=True, recovery_met=True)


class CostAudit(unittest.TestCase):
    def test_two_exact_boundaries_no_profit(self):
        terms, claim = invented(), expected()
        self.assertEqual(audit.summarize(terms), claim)
        self.assertIsNone(audit.verify(terms, claim))
        self.assertEqual((terms,claim), (invented(),expected()))

    def test_independent_one_unit_changes(self):
        for sale, rent, cap, recovery in ((489999,112000,True,False), (490000,112001,False,True),
                                         (489999,112001,False,False), (490001,111999,True,True)):
            values = audit.summarize(dict(invented(), sale_minimum=sale,rent=rent))
            self.assertEqual((values["cap_met"],values["recovery_met"]),(cap,recovery))

    def test_cash_restoration_is_separate(self):
        for back, cash in ((626999,7999999),(627000,8000000),(627001,8000001)):
            record = audit.summarize(dict(invented(),sale_minimum=back))
            self.assertEqual(record["cash_after_pair_before_refund"], cash)
            self.assertTrue(record["recovery_met"])

    def test_unknown_native_cost_blocks_unless_embedded_or_zero(self):
        terms = invented()
        terms["exit_fees"]["priority"] = native()
        self.assertRaises(ValueError, audit.summarize, terms)
        for detail in (native(0),native(0,0),native(20,12,True),native(5,None,True)):
            terms["exit_fees"]["priority"] = detail
            self.assertEqual(audit.summarize(terms), expected())

    def test_micro_usdc_needs_no_conversion(self):
        for amount in (None,7000):
            terms = invented()
            terms["exit_fees"]["network"] = dict(native(7000,amount),denomination="micro_usdc")
            self.assertEqual(audit.summarize(terms), expected())

    def test_reject_bad_denominations_and_valuations(self):
        details = [native(1,0),native(0,1),native(1,0,True),native(-1,1),native(1,-1),native(True,1),
                   native(1,True),native(1,1,1),dict(native(1,2),denomination="micro_usdc"),
                   dict(native(1,1),denomination="USD"),dict(native(1,1),denomination=[])]
        for field in native():
            detail = native(1,1)
            del detail[field]
            details.append(detail)
        for detail in details:
            terms = invented()
            terms["entry_fees"]["other"] = detail
            self.assertRaises(ValueError, audit.summarize, terms)

    def test_missing_fee_category_or_extra_claim(self):
        for side in ("entry_fees","exit_fees"):
            for key in ("network","priority","setup","other"):
                terms = invented()
                del terms[side][key]
                self.assertRaises(ValueError, audit.summarize, terms)
            terms = invented()
            terms[side]["refund"] = 112000
            self.assertRaises(ValueError, audit.summarize, terms)
        self.assertRaises(ValueError, audit.summarize, dict(invented(), refund=112000))

    def test_noninteger_scalar_or_wrong_principal(self):
        for field in invented():
            terms = invented()
            del terms[field]
            self.assertRaises(ValueError, audit.summarize, terms)
        for k in ("principal","rent","sale_minimum"):
            for v in (None,True,False,-1,0.0,"0"):
                self.assertRaises(ValueError, audit.summarize, dict(invented(),**{k:v}))
        for extra in (dict(principal=500001),dict(principal=499999),dict(sale_minimum=0)):
            self.assertRaises(ValueError, audit.summarize, dict(invented(),**extra))

    def test_changed_or_missing_claimed_values(self):
        for key, value in expected().items():
            for bad in (None, int(value) if type(value) is bool else float(value),
                        not value if type(value) is bool else value+1):
                self.assertRaises(ValueError, audit.verify, invented(), dict(expected(),**{key:bad}))
            claim = expected()
            del claim[key]
            self.assertRaises(ValueError, audit.verify, invented(), claim)
        self.assertRaises(ValueError, audit.verify, invented(), dict(expected(),approved=True))

    def test_swap_charge_split_without_changing_combined_total(self):
        terms = invented()
        terms["exit_fees"]["network"] -= 1
        terms["entry_fees"]["priority"] += 1
        self.assertRaises(ValueError, audit.verify, terms, expected())
        record = audit.summarize(terms)
        self.assertFalse(record["cap_met"])
        self.assertEqual(record["fee_room"],0)

    def test_negative_credit_is_visible(self):
        x = audit.summarize(dict(invented(), sale_minimum=1))
        self.assertEqual(x["net_minimum"],-6999)
        self.assertEqual(x["cash_after_pair_before_refund"],7373001)
        self.assertFalse(x["recovery_met"])

    def test_synthetic_example_no_refund(self):
        terms = audit.example()
        original = deepcopy(terms)
        values = audit.summarize(terms)
        self.assertEqual((values["net_recovery"],values["cash_change"]), (475000,-135000))
        self.assertEqual(terms, original)
        for key in ("approved","authorized","live_authority","verified_trades"):
            self.assertNotIn(key, values)


if __name__ == "__main__":
    unittest.main()
