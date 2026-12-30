"""Run with Python 3.12 -B -I -S. Only fixtures in this directory are evaluated."""
from contextlib import contextmanager
from fractions import Fraction
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from gate import fixtures, source


def encode(obj):
    return (json.dumps(obj, separators=(",", ":"), sort_keys=True) + "\n").encode("ascii")


@contextmanager
def invented(mode="compact"):
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        folder = Path(tmp).resolve()
        head, final, claim, visit = fixtures.build(folder, mode)
        with patch.multiple(source, ROOT=folder, FIRST_CLAIM=claim, FIRST_VISIT=visit,
                            _now_ms=lambda: fixtures.AFTER):
            yield folder, head, final


@contextmanager
def replace(path, data):
    before = path.read_bytes()
    try:
        path.write_bytes(data)
        yield source._sha(data)
    finally:
        path.write_bytes(before)


@contextmanager
def last_visit(folder, change):
    # Let an internally changed last observation have consistent external hashes.
    # The underlying parser, chronology and reconstruction must still reject it.
    visit = folder / "Visit-2240.json"
    orig = folder / "Final.json"
    data = source._json(visit.read_bytes())
    change(data)
    with replace(visit, encode(data)) as head:
        obj = source._json(orig.read_bytes())
        obj["head"] = head
        with replace(orig, encode(obj)) as final:
            yield head, final


