"""Independent attacks on fictional examples, never retained observations."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def pack(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def seal_fee(packet):
    clean = {k:v for k,v in packet.items() if k != "digest"}
    packet["digest"] = sha256(pack(clean)).hexdigest()


class IndependentWitness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = run_path(str(ROOT / "witness.py"))
        cls.attest = run_path(str(ROOT / "status" / "audit.py"))
        cls.fixture = run_path(str(ROOT.parents[1] / "execution" / "round27" / "test_handoff.py"))
        cls.fees = run_path(str(ROOT / "fees" / "audit.py"))

    def baseline(self):
        return deepcopy(self.api["example"]())

    def evaluate(self, raw, expected):
        result = self.api["check"](raw)
        self.assertEqual(result["mode"], "synthetic-only")
        self.assertIs(result["complete_hypothesis"], expected)
        self.assertIs(result["live_authority"], False)
        self.assertIs(result["trusted"], False)
        for field in ("official_credit", "verified_trades"):
            self.assertIs(type(result[field]), int)
            self.assertEqual(result[field], 0)
        self.assertIs(type(result["reason"]), str)
        return result

    def reject(self, label, candidate, reseal=True, malformed=False):
        with self.subTest(label=label):
            if malformed:
                # The fixture itself refuses malformed selectors, duplicate row
                # indexes and fractional seconds. Also submit their stale review.
                with self.assertRaises(ValueError):
                    self.attest["example"](candidate["body"])
            elif reseal:
                candidate["independent"] = self.attest["example"](candidate["body"])
            self.evaluate(pack(candidate), False)

    def test_01_rehearsal_only(self):
        valid = self.baseline()
        before = pack(valid)
        result = self.evaluate(before, True)
        original = deepcopy(result)
        result.clear()
        self.assertEqual(self.evaluate(before, True), original)
        self.assertEqual(pack(self.baseline()), before)
        for field in ("trusted", "live_authority", "official_credit", "verified_trades"):
            changed = self.baseline()
            changed[field] = True
            self.reject("invented " + field, changed, False)
        for label in ("retained", "official", "synthetic", "", None):
            self.reject(("mode",label),dict(valid,mode=label),False)

    def test_02_json_and_partial_inputs(self):
        data = pack(self.baseline())
        for raw in (None, 0, data.decode("ascii"), b"", b"null", b"[]", b"{}", b"\xff",
                    b'{"mode":"retained",' + data[1:], b'{"mo\\u0064e":"retained",' + data[1:],
                    data + b"{}", data[:-1]):
            with self.subTest(payload=type(raw).__name__):
                self.evaluate(raw,False)
        for key in ("mode","body","independent"):
            changed = self.baseline()
            del changed[key]
            self.reject("missing " + key,changed,False)
        for key in ("rows","selected","handoff","fee_packet","review_at","summary"):
            changed = self.baseline()
            del changed["body"][key]
            self.reject("missing " + key,changed,False)

    def test_03_first_qualifier_cannot_be_replaced(self):
        # An earlier migration can be valid at the scan but stale at the final review.
        # Neither a valid nor an expired first match permits selecting its successor.
        for stamp in (910000, 909999, 835000):
            changed = self.baseline()
            body = changed["body"]
            row = body["rows"][0]
            row.update(veto=False, market_ms=stamp, migration_ms=stamp)
            self.assertTrue(0 <= row["at_ms"] - stamp <= 90000)
            for v in row["votes"]:
                v["vote"] = "YES"
            self.reject(("earlier qualifying",stamp),changed)
        for selected in (0,True,1.0,"1",-1,2):
            changed = self.baseline()
            changed["body"]["selected"] = selected
            self.reject(("selected",selected),changed,malformed=(selected != 0))
        for kind in ("reverse", "duplicate", "cycle", "ordinal", "identity"):
            changed = self.baseline()
            rows = changed["body"]["rows"]
            if kind == "reverse":
                rows.reverse()
            elif kind == "duplicate":
                rows.append(deepcopy(rows[1]))
            elif kind == "cycle":
                rows[1]["cycle"] = rows[0]["cycle"]
            elif kind == "ordinal":
                rows[1]["i"] = 0
            else:
                rows[1]["pool"] = rows[1]["asset"]
            self.reject(kind,changed,malformed=kind in ("duplicate","ordinal"))

    def test_04_time_and_eligibility(self):
        for field, value in (("migration_ms",909999),("market_ms",909999),("at_ms",1000001),
                             ("migration_ms",1000001),("same_mint",False),("same_pool",False),
                             ("confirmed",False),("covered",False),("source",False),
                             ("dex","other"),("veto",True),("source",1)):
            changed = self.baseline()
            changed["body"]["rows"][1][field] = value
            self.reject(("row",field,value),changed)
        for when in (True, 999, 1000.001, 1010, 1000000):
            changed = self.baseline()
            changed["body"]["review_at"] = when
            self.reject(("review",when),changed,malformed=type(when) is not int)
        for i in range(3):
            changed = self.baseline()
            changed["body"]["rows"][1]["votes"][i]["vote"] = "NO"
            self.reject(("voter",i),changed)

    def test_05_handoff_and_fee_swaps(self):
        # The synthetic gold case and the vetoed variant share the prices and amounts.
        vetoed = self.fixture["evidence"](False)
        alternative_fee = json.loads(self.fixture["seal"](self.fixture["review"](vetoed)))
        for candidate in ("handoff", "fee packet", "both"):
            changed = self.baseline()
            body = changed["body"]
            if candidate != "fee packet":
                body["handoff"] = deepcopy(vetoed)
            if candidate != "handoff":
                body["fee_packet"] = deepcopy(alternative_fee)
            self.reject(candidate,changed)
        for field in ("mint","pool","lot","principal","sale_minimum","source_ref","at"):
            changed = self.baseline()
            packet = changed["body"]["fee_packet"]
            original = packet["binding"][field]
            packet["binding"][field] = original + 1 if type(original) is int else "other"
            seal_fee(packet)
            self.reject(("binding",field),changed)
        for side in ("buy","sale"):
            for field,value in (("requested_bps",75),("public_only",False),("source","other"),
                                ("venue","other"),("mint","other"),("pool","other")):
                changed = self.baseline()
                changed["body"]["handoff"]["receipts"][side][field] = value
                self.reject((side,field),changed)

    def test_06_fabricated_reviews(self):
        for key in ("rent","sale_minimum","principal"):
            changed = self.baseline()
            packet = changed["body"]["fee_packet"]
            packet["terms"][key] += 1
            seal_fee(packet)
            self.reject(("stale summary",key),changed)
        for field in ("validated_at","expires_at"):
            changed = self.baseline()
            packet = changed["body"]["fee_packet"]
            packet[field] = 1001 if field=="validated_at" else 1000
            seal_fee(packet)
            self.reject(("fee review clock",field),changed)
        changed = self.baseline()
        packet = changed["body"]["fee_packet"]
        packet["terms"]["entry_fees"]["network"] = 0
        seal_fee(packet)
        changed["body"]["summary"] = self.fees["summarize"](packet["terms"])
        self.reject("stale independent signoff",deepcopy(changed),False)
        # A caller can fabricate every internally consistent synthetic receipt.
        # The counterexample can never confer trust, official credit or authority.
        changed["independent"] = self.attest["example"](changed["body"])
        self.evaluate(pack(changed),True)

    def test_07_ordinal_substitution(self):
        original = self.baseline()["body"]
        screen = original["handoff"]["screen"]
        self.assertEqual(screen["mint"], "1"*31 + "2")
        self.assertEqual(screen["pool"], "1"*31 + "3")
        for asset, pool in ((1,3), (3,2), (2,1), (3,4), (True,2), (1,2.0)):
            for all_visits in (True,False):
                changed = self.baseline()
                for row in changed["body"]["rows"][0 if all_visits else 1:]:
                    row.update(asset=asset,pool=pool)
                self.reject(("ordinals",asset,pool,all_visits),changed)

    def test_08_consistent_but_untrusted_fee_boundary(self):
        for rent, accepted in ((119400,True),(119401,False)):
            with self.subTest(rent=rent):
                changed = self.baseline()
                packet = changed["body"]["fee_packet"]
                packet["terms"]["rent"] = rent
                seal_fee(packet)
                changed["body"]["summary"] = self.fees["summarize"](packet["terms"])
                changed["independent"] = self.attest["example"](changed["body"])
                self.evaluate(pack(changed),accepted)


if __name__ == "__main__":
    unittest.main()
