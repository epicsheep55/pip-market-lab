"""Offline synthetic receipts and rejection tests. No collector, ledger or market imports."""
from __future__ import annotations
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reader as r
import arithmetic as m

START = int(datetime.fromisoformat("2026-12-29T00:15:00+00:00").timestamp()*1000)
FINISH = int(datetime(2026, 12, 30, tzinfo=timezone.utc).timestamp()*1000)
FIXED = ("JUP", "RAY", "PYTH", "WSOL")
OPEN_VALUES = {"JUP": 610_000, "RAY": 608_000, "PYTH": 609_000, "WSOL": 640_000}
LATER_VALUES = {"JUP": 627_200, "RAY": 624_000, "PYTH": 626_000, "WSOL": 640_000}


def code(s):
    return sha256(s.encode("ascii")).hexdigest()


def represent(o):
    return (json.dumps(o, sort_keys=True, separators=(",", ":"))+"\n").encode()


def write(path, obj):
    raw = represent(obj)
    path.write_bytes(raw)
    return sha256(raw).hexdigest()


def offers(i):
    # A separately expanded fixture, independent of reader.agenda and its index logic.
    ordered = (FIXED * 2)[i % 4:i % 4+4]
    due = [] if i == 0 else [1] if i <= 2 else [1, 3, 20] if i == 21 else [1, 3]
    for a in ordered:
        for offset in due:
            yield a, offset, "minimum"
            yield a, offset, "expected"
    if i != 21:
        for a in ordered:
            yield a, 0, "buy"
            yield a, 0, "minimum"
            yield a, 0, "expected"


