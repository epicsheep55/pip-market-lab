from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest


validate = run_path(str(Path(__file__).with_name("order.py")))["validate"]


def event(identifier="a", at=0, kind="buy"):
    return {"id": identifier, "at": at, "kind": kind}


class EventOrder(unittest.TestCase):
    def reject(self, events):
        before = deepcopy(events)
        with self.assertRaises(ValueError):
            validate(events)
        self.assertEqual(events, before)

    def test_empty(self):
        self.assertIsNone(validate([]))

    def test_all_kinds_and_extra_fields(self):
        events = [dict(event(str(i), i, name), extra=[i])
                  for i, name in enumerate(("buy", "sell", "missing", "failed", "refund"))]
        before = deepcopy(events)
        self.assertIsNone(validate(events))
        self.assertEqual(events, before)

    def test_equal_times_preserve_input_order(self):
        events = [event("z", 12, "sell"), event("a", 12), event("b", 12, "refund")]
        before = deepcopy(events)
        self.assertIsNone(validate(events))
        self.assertEqual(events, before)

    def test_valid_id_limits_and_case(self):
        self.assertIsNone(validate([event("-"), event("_"), event("a"), event("A"),
                                    event("aZ0_" * 16, 2**70)]))

    def test_non_list(self):
        for value in (None, {}, (event(),), "", 0, False):
            with self.subTest(value=value):
                self.reject(value)

    def test_non_dictionary(self):
        for value in (None, [], (), "", 0, False):
            with self.subTest(value=value):
                self.reject([event(), value])

    def test_missing_fields(self):
        for key in ("id", "at", "kind"):
            with self.subTest(key=key):
                item = event()
                del item[key]
                self.reject([item])

    def test_bad_ids(self):
        for value in (None, True, 3, [], {}, b"a", "", "a" * 65, "a b", "a.", "a/",
                      "a\n", "a\x00", "\u00e9", "\u212a", "\uff11"):
            with self.subTest(value=value):
                self.reject([event(value)])

    def test_duplicate_same_second(self):
        self.reject([event("same", 3), event("same", 3, "failed")])

    def test_duplicate_nonadjacent(self):
        self.reject([event("a", 1), event("b", 2), event("a", 3, "refund")])

    def test_invalid_seconds(self):
        for value in (None, False, True, -1, 1.0, 0.5, "1", [], {}):
            with self.subTest(value=value):
                self.reject([event(at=value)])

    def test_decreasing_seconds(self):
        self.reject([event("a", 0), event("b", 4), event("c", 3)])

    def test_invalid_kind(self):
        for value in (None, False, 1, [], {}, "", "Buy", "sell ", "cancel"):
            with self.subTest(value=value):
                self.reject([event(kind=value)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
