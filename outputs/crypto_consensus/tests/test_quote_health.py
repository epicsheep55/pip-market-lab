"""Synthetic health reports only. No status files, provider calls or scanner startup."""
import unittest
from unittest.mock import patch

from core import health as reader


NOW = 1_800_000_000
LEGACY = "5/5 USD marks · two-way quote"
SKIP = "Quote skipped after a failed safety check"
DEFER = "Quote deferred · required Sniper chart check failed"
REFUSED = "entry no public Jupiter quote (HTTP 400)"
OK = "Two-way quote checked"


class Memory:
    def __init__(self, name=""):
        self.name = name

    def __truediv__(self, name):
        return Memory(name)

    def exists(self):
        return self.name == "DISARM"


def row(reason, **overrides):
    return dict(source="live", cycle=8, at=NOW-10, quote_status=reason,
                quote_coverage=reason == OK, reference_only=True, amount=.50) | overrides


def sample(scans, skipped, failed, complete, expiry=0):
    for item in scans:
        if item.get("quote_coverage") is True:
            item.update(quote_at=expiry-60, exit_quote_at=min(expiry-58, item["at"]))
    workers = {name: dict(pid=i, last_pid=i, state="ready", last_vote="NO", ballots=1,
                          last_source="live", last_at=NOW-10, heartbeat=NOW, started_at=NOW-500)
               for i, name in enumerate(reader.AGENTS, 10)}
    monitor = dict(cycle=8, at=NOW-1, skipped=skipped, requested=failed+complete, failed=failed,
                   complete=complete, fresh_until=expiry)
    return dict(pid=3, run_id="test", cycle=8, at=NOW-1, phase="watching", paper=False, mode="live",
                interval=30, workers=workers, scans=scans, sources={"Jupiter": LEGACY},
                feed_outages=0, risk_outage=False, fault_streak=0, quote_monitor=monitor)


