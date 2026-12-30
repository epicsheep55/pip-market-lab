"""Read-only PIP-424 boundary and signed-cash challenges."""
from fractions import Fraction as F
from pathlib import Path
from runpy import run_path
import unittest


M = run_path(str(Path(__file__).with_name("module.py")))
B, C, D = M["B"], M["C"], M["D"]
leaders, retained, report = (M[s] for s in ("prior_leaders", "retained", "report"))


def row(day, symbol, credit, exit_time=None):
    return dict(decision=day+"T00:00Z", entry=day+"T01:00Z", exit=exit_time or day+"T12:00Z",
                symbol=symbol, units="1", debit="0.50", credit=credit, cap="0.62",
                net=M["dollars"](F(credit)-F("0.50")))


class Synthetic(unittest.TestCase):
    def test_boundary_sale_only_trains_next_block(self):
        rows = [row("2025-11-01", "X", ".55"), row("2025-11-30", "Y", ".9", B),
                row("2025-12-02", "X", ".6")]
        self.assertEqual(leaders(rows), {B: "X", C: "Y", D: ""})
        rows[1]["credit"] = ".4"
        self.assertEqual(leaders(rows), {B: "X", C: "X", D: ""})

    def test_original_outcomes_include_skipped_sales(self):
        rows = [row("2025-11-01", "X", ".6"), row("2025-12-02", "X", ".8"),
                row("2025-12-03", "Y", ".6"), row("2026-04-01", "X", ".55"),
                row("2026-04-02", "Y", ".56"), row("2026-08-01", "Y", ".7")]
        blocked = leaders(rows)
        self.assertEqual(blocked, {B: "X", C: "X", D: "Y"})
        kept = retained(rows, blocked)
        self.assertEqual(kept, [rows[0], rows[2], rows[4]])
        self.assertTrue(all(x is y for x,y in zip(kept, rows[::2])))

    def test_signed_tie_and_no_positive(self):
        rows = [row("2025-10-01", "Z", ".8"), row("2025-10-02", "Z", ".3"),
                row("2025-10-03", "A", ".6"), row("2025-12-02", "Z", ".5"),
                row("2025-12-03", "B", ".49")]
        self.assertEqual(leaders(rows), {B: "A", C: "", D: ""})
        self.assertEqual(retained(rows, leaders(rows)), rows)

    def test_honor_earlier_commitment_and_skipped_crossing(self):
        earlier = row("2025-11-30", "X", ".65", "2025-12-01T01:00Z")
        earlier.update(decision="2025-11-30T23:00Z", entry=B)
        skip = row("2026-03-31", "X", ".8", C)
        rows = [row("2025-10-01", "X", ".6"), earlier, skip]
        M["verify_original"](rows, 1)
        self.assertEqual(retained(rows, {B:"X", C:"Y", D:""}), rows[:2])

    def test_inherited_winner_and_total_recomputed_once(self):
        rows = [row("2025-10-01", "X", ".6"), row("2025-11-30", "X", ".75", B),
                row("2025-12-02", "Y", ".6"), row("2026-03-31", "Z", ".7", C),
                row("2026-08-02", "Z", ".47")]
        path = report(rows, "fixture", False)
        self.assertEqual(F(path["B"]["end_cash"]), F("8.45"))
        self.assertEqual(F(path["B"]["eligible_less"]), 0)
        self.assertEqual(F(path["C"]["eligible_net"]), F(".2"))
        self.assertEqual(F(path["T"]["end_cash"]), F("8.62"))
        self.assertEqual(F(path["T"]["net"]), F(".52"))
        self.assertEqual(F(path["T"]["less_sale"]), F(".27"))
        self.assertEqual(F(path["T"]["eligible_less"]), F(".07"))
        self.assertEqual(F(path["D"]["less_sale"]), F("-.03"))

    def test_earliest_sale_tie_and_empty(self):
        a, b = row("2026-01-01", "Y", ".6"), row("2026-01-02", "X", ".60")
        self.assertIs(M["best"]([b, a]), a)
        self.assertIsNone(M["best"]([row("2026-01-03", "A", ".5")]))
        self.assertEqual(F(report([], "empty", False)["T"]["end_cash"]), 8)

    def test_first_cap_failure_or_unavailable_cash(self):
        rows = [row(f"2026-01-0{i}", "X", "0") for i in range(1, 7)]
        with self.assertRaisesRegex(ValueError, "unsupported cap.*2026-01-05"):
            report(rows, "changed", False)
        rows[0]["debit"] = ".620000000001"
        with self.assertRaisesRegex(ValueError, "unsupported cap.*2026-01-01"):
            report(rows, "excess", False)


class Archive(unittest.TestCase):
    def test_cumulative_balances_all_paths(self):
        cases = M["analyze"]()
        self.assertEqual(len(cases), 52)
        for pair in cases.values():
            for p in pair.values():
                self.assertEqual(p["T"]["end_cash"], p["D"]["end_cash"])
                for field in ("sales", "net", "eligible_net"):
                    self.assertEqual(F(p["T"][field]), sum(F(p[k][field]) for k in "BCD"))
                for before, later in (("B","C"), ("C","D")):
                    self.assertEqual(F(p[before]["end_cash"])+F(p[later]["net"]), F(p[later]["end_cash"]))
            self.assertEqual(*(F(p["T"]["end_cash"])-F(p["T"]["net"]) for p in pair.values()))


if __name__ == "__main__":
    unittest.main()
