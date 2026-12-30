"""Read the retained portal as data. No build, application, browser or other team's imports."""
import ast
import json
import re
from fractions import Fraction as F
from hashlib import sha256
from math import ceil
from pathlib import Path

DESKS = Path(__file__).resolve().parents[2]
PORTAL = DESKS / "operator/portal"


def pinned(path, expected):
    data = path.read_bytes()
    assert sha256(data).hexdigest() == expected, path.name
    return data.decode("utf8")


def inspect_draft():
    js = pinned(PORTAL / "desk.js", "881b8f5e65ff5e2a23216c8957666ce14e0a66976926edea6a5625c0809167b5")
    build = pinned(PORTAL / "build.py", "d5d932a82a2e05c8d0ad7991fa5c7fc169c948fb5f1a42accae5c00427f16889")
    page = pinned(PORTAL / "draft/Pip.html", "d9c21ca7c7a83c9bf0284908140000a8d45f472c576a86beda5fe61b52d46363")
    assert re.findall(r"<script>(.*?)</script>", page, re.S) == [js.strip()]
    packet, = re.findall(r'<script type="application/json" id="packet">(.*?)</script>', page, re.S)
    packet = json.loads(packet)
    pins = next(ast.literal_eval(n.value) for n in ast.parse(build).body
                if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "PINS")
    sources = {k[8:]: json.loads(pinned(DESKS.parent / k, v)) for k, v in pins.items()
               if re.fullmatch(r"desks33/(rights|reserves|routes|property)/(Cards|Result)\.json", k)}
    cards = []
    for team in ("rights", "reserves", "routes", "property"):
        for c in sources[team + "/Cards.json"]:
            assert c["basis"] == "assumption"
            fields = "category name type id cash_note work downside test".split()
            cards.append(dict(folder=team, **{k: c[k] for k in fields}))
    assert packet["cards"] == cards and len(cards) == len({c["id"] for c in cards}) == 10
    assert all("esc(c." + k + ")" in js for k in ("name", "cash_note", "work", "downside", "test"))
    assert "pill('Illustration'" in js and "report('desks33/'+c.folder+'/Review.md'" in js
    assert "value==null?'Unknown'" in js and "All figures exclude personal taxes." in js
    return js, packet["property"], sources


def property_check(js, shown, source):
    assert all(x["status"] == "idle" and x["budget_usd"] == 8 for x in source["idle"])
    assert all(x["ending_usd"] is None and x["gain_usd"] is None for x in source["no_exit"])
    assert "vacancy:'1'" in js and "nis(x.rent_needed_ils)" in js and "nis=(v,k=2)" in js
    assert "maximumFractionDigits:k" in js and "minimumFractionDigits:k" in js
    misses = []
    for section in ("direct", "listed"):
        projected = {x["id"]: x for x in shown[section]}
        assert len(projected) == len(shown[section]) == 4
        for x in source[section]:
            if x.get("vacant") == 12:
                continue
            ident = x.get("mode", "stress" if x.get("stress") else str(x.get("vacant")))
            y = projected.pop(ident)
            assert x["budget_usd"] == 40000 and x["hypothetical"] and x["actual_proceeds"] is None
            assert F(x["ending_usd"]) - 40000 == F(x["gain_usd"]) and x["income_target_months"] == 0
            assert all(y[k] == float(F(x[k])) for k in y if k not in ("id", "stress"))
            if section == "direct":
                bills = sum(F(x[k]) for k in ("interest_ils", "operating_ils", "principal_paid_ils"))
                months = 12 - x["vacant"]
                assert bills == 15768 and F(x["annual_cash_ils"]) == 1500 * months - bills
                assert F(x["rent_needed_ils"]) == bills / months
                # None of the four displayed examples is at a half-agora tie.
                displayed = round(y["rent_needed_ils"] * 100)
                minimum = ceil(100 * bills / months)
                if displayed < minimum:
                    misses.append([ident, displayed, minimum, int(100 * bills - months * displayed)])
            else:
                assert F(x["receipt_ils"]) == F(x["income_ils"]) + F(x["returned_capital_ils"])
                payment_usd = F(x["receipt_ils"]) * F(995, 1000) / F(x["ledger"][-1]["ils_per_usd"])
                assert F(x["ending_usd"]) - payment_usd == F(x["spent_ending_usd"])
                if ident == "stress":
                    assert y["stress"] is False and "t.stress" not in js
        assert not projected
    assert misses == [["1", 143345, 143346, 5]]
    return dict(default_shown_agorot=143345, minimum_agorot=143346, annual_gap_agorot=5,
                scenarios=8, unused_false_listed_stress=True)