class QuoteHealth(unittest.TestCase):
    def report(self, status):
        records = {
            "status.json": status,
            "supervisor.json": dict(pid=2, guardian_pid=1, guardian_id="g", worker_pid=3,
                                    state="running", at=NOW, run_id="test"),
            "guardian.json": dict(pid=1, supervisor_pid=2, guardian_id="g", state="running", at=NOW),
        }
        with patch.object(reader, "read", lambda path: records[path.name]):
            return reader.health(Memory(), NOW)

    def expect(self, status, state, recent=False):
        out = self.report(status)
        self.assertEqual(out["jupiter_quote_state"], state)
        self.assertIs(out["jupiter_recent_quotes"], recent)
        return out

    def test_no_success_when_skipped_deferred_or_failed(self):
        for scans, skipped, failed, state in [
            ([row(SKIP)], 1, 0, "safety_skipped"),
            ([row(SKIP), row(DEFER)], 2, 0, "skipped"),
            ([row(DEFER), row(REFUSED)], 1, 1, "failed"),
            ([row("exit quote timed out")], 0, 1, "failed"),
            ([row("invalid screening amount")], 0, 1, "failed"),
            ([row("Impact 1.25% exceeds the 1% cap on entry · exit quote skipped")], 0, 1, "failed"),
        ]:
            with self.subTest(state=state, failed=failed):
                report = self.expect(sample(scans, skipped, failed, 0), state)
                self.assertTrue(report["healthy"])
        empty = sample([], 0, 0, 0)
        empty["feed_outages"] = 1
        self.assertFalse(self.expect(empty, "no_candidates")["recent_market_batch"])

    def test_pair_deadline_includes_equality_and_preserves_fractions(self):
        for deadline, state in [(NOW-5, "expired"), (NOW-.125, "expired"),
                                (NOW, "recent"), (NOW+1, "recent")]:
            with self.subTest(deadline=deadline):
                self.expect(sample([row(OK)], 0, 0, 1, deadline), state, state=="recent")

    def test_review_age_and_latest_failure_cannot_renew_a_pair(self):
        data = sample([row(OK), row(REFUSED, at=NOW-2)], 0, 1, 1, NOW-5)
        data.update(phase="scanning", reserved_cycle=9, progress_at=NOW)
        self.expect(data, "expired")
        data["quote_monitor"]["fresh_until"] = NOW+5
        data["scans"][0].update(quote_at=NOW-55, exit_quote_at=NOW-53)
        self.expect(data, "recent", True)
        self.expect(sample([row(REFUSED, cycle=9)], 0, 1, 0) |
                    {"cycle":9, "quote_monitor":dict(data["quote_monitor"])}, "invalid")

    def test_risk_outage_and_provider_marks_are_separate(self):
        data = sample([row(OK, vetoes=["risk"], approved=False)], 0, 0, 1, NOW+5)
        data.update(risk_outage=True, sources={"Jupiter":"0/5 USD marks"})
        report = self.expect(data, "recent", True)
        self.assertEqual(report["workers_with_recent_ballots"], 12)
        self.assertFalse(report["jupiter_recent_prices"])
        self.assertFalse(report["recent_market_batch"])
        self.assertFalse(report["healthy"])

    def test_untrusted_monitor_never_rescued_by_summary(self):
        data = sample([row(OK)], 0, 0, 1, NOW+5)
        for wrong in (None, {}, [], True, *[dict(data["quote_monitor"], **bad) for bad in (
                {"at":NOW-1.25}, {"cycle":7}, {"complete":True}, {"requested":2},
                {"fresh_until":NOW+1000}, {"fresh_until":float("nan")})]):
            with self.subTest(monitor=wrong):
                self.expect(data | {"quote_monitor":wrong}, "invalid")

    def test_actual_leg_clocks_must_support_the_claim(self):
        for changed in ({"quote_at":None}, {"exit_quote_at":None},
                        {"quote_at":NOW-56}, {"exit_quote_at":NOW-56},
                        {"exit_quote_at":NOW-42}, {"exit_quote_at":NOW}):
            data = sample([row(OK)], 0, 0, 1, NOW+5)
            data["scans"][0].update(changed)
            self.expect(data, "invalid")
        data = sample([row(OK), row(OK)], 0, 0, 2, NOW+5)
        data["scans"][1].update(quote_at=NOW-64, exit_quote_at=NOW-63)
        out = self.expect(data, "recent", True)
        for key in ("quote_at", "exit_quote_at", "fresh_until", "quote_monitor", "scans"):
            self.assertNotIn(key, out)

    def test_current_status_and_run_required(self):
        data = sample([row(OK)], 0, 0, 1, NOW+5)
        self.expect(data | {"at":NOW-136}, "stale")
        self.expect(data | {"at":NOW+1}, "invalid")
        for mismatch in ({"run_id":"unrelated"}, {"paper":True}, {"mode":"mock"}):
            self.expect(data | mismatch, "pending")

    def test_price_marks_and_legacy_fixture(self):
        data = sample([dict(source="live", cycle=8, at=NOW-1)], 0, 0, 0)
        del data["quote_monitor"]
        self.expect(data, "legacy_recent", True)
        for label in ("1/5 USD marks", "10/10 USD marks"):
            result = self.expect(data | {"sources":{"Jupiter":label}}, "legacy_unverified")
            self.assertTrue(result["jupiter_recent_prices"])
        for label in ("no two-way quote", "0/3 USD marks", "no USD marks", "2/1 USD marks",
                      "3/0 USD marks", "01/5 USD marks", "3/5 USD marks · no two-way quote",
                      {"error":"no USD marks"}, None, ["5/5 USD marks"]):
            result = self.expect(data | {"sources":{"Jupiter":label}}, "legacy_unverified")
            self.assertFalse(result["jupiter_recent_prices"])
        self.expect(data | {"scans":[row(REFUSED)]}, "legacy_unverified")
        self.expect(data | {"scans":[row(OK)]}, "legacy_unverified")
        self.expect(data | {"scans":[dict(source="mock", cycle=8, at=NOW-2)]}, "legacy_unverified")
        self.expect(data | {"scans":[dict(source="live", cycle=7, at=NOW-2)]}, "legacy_unverified")
        self.expect(data | {"scans":[dict(source="live", cycle=8, at=NOW-61)]}, "legacy_unverified")
        self.expect(data | {"quote_monitor":None}, "invalid")


if __name__ == "__main__":
    unittest.main()
