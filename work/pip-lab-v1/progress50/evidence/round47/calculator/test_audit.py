"""Synthetic challenge cases only. Run with Python 3.12 -B -I -S."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
from unittest import TestCase, main


adapter = run_path(str(Path(__file__).with_name("audit.py")))
validate, example = adapter["validate"], adapter["example"]


def encode(record):
    return json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def test_seal(packet):
    """Only for invented test variations. No input or stored review is modified."""
    clean = {key: value for key, value in packet.items() if key != "digest"}
    return clean | {"digest": sha256(encode(clean)).hexdigest()}


class OfflineTests(TestCase):
    def setUp(self):
        self.h, self.at, self.packet = example()

    def evaluate(self, x, at, packet):
        snapshot = deepcopy((x, at, packet))
        result = validate(x, at, packet)
        self.assertEqual(snapshot, (x, at, packet))
        self.assertIs(result["approval_granted"], False)
        self.assertIs(result["execution_verified"], False)
        self.assertEqual(result["forward_trades"], 0)
        self.assertIs(result["consistent"], result["comparison"] is not None)
        return result

    def test_exact_immutable_control(self):
        result = self.evaluate(self.h, self.at, self.packet)
        for name in ("market_diagnostic", "measured", "consistent", "target_pair"):
            self.assertIs(result[name], True)
        self.assertEqual(result["comparison"],
                         dict(principal=500000, lot=993, sale_minimum=486374, entry_fee=600, exit_fee=600,
                              debit=501600, rent=1000, net_minimum=485774, after_fees=485174,
                              required=475000, cap_ok=True, recovery_ok=True, economic_ok=True))
        self.assertEqual(result, self.evaluate(encode(self.h), 1000, encode(self.packet)))

    def test_missing_leg_never_implies_zero(self):
        for side in ("buy", "sale"):
            x = deepcopy(self.h)
            x["screen"][side] = x["receipts"][side] = None
            x["missing"][side] = "timeout"
            result = self.evaluate(x, 1000, self.packet)
            self.assertTrue(result["market_diagnostic"])
            self.assertFalse(result["measured"])
            self.assertIsNone(result["comparison"])
            self.assertIn(side+"_missing_timeout", result["reasons"]["missing"])

    def test_pasted_or_out_of_order_receipts(self):
        for side, key, value in (("buy","received_at",953), ("sale","requested_at",951),
                                 ("buy","input_raw",500001), ("sale","input_raw",1000),
                                 ("sale","source","other"), ("sale","public_only",False)):
            with self.subTest(side=side, key=key):
                x = deepcopy(self.h)
                x["receipts"][side][key] = value
                result = self.evaluate(x, 1000, self.packet)
                self.assertFalse(result["measured"])
                self.assertIsNone(result["comparison"])

    def test_expiry_and_external_review_time(self):
        for at in (True, 999, 1000.001):
            result = self.evaluate(self.h, at, self.packet)
            self.assertFalse(result["market_diagnostic"])
            self.assertFalse(result["consistent"])
        for changes in ({"expires_at": 1000}, {"validated_at": 1000.1}):
            result = self.evaluate(self.h, 1000, test_seal(self.packet | changes))
            self.assertTrue(result["measured"])
            self.assertIn("join_time", result["reasons"]["join"])

    def test_no_packet_or_broken_seal(self):
        stale = deepcopy(self.packet)
        stale["terms"]["entry_fees"]["network"] = 99
        for bad in (None, stale, self.packet | {"digest":"0"*64}, b'{"a":1,"a":2}'):
            result = self.evaluate(self.h, self.at, bad)
            self.assertTrue(result["measured"])
            self.assertFalse(result["consistent"])

    def test_resealed_packet_cannot_replace_lot_or_quote(self):
        for key, value in (("lot", 1000), ("lot", 993.0), ("sale_minimum", 486375),
                           ("pool", "swapped"), ("source_ref", "0"*64)):
            packet = deepcopy(self.packet)
            packet["binding"][key] = value
            result = self.evaluate(self.h, self.at, test_seal(packet))
            self.assertFalse(result["consistent"])
            self.assertIn("join_binding", result["reasons"]["join"])

    def test_included_and_unpriced_charges(self):
        charges = self.packet["terms"]["exit_fees"]
        charges["priority"] = dict(units=5, denomination="lamports", micro_usdc=None, included=False)
        result = self.evaluate(self.h, self.at, test_seal(self.packet))
        self.assertFalse(result["consistent"])
        charges["priority"]["included"] = True
        result = self.evaluate(self.h, self.at, test_seal(self.packet))
        self.assertEqual(result["comparison"]["exit_fee"], 500)
        charges["other"] = True
        self.assertFalse(self.evaluate(self.h, self.at, test_seal(self.packet))["consistent"])

    def test_original_cap_and_recovery_one_unit_edges(self):
        for offset in (0,1):
            for rent in (119400,119401):
                self.packet["terms"]["rent"] = rent
                self.packet["terms"]["exit_fees"]["other"] = 10174+offset
                result = self.evaluate(self.h, self.at, test_seal(self.packet))
                cost = result["comparison"]
                self.assertTrue(result["consistent"])
                self.assertEqual(cost["after_fees"],475000-offset)
                self.assertEqual(cost["debit"],500600+rent)
                self.assertIs(cost["cap_ok"], rent == 119400)
                self.assertIs(cost["recovery_ok"], offset == 0)
                self.assertIs(cost["economic_ok"], rent == 119400 and offset == 0)
                self.assertIs(result["target_pair"], cost["economic_ok"])

    def test_veto_never_overridden_by_match(self):
        fixture = run_path(str(adapter["LAB"]/"round27/test_handoff.py"))
        x = fixture["evidence"](False)
        result = self.evaluate(x, 1000, fixture["seal"](fixture["review"](x)))
        self.assertTrue(result["consistent"] and result["comparison"]["economic_ok"])
        self.assertFalse(result["target_pair"])
        self.assertIn("reference", result["reasons"])

    def test_malformed_inputs_and_duplicated_keys(self):
        for packet in (True, [], {"value":float("nan")}):
            with self.assertRaises(ValueError):
                validate(self.h, self.at, packet)
        raw = encode(self.h).replace(b'"screen":', b'"screen":{},"screen":', 1)
        self.assertFalse(self.evaluate(raw, self.at, self.packet)["measured"])

    def test_digest_is_not_authentication(self):
        self.packet["terms"]["entry_fees"]["network"] = 0
        result = self.evaluate(self.h, self.at, test_seal(self.packet))
        self.assertTrue(result["consistent"])
        self.assertEqual(result["comparison"]["entry_fee"], 100)


if __name__ == "__main__":
    main()
