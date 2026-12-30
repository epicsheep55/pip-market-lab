"""Build a second set of synthetic digest inputs without importing the producer."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import unittest


module = run_path(str(Path(__file__).resolve().with_name("audit.py")))
example, validate = module["example"], module["validate"]


def case(n=0):
    return dict(rows=[dict(i=0, asset=5+n, pool=200+n), dict(i=1, asset=11+n, pool=300+n)],
                selected=1, handoff={"lot": 388+n, "legs": ["buy","sell"]},
                fee_packet={"terms":{"entry":7+n}, "version":n}, review_at=190+n,
                summary={"unavailable": False, "example": n})


def reference(body):
    def fingerprint(obj):
        encoder = json.JSONEncoder(separators=(",", ":"), sort_keys=True, allow_nan=False)
        return sha256(encoder.encode(obj).encode("ascii")).hexdigest()
    row, = (r for r in body["rows"] if r["i"] == body["selected"])
    return {
        "roles": {"review":"evidence","market":"selection","costs":"costs","pair":"execution"},
        "synthetic":True, "selected":body["selected"], "review_at":body["review_at"],
        "body_ref":fingerprint(body), "rows_ref":fingerprint(body["rows"]),
        "market_ref":fingerprint(row), "costs_ref":fingerprint(body["fee_packet"]),
        "pair_ref":fingerprint(body["handoff"]), "summary_ref":fingerprint(body["summary"]),
    }


class AuditTests(unittest.TestCase):
    def test_separate_construction(self):
        for n in (0, 9):
            body = case(n)
            section = reference(body)
            before = deepcopy((body, section))
            self.assertEqual(example(body), section)
            self.assertIsNone(validate(body, section))
            self.assertEqual(before, (body, section))

    def test_swapped_inputs(self):
        a, b = case(), case(9)
        b["selected"] = 0
        for field in a:
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate(dict(a, **{field:b[field]}), reference(a))

    def test_swapped_digest_fields(self):
        a, b = case(), case(9)
        first, second = reference(a), reference(b)
        for field in ("rows_ref","market_ref","pair_ref","costs_ref","summary_ref","body_ref"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate(a, dict(first, **{field:second[field]}))

    def test_order_is_significant_even_with_unchanged_selection(self):
        body = case()
        earlier = reference(body)
        body["rows"].reverse()
        with self.assertRaises(ValueError):
            validate(body, earlier)

    def test_unchosen_row_is_bound(self):
        body = case()
        section = reference(body)
        body["rows"][0]["pool"] += 1
        with self.assertRaises(ValueError):
            validate(body, section)

    def test_null_cost_packet_is_distinct(self):
        body = case()
        earlier = reference(body)
        body["fee_packet"] = None
        with self.assertRaises(ValueError):
            validate(body, earlier)
        self.assertIsNone(validate(body, reference(body)))

    def test_role_substitution(self):
        body = case()
        for key in reference(body)["roles"]:
            section = reference(body)
            section["roles"][key] = "reviewer"
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(body, section)
        section = reference(body)
        section["roles"]["review"] = section["roles"]["costs"]
        with self.assertRaises(ValueError):
            validate(body, section)

    def test_type_confusion_and_extra_claims(self):
        body = case()
        for change in (dict(selected=True), dict(review_at=190.0), dict(synthetic=1),
                       dict(synthetic=False), dict(approved=True), dict(body_ref=None)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate(body, dict(reference(body), **change))

    def test_missing_or_duplicate_index(self):
        body = case()
        for changed in (dict(rows=[]), dict(rows=[{"i":1},{"i":1}]), dict(rows=[{"i":True}]),
                        dict(selected=True), dict(selected=-1), dict(selected=10), dict(review_at=True)):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                example(dict(body, **changed))

    def test_strict_body_and_section_fields(self):
        body = case()
        for key in body:
            changed = dict(body)
            del changed[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(changed, reference(body))
        for key in reference(body):
            section = reference(body)
            del section[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(body, section)

    def test_no_non_json_aliases(self):
        for value in ((1,), {1:"text"}, float("nan"), -0.0, "\ud800", "e\u0301"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                example(dict(case(), summary=value))

    def test_rehashing_does_not_authenticate_a_reviewer(self):
        body = case()
        body["fee_packet"] = case(7)["fee_packet"]
        # An untrusted party can reproduce every reference. Still no grant.
        synthetic = reference(body)
        self.assertIsNone(validate(body, synthetic))
        self.assertIs(synthetic["synthetic"], True)
        self.assertFalse({"approved","verified_trades","credit","live_authority"} & set(synthetic))


if __name__ == "__main__":
    unittest.main()