class Validation(unittest.TestCase):
    def test_original_complete_record_and_import_isolation(self):
        sentinels = {name: object() for name in ("independent", "independent.rules", "model", "run")}
        with invented("complete") as (folder, head, final), patch.dict(sys.modules, sentinels):
            before = {p.name: source._sha(p.read_bytes()) for p in folder.glob("*.json")}
            paths = sys.path[:]
            history = source.load_final(head, final)
            self.assertEqual(paths, sys.path)
            self.assertTrue(all(sys.modules[k] is obj for k, obj in sentinels.items()))
            self.assertEqual(history["source_hashes"], before)
            self.assertEqual(len(before), 26)
            self.assertEqual(before, {p.name: source._sha(p.read_bytes()) for p in folder.glob("*.json")})
            self.assertEqual(history["slots"], source.SLOTS)
            self.assertEqual(len(history["visits"]), 12)
            self.assertIsNone(history["visits"][0]["rows"][19]["price"])
            for s in ("liquid", "core", "broad"):
                summary = history["original"]["summary"][s]
                self.assertEqual(summary["matched"], 55)
                for b in (20, 50):
                    fee = Fraction(-620 * 55 * 2 * b, 10000 + b)
                    self.assertEqual(Fraction(summary["complete_sequence"][f"net{b}"]),
                                     round(fee, 6))

    def test_missing_or_stale_never_bridged(self):
        for mode in ("missing", "stale"):
            with self.subTest(mode=mode), invented(mode) as (_, head, final):
                h = source.load_final(head, final)
                self.assertEqual(len(h["visits"]), 12)
                if mode == "missing":
                    self.assertIsNone(h["visits"][2])
                else:
                    self.assertEqual(h["visits"][1]["status"], "unknown")
                for summary in h["original"]["summary"].values():
                    self.assertEqual(summary["states"], {"unknown": 2, "observed": 9})
                    self.assertIsNone(summary["complete_sequence"]["net20"])

    def test_halt_and_interrupted_claim(self):
        for mode, expected in (("halt", "http_429"), ("interrupted", "claim_without_receipt")):
            with self.subTest(mode=mode), invented(mode) as (_, head, final):
                h = source.load_final(head, final)
                self.assertEqual(h["halted"], expected)
                self.assertEqual(h["original"]["summary"]["core"]["states"], {"unknown": 11})
                self.assertIsNone(h["visits"][-1])

    def test_refuse_before_accessing_observations(self):
        with invented() as (folder, head, final), patch.object(source, "_receipt_names") as listing:
            for a, b in ((None, final), (head, False), (head, final.upper()), ("0"*64, final),
                         (head, "0"*64), (head[:63], final), (head, "Final.json")):
                with self.assertRaises(source.Invalid):
                    source.load_final(a, b)
            path = folder / "Final.json"
            original = source._json(path.read_bytes())
            for field, wrong in (("independent_agreement", 1), ("slots", source.SLOTS[:-1]),
                                 ("schedule", "0"*64)):
                with replace(path, encode(original | {field: wrong})) as forged:
                    with self.assertRaisesRegex(source.Invalid, "original final header"):
                        source.load_final(head, forged)
            with patch.object(source, "_now_ms", return_value=0):
                with self.assertRaisesRegex(source.Invalid, "original still pending"):
                    source.load_final(head, final)
            path.rename(folder / "NotFinal.json")
            with self.assertRaisesRegex(source.Invalid, "original final missing"):
                source.load_final(head, final)
            listing.assert_not_called()

    def test_source_pins_before_loading(self):
        with invented() as (folder, head, final):
            for key in ("Schedule.json", *source.FILES):
                with self.subTest(file=key), replace(folder / key, b"raise SystemExit(42)\n"):
                    with self.assertRaisesRegex(source.Invalid, "schedule pin|method pins"):
                        source.load_final(head, final)
            for name in ("FIRST_CLAIM", "FIRST_VISIT"):
                with patch.object(source, name, "1"*64), self.assertRaisesRegex(source.Invalid, "first receipt"):
                    source.load_final(head, final)

    def test_changed_original_summary_rejected_even_with_updated_pin(self):
        with invented() as (folder, head, _):
            path = folder / "Final.json"
            obj = source._json(path.read_bytes())
            obj["summary"]["broad"]["complete_sequence"]["net20"] = "0.000000"
            with replace(path, encode(obj)) as new_pin:
                with self.assertRaisesRegex(source.Invalid, "original final reconstruction"):
                    source.load_final(head, new_pin)

    def test_unexpected_file_and_broken_chain(self):
        with invented() as (folder, head, final):
            claim = folder / "Claim-0240.json"
            changed = source._json(claim.read_bytes()) | {"previous": "a"*64}
            with replace(claim, encode(changed)), self.assertRaises(source.Invalid):
                source.load_final(head, final)
            (folder / "Visit-2359.json").write_bytes(b"{}\n")
            with self.assertRaisesRegex(source.Invalid, "unexpected local receipt"):
                source.load_final(head, final)

    def test_clock_and_inconsistent_coverage(self):
        with invented() as (folder, head, final):
            data = source._json((folder / "Visit-2240.json").read_bytes())
            with patch.object(source, "_now_ms", return_value=data["finish"]-1):
                with self.assertRaisesRegex(source.Invalid, "visit fields"):
                    source.load_final(head, final)
            for change in (lambda d: d.update(status="complete"),
                           lambda d: d["pages"][0].update(sent=d["begin"]-1),
                           lambda d: d.update(claim="1"*64),
                           lambda d: d["screen"].update(distinct=True),
                           lambda d: d["pages"][0].update(extra="unrecognized"),
                           lambda d: d.update(extra=123)):
                with last_visit(folder, change) as pins, self.assertRaises(source.Invalid):
                    source.load_final(*pins)

    def test_canonical_row_contract(self):
        with invented() as (folder, _, _):
            for field, bad in (("id", "01"), ("id", 1), ("symbol", "lowercase"),
                               ("slug", "UPPERCASE"), ("rank", True), ("rank", 100000001),
                               ("active", 1), ("page", False), ("price", "3.0"),
                               ("price", 3), ("h", "3e-3"), ("w", "NaN"), ("volume", "-0"),
                               ("cap", "1"+"0"*81), ("price", "0."+"0"*80+"1"),
                               ("price", "3"*49), ("extra", None)):
                def change(d):
                    d["rows"][0][field] = bad
                with self.subTest(field=field, bad=bad), last_visit(folder, change) as pins:
                    with self.assertRaises(source.Invalid):
                        source.load_final(*pins)

    def test_reject_noncanonical_and_duplicate_keys(self):
        with invented() as (folder, head, _):
            target = folder / "Final.json"
            data = target.read_bytes()
            for invalid in (data+b"\n", b'{"head":"fake",'+data[1:], b'{"head":NaN}\n'):
                with replace(target, invalid) as altered, self.assertRaises(source.Invalid):
                    source.load_final(head, altered)

    def test_local_change_during_validation(self):
        with invented() as (_, head, final):
            seen = []
            read = source._read
            def changed(root, name):
                b = read(root, name)
                if name == "Visit-0240.json":
                    seen.append(name)
                    if len(seen) == 2:
                        return b + b"\n"
                return b
            with patch.object(source, "_read", changed), self.assertRaisesRegex(source.Invalid, "inputs changed"):
                source.load_final(head, final)
            self.assertEqual(len(seen), 2)


if __name__ == "__main__":
    with patch.object(socket, "getaddrinfo", side_effect=AssertionError("offline")) as dns, \
         patch.object(socket.socket, "connect", side_effect=AssertionError("offline")) as connect:
        result = unittest.main(verbosity=2, exit=False)
        dns.assert_not_called()
        connect.assert_not_called()
        print("Generated records only. No network or published records requested.")
        print("Data provided by [CoinLore](https://www.coinlore.com/)")
        raise SystemExit(0 if result.result.wasSuccessful() else 1)