def rights_check(result, cards):
    assert result["real_purchases"] == result["real_distributions"] == 0
    assert result["confirmed_monthly_surplus"] is None and result["assumed_all_in_cost"] == 101000
    received = {}
    for role, entries in result["scenarios"].items():
        received[role] = [sum(e["collected"] - e["fee"] for e in entries
                              if e["receipt_month"] and e["receipt_month"] <= cutoff) for cutoff in (12, 16)]
        single = result["portfolios"][role]["single"]
        assert single["cost"] == 101000
        assert received[role] == [single[k]["received"] for k in ("by12", "by16")]
    assert max(len(s["scaled"]["paid_months"]) for s in result["portfolios"].values()) == 3
    assert received["first"][0] - 101000 == 31300 and received["junior"][0] - 101000 == -3980
    assert received["royalty"] == [74088, 95256] and received["royalty_loss"][1] - 101000 == -30440
    assert sum(e["net"] for e in result["scenarios"]["royalty"] if e["receipt_month"] == 13) == 21168
    assert received["equity_half"][0] - 101000 == -89240 and received["equity_none"][0] == 0
    assert "$952.56" in cards[1]["cash_note"] and "13" not in cards[1]["cash_note"]
    assert "$117.60" in cards[2]["cash_note"] and "$1,010" not in cards[2]["cash_note"]
    return dict(royalty_year1_cents=74088, royalty_month13_cents=21168, equity_unrecovered_cents=89240)


def reserves_check(cards):
    usd = json.loads(pinned(DESKS / "reserves/USD.json", "b729914805b79e61a694dcfe84d55e704a6b12b71140692db8c60f4c7eef5b9f"))["cases"]
    ils = json.loads(pinned(DESKS / "reserves/ILS.json", "ce5220be225fcca768ca68a43fc4321ce82085624f8ccd3fe9bd979820e97ee4"))["cases"]
    assert usd["8-80-base-payout"]["summary"]["opening_lock"] == 0 == ils["8-80"]["converted_ils"]
    rows = usd["40000-80-base-payout"]["rows"]
    assert rows[0]["cash"] == 409400 and rows[0]["core"] == 3199400
    assert rows[1]["paid"] == rows[1]["interest"] - rows[0]["fee"] - rows[1]["fee"] == 1990
    assert sum(x["paid"] for x in rows) == sum(x["interest"] - x["fee"] for x in rows) == 89670
    assert max(x["paid"] for x in rows) == 8370 and rows[-1]["core"] == 3200000
    assert usd["40000-80-loss-compound"]["summary"]["cash_only_shortfall_to_core"] == 30360
    fx = ils["40000-80"]["exits"]
    assert fx["3.60"]["available_by_month_usd"] == [0] * 11 + [63916]
    assert fx["3.96"]["gain_usd"] == -196440
    assert [c["monthly_net_usd"] for c in cards] == ["0.00", "19.90", None]
    return dict(usd_first_cents=1990, usd_year_cents=89670, usd_peak_cents=8370, ils_first_usd_month=12)


def routes_check(js, result, cards):
    a = result["service"]["cases"]["base"]["ledger"]
    b = result["partnership"]["scenarios"]["base"]
    assert [c["cash_usd"] for c in cards] == ["8.00", "0.00"]
    assert all(x["receipts_cents"] - x["expenses_cents"] - x["reversal_cents"] == x["net_cents"] for x in a)
    output = []
    for name, flows, hours, month, c in (
        ("Supplier review", [x["net_cents"] for x in a], [x["hours"] for x in a], 6, cards[0]),
        ("Partner share", b["monthly_cents"], b["hours"], 3, cards[1]),
    ):
        net, time = sum(flows[:12]), sum(hours[:12])
        assert flows[month-1] == 100 * F(c["monthly_net_usd"])
        assert flows[0] <= 0 and net < 4800000 and "Time valued at $25/hour" in js
        assert f"['{name}','{time}','${net//100:,}','${net//100-time*25:,}']" in js
        output.append([month, flows[month-1], time, net, net - 2500*time, sum(flows[12:])])
    assert output == [[6, 428200, 936, 4007000, 1667000, 428400], [3, 436600, 852, 4366000, 2236000, 873200]]
    keys = ("selected_month", "selected_cents", "hours", "year_cents", "year_after_time_cents", "later_cents")
    return {label: dict(zip(keys, row, strict=True)) for label, row in zip(("supplier", "partner"), output, strict=True)}


def verify():
    js, shown, files = inspect_draft()
    return dict(cards=10, property=property_check(js, shown, files["property/Result.json"]),
                rights=rights_check(files["rights/Result.json"], files["rights/Cards.json"]),
                reserves=reserves_check(files["reserves/Cards.json"]),
                routes=routes_check(js, files["routes/Result.json"], files["routes/Cards.json"]))


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
