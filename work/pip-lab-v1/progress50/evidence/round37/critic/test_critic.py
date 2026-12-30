"""One-use research boundary. All future proposals and identifiers are invented."""
from copy import deepcopy
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from admission import status, rehearse, Rehearsal

FIELDS = ("rule", "profile", "source", "review")


def ref(label):
    return sha256(("fiction-" + label).encode("ascii")).hexdigest()


def slot(label="A", start="2099-02-01T00:00:00Z", end="2099-02-05T00:00:00Z",
         frozen="2099-01-01T00:00:00Z"):
    return dict({key: ref(label + key) for key in FIELDS}, frozen=frozen, start=start, end=end)


def after_restart(folder, head, proposed):
    # No module cache or parent session memory survives this interpreter boundary.
    program = """
import json
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
from book import reserve
head, proposed = json.load(sys.stdin)
result = reserve(Path(sys.argv[2]), head, proposed)
print(json.dumps(result, allow_nan=False))
"""
    run = subprocess.run([sys.executable, "-B", "-I", "-S", "-c", program, str(ROOT), str(folder)],
                         input=json.dumps([head, proposed]), text=True, capture_output=True, timeout=30,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if run.returncode:
        raise AssertionError(run.stderr[-1000:])
    return json.loads(run.stdout)


class OneUseCritic(unittest.TestCase):
    def setUp(self):
        self.before = deepcopy(status())
        self.assertIs(self.before["eligible"], False)
        self.assertIs(self.before["live_authority"], False)
        for k in ("fresh_trades", "retained_slots"):
            self.assertIs(type(self.before[k]), int)
            self.assertEqual(self.before[k], 0)

    def tearDown(self):
        self.assertEqual(status(), self.before)

    def checked(self, request, prior, expected):
        original = deepcopy((request, prior))
        out = rehearse(request, prior)
        self.assertEqual((request, prior), original)
        self.assertIs(out["synthetic"], True)
        self.assertIs(out["live_authority"], False)
        self.assertIs(type(out["fresh_trades"]), int)
        self.assertEqual(out["fresh_trades"], 0)
        self.assertIs(out["available"], expected)
        self.assertIs(type(out["reason"]), str)
        self.assertTrue(out["reason"].strip())
        self.assertIs(type(out["next_prior"]), list)
        self.assertEqual(out["next_prior"], prior + ([request] if expected else []))
        return out

    def test_status_is_not_a_reservation_api(self):
        first = self.checked(slot(), [], True)
        for args, kwargs in [((slot(),), {}), ((first,), {}), ((first["next_prior"],), {}),
                             ((), {"prior": []}), ((), {"spec": slot()}), ((), {"eligible": None})]:
            with self.subTest(keys=list(kwargs), arity=len(args)), self.assertRaises((TypeError, ValueError)):
                status(*args, **kwargs)
        changed = status()
        changed.clear()
        first["next_prior"].clear()
        self.assertEqual(status(), self.before)

    def test_original_history(self):
        for start, end in (("2025-08-01T00:00:00Z", "2026-12-27T23:00:00Z"),
                           ("2026-08-01T00:00:00Z", "2026-12-27T23:00:00Z"),
                           ("2026-08-01T00:00:00Z", "2026-08-01T00:00:01Z"),
                           ("2026-12-27T22:59:59Z", "2099-02-05T00:00:00Z")):
            with self.subTest(start=start, end=end):
                self.checked(slot("historical", start, end, "2025-01-01T00:00:00Z"), [], False)

    def test_prior_omission_is_not_detectable(self):
        # Stateless availability is conditional on a complete history. This is
        # a limitation of the rehearsal, never a claim of a persisted reservation.
        proposed = slot("conditional")
        first = self.checked(proposed, [], True)
        original = deepcopy(first["next_prior"])
        self.checked(proposed, original, False)
        restarted = self.checked(proposed, [], True)
        self.assertEqual(first, restarted)
        self.assertEqual(status()["retained_slots"], 0)

    def test_one_use_session(self):
        session = Rehearsal()
        request = slot("original")
        saved = deepcopy(request)
        first = session.reserve(request)
        self.assertIs(first["available"], True)
        self.assertEqual(first["next_prior"], [saved])
        # Both the caller's original and returned views can be edited locally.
        # Neither may alter which slot this session already used.
        request.clear()
        first["next_prior"][0].clear()
        first["next_prior"].clear()
        adjacent = dict(saved, start=saved["end"], end="2099-02-06T00:00:00Z")
        for proposal in (saved, slot("renamed"), adjacent):
            denied = session.reserve(proposal)
            self.assertFalse(denied["available"])
            self.assertEqual(denied["next_prior"], [saved])
            denied["next_prior"].clear()
        with self.assertRaises((TypeError, ValueError)):
            session.reserve(saved, prior=[])
        with self.assertRaises(ValueError):
            session.reserve(dict(adjacent, review=None))
        fresh = dict(adjacent, review=ref("adjacent-review"))
        accepted = session.reserve(fresh)
        self.assertTrue(accepted["available"])
        self.assertEqual(accepted["next_prior"], [saved, fresh])
        self.assertFalse(session.reserve(saved)["available"])
        self.assertFalse(session.reserve(fresh)["available"])
        # Separate sessions have no shared retained state. Do not infer a global lock.
        new_session = Rehearsal().reserve(saved)
        self.assertTrue(new_session["available"])
        for result in (first, denied, accepted, new_session):
            self.assertIs(result["synthetic"], True)
            self.assertIs(result["live_authority"], False)
            self.assertEqual(result["fresh_trades"], 0)

    def test_persistent_replay_after_restart(self):
        from book import begin, reserve
        with tempfile.TemporaryDirectory(dir=ROOT, prefix="trial_") as location:
            folder = Path(location)
            original = slot("persist")
            initial = begin(folder)
            written = reserve(folder, initial, original)
            self.assertTrue(written["available"])
            self.assertNotEqual(written["head"], initial)
            head = written["head"]
            shifted = slot("new-label", "2099-02-04T23:59:59Z", "2099-02-07T00:00:00Z",
                           "2099-02-02T00:00:00Z")
            adjacent = slot("new-date", original["end"], "2099-02-06T00:00:00Z")
            for proposal in (original, shifted, dict(adjacent, review=original["review"])):
                refused = after_restart(folder, head, proposal)
                self.assertIs(refused["available"], False)
                self.assertIs(refused["synthetic"], True)
                self.assertIs(refused["live_authority"], False)
                self.assertEqual(refused["fresh_trades"], 0)
                self.assertEqual(refused["next_prior"], [original])
                head = refused["head"]
            allowed = after_restart(folder, head, adjacent)
            self.assertIs(allowed["available"], True)
            self.assertEqual(allowed["next_prior"], [original, adjacent])
            self.assertFalse(reserve(folder, allowed["head"], adjacent)["available"])

    def test_persistent_reinitialization_and_stale_anchor(self):
        from book import begin, reserve
        with tempfile.TemporaryDirectory(dir=ROOT, prefix="trial_") as location:
            folder = Path(location)
            empty = begin(folder)
            with self.assertRaises(ValueError):
                begin(folder)
            first = slot("first")
            second = slot("second", first["end"], "2099-02-10T00:00:00Z")
            third = slot("third", second["end"], "2099-02-11T00:00:00Z")
            saved = reserve(folder, empty, first)
            with self.assertRaises(ValueError):
                begin(folder)
            with self.assertRaises(ValueError):
                reserve(folder, empty, second)
            advanced = after_restart(folder, saved["head"], second)
            self.assertTrue(advanced["available"])
            with self.assertRaises(ValueError):
                reserve(folder, saved["head"], third)
            latest = reserve(folder, advanced["head"], third)
            self.assertTrue(latest["available"])
            self.assertEqual(latest["next_prior"], [first, second, third])
            self.assertIs(latest["synthetic"], True)
            self.assertFalse(latest["live_authority"])
            self.assertEqual(latest["fresh_trades"], 0)

    def test_temporal_conflicts_survive_all_new_names(self):
        base = slot()
        prior = self.checked(base, [], True)["next_prior"]
        for label, start, end in (
            ("same", base["start"], base["end"]),
            ("inside", "2099-02-03T00:00:00Z", "2099-02-04T00:00:00Z"),
            ("encloses", "2099-01-31T00:00:00Z", "2099-02-06T00:00:00Z"),
            ("left_one_second", "2099-01-31T23:59:59Z", "2099-02-01T00:00:01Z"),
            ("right_one_second", "2099-02-04T23:59:59Z", "2099-02-07T00:00:00Z"),
        ):
            with self.subTest(interval=label):
                replacement = slot("all-new-" + label, start, end, "2099-01-21T08:15:39Z")
                self.assertTrue({base[k] for k in FIELDS}.isdisjoint(replacement[k] for k in FIELDS))
                self.checked(replacement, prior, False)

    def test_retries_and_clock_shift(self):
        old = slot()
        held = self.checked(old, [], True)["next_prior"]
        self.checked(deepcopy(old), held, False)
        for renamed in ({"review": ref("new review")}, {"source": ref("new market")},
                        {"profile": ref("renamed profile")}, {"rule": ref("modified rule")},
                        {"frozen": "2099-01-31T23:59:59Z"},
                        {"review": ref("other review"), "frozen": "2099-01-31T23:59:59Z"}):
            with self.subTest(keys=tuple(renamed)):
                self.checked(dict(old, **renamed), held, False)
        later = slot("B", "2099-02-05T00:00:00Z", "2099-02-07T00:00:00Z")
        self.checked(dict(later, review=old["review"]), held, False)

    def test_adjacent_half_open_windows_and_reuse(self):
        middle = slot()
        prior = self.checked(middle, [], True)["next_prior"]
        left = dict(middle, start="2099-01-31T23:59:59Z", end=middle["start"], review=ref("left"))
        right = dict(middle, start=middle["end"], end="2099-02-05T00:00:01Z", review=ref("right"))
        self.checked(left, prior, True)
        result = self.checked(right, prior, True)
        used = result["next_prior"]
        self.checked(right, used, False)
        self.checked(left, used, True)
        # A change to a returned list must never rewrite the caller's earlier ledger.
        used[0]["review"] = ref("local-only")
        used[1].clear()
        self.assertEqual(prior, [middle])
        self.assertEqual(right["review"], ref("right"))

    def test_malformed_prior_is_not_erased(self):
        base = slot()
        right = slot("B","2099-02-05T00:00:00Z","2099-02-07T00:00:00Z")
        later = slot("C","2099-03-01T00:00:00Z","2099-03-02T00:00:00Z")
        previous = [None, {}, (), "unused", [None], [{}], [dict(base, expired=True)],
                    [dict(base, rule="")], [dict(base, frozen=base["start"])],
                    [base, base], [base, slot("different")],
                    [base, dict(right, start="2099-02-04T23:59:59Z")],
                    [base, dict(right, review=base["review"])]]
        for i, malformed in enumerate(previous):
            preserved = deepcopy(malformed)
            with self.subTest(case=i), self.assertRaises(ValueError):
                rehearse(later, malformed)
            self.assertEqual(malformed, preserved)

    def test_minimum_freeze_time(self):
        boundary = slot("floor", "2026-12-29T23:53:00Z", "2026-12-29T23:53:01Z",
                        "2026-12-29T23:25:00Z")
        self.checked(boundary, [], True)
        self.checked(dict(boundary, frozen="2026-12-29T23:24:59Z"), [], False)
        self.checked(dict(boundary, start="2026-12-29T23:52:59Z"), [], False)

    def test_canonical_calendar(self):
        request = slot()
        for field in ("frozen", "start", "end"):
            stamp = request[field]
            for bad in (None, True, 0, "", " ", stamp + " ", stamp[:-1], stamp[:-1] + "+00:00",
                        stamp[:-1] + ".0Z", stamp[:-1] + "z", stamp.replace("T", " "),
                        stamp.replace("00Z", "60Z"), "2099-02-29T12:00:00Z",
                        "2100-02-29T12:00:00Z", "2099-01-01T24:00:00Z"):
                with self.subTest(field=field, bad=bad), self.assertRaises(ValueError):
                    rehearse(dict(request, **{field:bad}), [])
        for changes in ({"frozen": request["start"]}, {"frozen": request["end"]},
                        {"start": request["end"]}, {"end": request["frozen"]}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                rehearse(dict(request, **changes), [])

    def test_fingerprint_and_field_aliases(self):
        request = slot()
        for field in FIELDS:
            for bad in (None, 42, [], "x"*64, "0"*63, "0"*65, request[field].upper(), " " + request[field]):
                with self.subTest(field=field, bad=bad), self.assertRaises(ValueError):
                    rehearse(dict(request, **{field:bad}), [])
        for one, other in combinations(FIELDS, 2):
            with self.subTest(one=one, other=other), self.assertRaises(ValueError):
                rehearse(dict(request, **{other:request[one]}), [])
        for key in request:
            with self.subTest(missing=key), self.assertRaises(ValueError):
                rehearse({k:v for k,v in request.items() if k != key}, [])
        for key in ("reviewed_at", "exchange", "as_of", "observed", "clock_shift", "expired",
                    "retry", "verified", "eligible", "fresh_trades", "live_authority"):
            with self.subTest(unrecognized=key), self.assertRaises(ValueError):
                rehearse(dict(request, **{key:None}), [])


if __name__ == "__main__":
    unittest.main()