def fixture(root, *, missing=(), refuse=None, errors=None, amounts=None, stalls=None,
            late=None, first=None, change=None, length=22):
    directory = root / "router_clock"
    directory.mkdir()
    (root / "direct_hour").mkdir()
    files = {}
    for fn in ("Plan.md", "Measures.md", "contract.py", "visit.py", "ledger.py", "test_contract.py",
               "prices.py"):
        raw = "synthetic fixture " + fn
        f = (root/"direct_hour" if fn == "prices.py" else directory)/fn
        f.write_bytes(raw.encode("ascii"))
        files[fn] = code(raw)
    files["identifiers"] = "4645a5fef55cf1b390c4f6b3ca3086a0546e040f6983146e4e405bd74a67e890"
    seal = write(directory/"Seal.json", dict(inputs=files, time=START-600_000))
    records, pins = [], []
    stopped = False
    for i in range(length):
        if i in missing or stopped:
            records.append(None)
            pins.append("missing")
            continue
        slot = START + 3_600_000*i
        start = slot + (first or {}).get(i, 2000)
        token = write(directory/f"Start-{i:02d}.json", dict(index=i, at=start-1, pin=seal, prior=pins))
        quotes = {}
        sent = start
        for asset, hour, mode in offers(i):
            key = f"{asset}.{hour}.{mode}"
            tag = (i, key)
            if mode == "buy":
                qty = 620_000
            else:
                buying = quotes if not hour else ((records[i-hour] or {}).get("quotes", {}))
                qty = buying.get(asset+".0.buy", {}).get(mode)
            if qty is None:
                quotes[key] = dict(status="absent_lot")
                continue
            if stopped:
                quotes[key] = dict(status="denied_stop")
                continue
            sent += (stalls or {}).get(tag, 0)
            if sent > slot + 231_000:
                quotes[key] = dict(status="visit_end")
                continue
            if mode != "buy" and not hour and sent-quotes[asset+".0.buy"]["got"] > 45_000:
                quotes[key] = dict(status="bad_lag", attempted=sent)
                continue
            got = sent + 200
            error = (errors or {}).get(tag)
            if tag == refuse:
                error, stopped = "denied", True
            elif tag == late:
                error, got = "timeout", slot+240_000
            q = dict(status=error or "ok", qty=qty, sent=sent, got=got)
            if not error:
                if mode == "buy":
                    gross = 1_000_000 + 15_000*FIXED.index(asset) + i*80
                else:
                    low = (OPEN_VALUES if hour == 0 else LATER_VALUES)[asset]
                    low += 5000 if mode == "expected" else 0
                    low = (amounts or {}).get(tag, low)
                    gross = (low*10000+9924)//9925
                path = [code(asset)]
                if asset == "PYTH" and hour == 1:
                    path = [code("PYTH-WSOL"), code("WSOL")]
                q.update(expected=gross, minimum=gross*9925//10000,
                         server=(sent//1000)*1000, path=path)
            quotes[key] = q
            sent = max(sent+1500, got)
        marks = {n: quotes.get(n+".0.minimum", {}).get("minimum") for n in FIXED[:3]}
        choice = max(sorted(marks), key=marks.get) if all(marks.values()) else None
        obj = dict(index=i, start=start, end=sent, marker=token, quotes=quotes, halted=stopped,
                   selection=choice)
        if change:
            change(i, obj)
        pins.append(write(directory/f"Visit-{i:02d}.json", obj))
        records.append(obj)
    return directory, seal, pins


class Proof(unittest.TestCase):
    def data(self, **kwargs):
        with tempfile.TemporaryDirectory(dir=HERE) as folder:
            return r.read_report(*fixture(Path(folder), **kwargs), FINISH)

    def primary(self, report):
        return report["results"]["comparisons"]["one_hour.minimum.minimum"]

    def reject_quote(self, manipulation, key="JUP.0.minimum"):
        def mutate(i, obj):
            manipulation(obj["quotes"][key])
        with self.assertRaises(r.Refused):
            self.data(length=1, change=mutate)

    def test_full_day(self):
        out = self.data()
        info, result = out["coverage"], out["results"]
        self.assertEqual((info["agenda"], info["sent"], info["status"]), (580, 580, {"ok": 580}))
        self.assertEqual([v["sent"] for v in info["visits"]], [12,20,20]+[28]*18+[24])
        self.assertEqual(info["conflicting_pool_pairs"], 0)
        self.assertEqual(len(result["observations"]), 328)
        self.assertEqual(len(result["comparisons"]), 12)
        self.assertEqual(result["primary"], dict(
            eligible=20, matched=20, complete=True, passes=True, fragile=False,
            cash_sum=20_000, excess_sum_thirds=88_000,
            without_best_cash=19_000, without_best_excess_thirds=83_600,
            selected_vs_cash_pairs=20, full_funded_end=8_020_000))
        self.assertEqual(self.primary(out)["vs_uniform"]["strongest"], 1)
        self.assertEqual(self.primary(out)["vs_uniform"]["first_half"]["sum"], 44_000)
        self.assertEqual(self.primary(out)["costs"]["standard"]["hold"]["JUP"]["selection_less_hold"],
                         19_000)
        self.assertEqual(self.primary(out)["vs_wsol"]["sum"], -12_800*20)
        self.assertEqual(self.primary(out)["costs"]["high"]["common_cash"]["sum"], -5200*20)
        self.assertEqual(self.primary(out)["costs"]["base"]["common_cash"]["sum"], 6580*20)
        self.assertEqual(self.primary(out)["costs"]["failure"]["common_cash"]["sum"], -2100*20)
        self.assertEqual(result["coverage"]["1.candidates.minimum"]["planned"], 63)
        self.assertEqual(result["coverage"]["3.candidates.expected"]["planned"], 57)
        self.assertEqual(result["coverage"]["20.candidates.minimum"]["planned"], 3)
        self.assertEqual(result["coverage"]["1.WSOL.expected"]["planned"], 21)
        self.assertEqual(result["coverage"]["3.WSOL.minimum"]["planned"], 19)
        self.assertEqual(result["coverage"]["1.PYTH.minimum"]["pool_comparison"]["buy_later"],
                         {"to_bridge": 21})
        self.assertEqual(result["comparisons"]["three_hour.minimum.minimum"]["paired"], 18)
        nonoverlap = result["comparisons"]["disjoint_three.expected.expected"]
        self.assertEqual(nonoverlap["vs_uniform"]["indices"], [1, 4, 7, 10, 13, 16])
        self.assertNotIn("paths", result["comparisons"]["three_hour.minimum.minimum"]["costs"]["standard"])

    def test_partial_prefix(self):
        out = self.data(length=2)
        self.assertFalse(out["complete_calendar"])
        self.assertEqual(out["coverage"]["sent"], 32)
        self.assertEqual(out["coverage"]["status"]["visit_outside_prefix"], 548)
        self.assertIsNone(out["results"]["primary"]["passes"])
        self.assertIsNone(out["results"]["primary"]["cash_sum"])
        self.assertEqual(out["results"]["coverage"]["1.candidates.minimum"]["cases"]["paired"], 3)

    def test_missed_visit_cannot_carry_choice(self):
        out = self.data(missing={4})
        self.assertEqual(self.primary(out)["paired"], 17)
        self.assertIsNone(self.primary(out)["decisions"][4]["choice"])
        self.assertEqual(self.primary(out)["decisions"][4]["outcome"], "previous_missing")
        self.assertIsNone(out["results"]["primary"]["passes"])
        self.assertEqual(out["coverage"]["status"]["visit_missing"], 28)
        self.assertEqual(out["coverage"]["status"]["absent_lot"], 16)
        self.assertIsNone(out["results"]["primary"]["full_funded_end"])
        self.assertIsNone(self.primary(out)["costs"]["standard"]["hold"]["JUP"]["selection_less_hold"])

    def test_missing_peer_does_not_erase_selected_cash(self):
        out = self.data(errors={(5, "PYTH.1.minimum"): "clock"})
        self.assertEqual((self.primary(out)["paired"], self.primary(out)["selected_pairs"]), (19, 20))
        self.assertEqual(out["results"]["primary"]["full_funded_end"], 8_020_000)
        self.assertIsNone(out["results"]["primary"]["passes"])
        self.assertEqual(out["results"]["comparisons"]["one_hour.expected.expected"]["paired"], 20)
        self.assertEqual(self.primary(out)["vs_uniform"]["first_half"]["n"], 9)
        self.assertEqual(self.primary(out)["vs_uniform"]["second_half"]["n"], 10)

    def test_unpriced_selected_no_substitute(self):
        out = self.data(errors={(5, "JUP.1.minimum"): "no_offer"})
        self.assertEqual(self.primary(out)["selected_pairs"], 19)
        self.assertEqual(self.primary(out)["decisions"][3]["choice"], "JUP")
        self.assertEqual(self.primary(out)["decisions"][3]["outcome"], "selected_immediate_only")
        self.assertIsNone(out["results"]["primary"]["full_funded_end"])

    def test_delayed_only_is_separate(self):
        out = self.data(errors={(4,"JUP.0.minimum"): "impact"})
        self.assertEqual(self.primary(out)["paired"], 18)
        self.assertEqual(self.primary(out)["decisions"][4]["outcome"], "no_ranking")
        detail = out["results"]["coverage"]["1.JUP.minimum"]
        self.assertEqual(detail["cases"]["delayed_only"], 1)
        self.assertEqual(detail["outcomes"]["minimum"]["delayed_only_gross"]["sum"], 627_200)
        self.assertEqual(detail["outcomes"]["minimum"]["paired"]["standard"]["later"]["count"], 20)

    def test_buy_absent_no_orders(self):
        out = self.data(errors={(1,"RAY.0.buy"): "asset"})
        self.assertEqual(out["coverage"]["sent"], 572)
        self.assertEqual(out["coverage"]["status"]["absent_lot"], 8)
        self.assertEqual(out["results"]["coverage"]["20.RAY.expected"]["cases"], {"no_buy":1})

    def test_refusal_stops_even_later_clocks(self):
        out = self.data(refuse=(1,"PYTH.1.expected"))
        self.assertTrue(out["complete_calendar"])
        self.assertEqual(out["coverage"]["sent"], 16)
        self.assertEqual(out["coverage"]["status"]["denied"], 1)
        self.assertEqual(out["coverage"]["visits"][2]["state"], "halted")
        self.assertEqual(out["coverage"]["status"]["denied_stop"], 8)
        self.assertEqual(out["coverage"]["status"]["absent_lot"], 8)
        self.assertIsNone(out["results"]["primary"]["passes"])
        with tempfile.TemporaryDirectory(dir=HERE) as folder:
            d, seal, pins = fixture(Path(folder), refuse=(0,"JUP.0.buy"), length=2)
            pins[1] = pins[0]
            with self.assertRaises(r.Refused):
                r.load_pinned(d, seal, pins, FINISH)

    def test_refusal_does_not_reactivate(self):
        def change(i, obj):
            obj["quotes"]["RAY.0.buy"] = dict(status="no_offer", qty=620000,
                                              sent=START+5000, got=START+5200)
        with self.assertRaises(r.Refused):
            self.data(refuse=(0,"JUP.0.buy"), length=1, change=change)

    def test_off_time_immediate(self):
        out = self.data(stalls={(0, "JUP.0.minimum"): 45_000}, length=2)
        self.assertEqual(out["coverage"]["status"]["bad_lag"], 2)
        self.assertEqual(out["results"]["coverage"]["1.JUP.minimum"]["cases"]["delayed_only"], 1)
        self.reject_quote(lambda q: (q.clear(), q.update(status="bad_lag", attempted=START+3500)))

    def test_end_of_window(self):
        out = self.data(first={0:228_000}, length=1)
        self.assertEqual(out["coverage"]["sent"], 3)
        self.assertEqual(out["coverage"]["status"]["visit_end"], 3)
        out = self.data(late=(0,"JUP.0.minimum"), length=1)
        self.assertEqual(out["coverage"]["status"]["timeout"], 1)
        self.assertEqual(out["coverage"]["sent"], 2)

    def test_bad_quantities_and_route(self):
        for change in [dict(qty=0), dict(qty=True), dict(qty=1_000_000), dict(qty=620_000),
                       dict(qty=992_501), dict(minimum=0), dict(expected=2**64), dict(minimum=True),
                       dict(minimum=610_001), dict(path=[]), dict(path=["oops"]),
                       dict(path=[code("a"),code("a")]), dict(path=[code("a"),code("b"),code("c")]),
                       dict(unexpected=True)]:
            with self.subTest(change=change):
                self.reject_quote(lambda q: q.update(change))
        self.reject_quote(lambda q:q.update(path=[code("a"),code("b")]), "WSOL.0.buy")
        self.reject_quote(lambda q:q.update(qty=620_001), "JUP.0.buy")

    def test_wrong_delayed_or_hold_amount(self):
        for target, key in [(1,"JUP.1.minimum"), (4,"RAY.3.expected"), (21,"WSOL.20.minimum")]:
            def change(i, obj):
                if i == target:
                    obj["quotes"][key]["qty"] += 1
            with self.subTest(key=key), self.assertRaises(r.Refused):
                self.data(change=change)

    def test_clock_and_placement(self):
        for field, value in [("server", START-2000), ("server", START+5000),
                             ("server", START+3001), ("sent", START+3249),
                             ("got", START+3499), ("got", START+9001)]:
            with self.subTest(field=field, value=value):
                self.reject_quote(lambda q:q.update({field:value}))
        for lag, low, high in [(0,0,45_000), (1,55*60_000,65*60_000), (3,175*60_000,185*60_000),
                               (20,1195*60_000,1205*60_000)]:
            for x, expected in [(low-1,False),(low,True),(high,True),(high+1,False)]:
                self.assertEqual(r.timely({"got": START}, lag, START+x), expected)

    def test_server_date_boundaries(self):
        baseline = {"status": "ok", "qty": 620_000, "sent": START, "got": START+5500,
                    "server": START-2000, "path": [code("sample")],
                    "expected": 400, "minimum": 397}
        for sent, got, server, good in [
                (0, 5500, -2000, True), (0, 5501, -2000, False),
                (0, 3000, -5000, True), (0, 3001, -5000, False),
                (0, 1000, 2000, True), (0, 999, 2000, False),
                (0, 100, -6000, False), (0, 100, 1, False)]:
            q = dict(baseline, sent=START+sent, got=START+got, server=START+server)
            with self.subTest(sent=sent, got=got, server=server):
                if good:
                    r.clean_quote(q, "JUP", START+240000, "fixture")
                else:
                    with self.assertRaises(r.Refused):
                        r.clean_quote(q, "JUP", START+240000, "fixture")

    def test_every_due_sale_uses_original_receipt_and_ticker(self):
        out = self.data()
        for row in out["results"]["observations"]:
            i, a, h, mode = (row[k] for k in ("start", "asset", "hours", "lot"))
            origin = 1_000_000 + 15_000*FIXED.index(a) + 80*i
            self.assertEqual(row["quantity"], origin if mode=="expected" else origin*9925//10000)
            def times(j, horizon, leg):
                pos = list(offers(j)).index((a, horizon, leg))
                return START+2000+3_600_000*j+1500*pos
            b = times(i, 0, "buy")
            first, last = times(i, 0, mode), times(i+h, h, mode)
            self.assertEqual(row["times"]["buy_to_now_ms"], first-b-200)
            self.assertEqual(row["times"]["buy_to_later_ms"], last-b-200)
            self.assertEqual(row["times"]["now_to_later_ms"], last-first)
            self.assertEqual(row["times"]["later_got"], last+200)

    def test_distinct_branch_outcomes(self):
        out = self.data(amounts={(i, "JUP.1.minimum"):625_000 for i in range(2,22)})
        controls = out["results"]["comparisons"]
        sums = [controls["one_hour."+buy+"."+sell]["costs"]["standard"]["common_cash"]["sum"]
                for buy in ("minimum","expected") for sell in ("minimum","expected")]
        self.assertEqual(len(set(sums)),4)
        self.assertLess(sums[0],0)
        self.assertGreater(sums[1],0)
        self.assertFalse(out["results"]["primary"]["passes"])

    def test_repeated_paths_or_switched_hops(self):
        def q(*labels):
            return dict(path=[code(n) for n in labels])
        initial = q("a", "b")
        self.assertEqual(m.relation(initial, q("a", "b")), "same")
        self.assertEqual(m.relation(initial, q("a", "d")), "usdc_hop_changed")
        self.assertEqual(m.relation(initial, q("d", "b")), "token_hop_changed")
        self.assertEqual(m.relation(initial, q("b", "a")), "both_hops_changed")
        self.assertEqual(m.relation(initial, q("direct")), "to_direct")
        self.assertEqual(m.relation(q("direct"), initial), "to_bridge")
        self.assertEqual(m.relation(q("a"), q("b")), "direct_changed")
        self.assertIsNone(m.relation(None, q("a")))
        def mutate(i, obj):
            obj["quotes"]["RAY.0.buy"]["path"] = [code("JUP")]
        self.assertEqual(self.data(length=1, change=mutate)["coverage"]["conflicting_pool_pairs"], 1)

    def test_reject_continuation_after_window_end_or_halt(self):
        def change(i, obj):
            obj["quotes"]["JUP.0.minimum"] = {"status": "visit_end"}
            obj["end"] = START+239_000
        with self.assertRaises(r.Refused):
            self.data(change=change, length=1)
        with tempfile.TemporaryDirectory(dir=HERE) as folder:
            d, seal, pins = fixture(Path(folder), refuse=(0, "JUP.0.minimum"), length=1)
            (d/"Start-01.json").write_bytes(b"{}\n")
            with self.assertRaises(r.Refused):
                r.load_pinned(d, seal, pins, FINISH)

    def test_wsol_missing_no_primary_effect(self):
        out = self.data(errors={(2,"WSOL.1.minimum"): "fee"})
        self.assertTrue(out["results"]["primary"]["passes"])
        self.assertEqual(self.primary(out)["vs_wsol"]["count"], 19)
        self.assertEqual(self.primary(out)["paired"], 20)

    def test_scheduled_split_and_strongest_are_per_contrast(self):
        out = self.data(amounts={(2, "JUP.1.minimum"): 631_000,
                                 (4, "PYTH.1.minimum"): 600_000,
                                 (5, "RAY.1.minimum"): 598_000})
        comparisons = self.primary(out)
        self.assertEqual(comparisons["costs"]["standard"]["common_cash"]["strongest"], 1)
        self.assertEqual(comparisons["vs_uniform"]["strongest"], 3)
        self.assertEqual(m.contrast({1:12,3:10,5:12}, [1,2,3,4,5])["first_half"], {"n":2,"sum":22})

    def test_funded_cash_boundary_and_overlapping_exit(self):
        rows = {}
        for i in [1, 2, 3, 4]:
            rows[i, 1, "JUP", "minimum"] = {
                "status":"paired", "proceeds":{"minimum":{"later":46_867 if i != 2 else 46_866}},
                "times":{"buy_sent":i*10, "later_got":i*10+10}}
        keys = {i:"JUP" for i in range(1,5)}
        def run():
            return m.funded(rows, keys, [1,2,3,4], 1, "minimum", "minimum", 6200)
        self.assertEqual(run()["after_each"][2], 6_262_000)
        self.assertEqual(run()["completed"], 4)
        rows[2,1,"JUP","minimum"]["proceeds"]["minimum"]["later"] -= 1
        self.assertEqual(run()["completed"], 3)
        rows[1,1,"JUP","minimum"]["times"]["later_got"] += 1
        self.assertEqual(run()["reason"], "overlap")

    def test_unknown_sale_cannot_be_filled_from_a_later_buy(self):
        def change(i, obj):
            if i == 1:
                a, b = obj["quotes"]["RAY.1.minimum"], obj["quotes"]["RAY.0.buy"]
                for key in ("sent", "got", "server"):
                    a[key], b[key] = b[key], a[key]
        with self.assertRaises(r.Refused):
            self.data(length=2, change=change)

    def test_eligibility_uses_preceding_snapshot_and_alphabetic_tie(self):
        out = self.data(amounts={(0, "RAY.0.minimum"): 612_000, (0, "PYTH.0.minimum"): 612_000,
                                 (1, "RAY.0.minimum"): 630_000, (2, "RAY.0.minimum"): 610_000})
        self.assertEqual([z["choice"] for z in self.primary(out)["decisions"][:3]],
                         ["PYTH", "RAY", "JUP"])
        for forged in ("RAY", "WSOL", None):
            with self.subTest(forged=forged), self.assertRaises(r.Refused):
                self.data(length=1, change=lambda i, obj:obj.update(selection=forged))

    def test_one_extreme_winner(self):
        offers = {(i, "JUP.1.minimum"): 625_200 for i in range(2,22)}
        offers[2, "JUP.1.minimum"] = 700_000
        out = self.data(amounts=offers)
        p = out["results"]["primary"]
        self.assertTrue(p["passes"])
        self.assertTrue(p["fragile"])
        self.assertEqual(p["without_best_cash"], -19_000)
        self.assertLess(self.primary(out)["costs"]["standard"]["common_cash"]["second_half"]["sum"], 0)

    def test_positive_sensitivity_cannot_replace_zero_primary(self):
        out = self.data(amounts={(i,"JUP.1.minimum"):626_200 for i in range(2,22)})
        p = out["results"]["primary"]
        self.assertFalse(p["passes"])
        self.assertEqual(p["cash_sum"], 0)
        self.assertGreater(out["results"]["comparisons"]["one_hour.expected.expected"]["costs"]
                           ["standard"]["common_cash"]["sum"], 0)
        self.assertGreater(self.primary(out)["costs"]["base"]["common_cash"]["sum"], 0)

    def test_identical_universe_no_excess(self):
        out = self.data(amounts={(i,a+".1.minimum"):626_201
                                 for i in range(2,22) for a in ("JUP","RAY","PYTH")})
        p = out["results"]["primary"]
        self.assertEqual(p["cash_sum"], 20)
        self.assertEqual(p["excess_sum_thirds"], 0)
        self.assertFalse(p["passes"])

    def test_funding_depletes(self):
        out = self.data(amounts={(i,"JUP.1.minimum"):1 for i in range(2,22)})
        account = self.primary(out)["costs"]["standard"]["paths"]["selection"]
        self.assertEqual(account["completed"], 3)
        self.assertEqual(account["reason"], "ticket_exceeds_limit")
        self.assertIsNone(account["final"])
        self.assertEqual(out["results"]["primary"]["matched"], 20)

    def test_setup_rounds_once(self):
        self.assertEqual([x["locked"] for x in m.setup()], [0, 46_778, 93_555, 126_436, 252_871])
        self.assertEqual([x["opening"] for x in m.setup()], [623_100, 669_878, 716_655, 749_536, 875_971])
        self.assertEqual([x["first_liquid_gain"] for x in m.setup()],
                         [626_201, 672_979, 719_756, 752_637, 879_072])
        self.assertEqual([x["opening_at_most_80c"] for x in m.setup()], [True]*4+[False])

    def test_reject_interrupted_receipt_and_seal_change(self):
        with tempfile.TemporaryDirectory(dir=HERE) as folder:
            d, seal, pins = fixture(Path(folder), length=2)
            with self.assertRaises(r.Refused):
                r.load_pinned(d, seal, [pins[0], "missing"], FINISH)
            with self.assertRaises(r.Refused):
                r.load_pinned(d, seal, [pins[0], pins[0]], FINISH)
            (d/"visit.py").write_bytes(b"changed")
            with self.assertRaises(r.Refused):
                r.load_pinned(d, seal, pins, FINISH)

    def test_no_future_or_open_missing(self):
        with tempfile.TemporaryDirectory(dir=HERE) as folder:
            d, seal, pins = fixture(Path(folder), missing={1}, length=2)
            with self.assertRaises(r.Refused):
                r.load_pinned(d, seal, pins, START+3_600_000)
            with self.assertRaises(r.Refused):
                r.load_pinned(d, seal, pins[:1], START)
            (d/"Start-01.json").write_bytes(b"{}\n")
            with self.assertRaises(r.Refused):
                r.load_pinned(d, seal, pins, FINISH)

    def test_bad_markers_and_noncanonical_json(self):
        with tempfile.TemporaryDirectory(dir=HERE) as folder:
            d, seal, pins = fixture(Path(folder), length=2)
            file = d/"Start-01.json"
            mark = json.loads(file.read_bytes())
            mark["prior"] = ["missing"]
            second = d/"Visit-01.json"
            visit = json.loads(second.read_bytes())
            visit["marker"] = write(file, mark)
            pins[1] = write(second, visit)
            with self.assertRaises(r.Refused):
                r.load_pinned(d, seal, pins, FINISH)
            for blob in (b'{"a":1,"a":1}\n', b'{"a":1.0}\n', b'{"a":NaN}\n', b'{"a":1}'):
                file.write_bytes(blob)
                with self.assertRaises(r.Refused):
                    r.public_record(file, sha256(blob).hexdigest())


if __name__ == "__main__":
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and
            __debug__ and sys.version_info[:2] == (3, 12)):
        raise SystemExit("use Python 3.12 -B -I -S")
    unittest.main()
