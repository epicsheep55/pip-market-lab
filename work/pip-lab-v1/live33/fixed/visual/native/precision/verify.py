"""Independent offline figures for NativeTest.html. Python 3.12 -B -I -S."""
from fractions import Fraction as F
from hashlib import sha256
from html.parser import HTMLParser
from math import ceil, floor
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[2]
PAGE = HERE.parent / "NativeTest.html"
COST = "costs/eight/public/"


def pinned(path, digest):
    data = (FIXED / path).read_bytes()
    assert sha256(data).hexdigest() == digest, f"Review changed source {path}"
    return data


def cents(micro):
    # One hundred-thousandth of a cent is 0.1 microdollar.
    ticks = F(micro) * 10
    assert ticks.denominator == 1 and ticks >= 0
    whole, frac = divmod(int(ticks), 100_000)
    return f"{whole}.{frac:05d}".rstrip("0").rstrip(".") + "¢"


def amounts():
    pinned("operator/native/Registered.md", "05e1fba582e8b5bde12dfc87ba651f7fa0f3cb67e5ca24f5afb26c7179812c5c")
    pinned(COST + "project.py", "3dafb55cb041e4d7252948503a7f4b1211d9d330197cac2c3110cbe3817e3adc")
    fixtures = json.loads(pinned(COST + "Examples.json", "e7c7d318400dd1a63c8a14a1ee96db3259e9b3d5b375173b58c7412e1123e69c"))
    costs = json.loads(pinned(COST + "Result.json", "b856bdcc99db7234ed4894279c0e9f31d5894a7c2f33347b91a5d5f9289672f0"))
    routing = json.loads(pinned("routing/actual/Result.json", "074459366c4a5d58456d160cac422c401cf9b869980c441225b5ba89ac5cbc35"))
    assert costs["synthetic"] and not costs["live_authority"]
    assert costs["verified_trades"] == costs["actual_pairs"] == routing["external_calls"] == 0
    assert routing["gates"]["sizes"]["fixed_floor"] == 500_000
    rows = costs["projections"]
    p, target = 600_000, 600_000 * 95 // 100
    unit, deposit = F(60 * 10**6, 10**9), 754_475
    charges = {"reference": 20_000, "ceiling": 50_000 * unit}
    values = {"target": cents(target)}
    for method, bps in (("order", 74), ("build", 75)):
        # Round the guaranteed output up at each leg, never combine rate cuts.
        lot = p - p * bps // 10_000
        back = lot - lot * bps // 10_000
        case = routing["cases"][f"600000_study_{method}_none"]
        assert case["synthetic"] and not case["authority"] and case["status"] == "receipt_only"
        assert case["inputs"] == [p, lot] and case["reverse_minimum"] == back
        assert case["templates"] == [dict(input=x, nominal=x, minimum=y, bps=bps)
                                     for x, y in ((p, lot), (lot, back))]
        assert case["required"] == target and case["fee_estimate"] == 2 * charges["reference"]
        assert case["net_before_rent"] == back - case["fee_estimate"]
        values[method + "-lot"] = f"{lot:,}"
        values[method + "-reverse"] = cents(back)
        for model, fee in charges.items():
            net = back - 2 * fee
            gross = target + 2 * fee
            assert (net >= target) == (model == "ceiling") and net < p
            assert gross - 1 - 2 * fee < target <= gross - 2 * fee
            values[model + "-" + method] = cents(net)
            values[model + "-gross"] = cents(gross)
            if method == "build":
                example = fixtures["middle"]
                assert example["amount"] == p and example["buy_min"] == example["sell_in"] == lot
                assert example["sell_min"] == back and example["token_decimals"] == 6
                assert (example["sol_usd"], example["usdc_usd"], example["spot_usd"]) == ("60", "1", "1")
                out = rows["middle"][model]
                assert F(out["net_before_setup_micro_usd"]) == net and out["need95"] == gross
                assert out["risk_ok"] is (net >= target)

    fee = charges["ceiling"]
    room = floor((800_000 - p - fee) / unit)
    stop = (F(97, 100) * p - fee) * F(20, 17) - p - fee
    opening = ceil(stop / unit) - 1
    assert opening * unit < stop <= (opening + 1) * unit
    assert room == 3_283_333 and opening == 1_302_941
    assert fixtures["next_lamport"]["reserve"] == room + 1
    assert rows["next_lamport"]["sizing"]["raw"] == floor(800_000 - fee - (room + 1) * unit) == p - 1
    assert rows["next_lamport"]["reasons"] == ["fresh_pair_required"]
    for n in range(3):
        held = n * deposit * unit
        values[f"held-{n}"] = cents(held)
        for model, charge in charges.items():
            cost = p + 2 * charge + held
            needed = ceil(cost)
            assert needed - 1 < cost <= needed
            values[f"{model}-{n}"] = cents(needed)
        if n:
            name = "middle" if n == 1 else "bridge"
            assert fixtures[name]["rent"] == n * deposit and fixtures[name]["reserve"] == 2 * deposit
            calc = rows[name]["ceiling"]
            assert calc["opening_room_lamports"] == opening and calc["room_lamports"] == room
            assert F(calc["locked_micro_usd"]) == held and calc["cap_ok"] is True
            assert F(calc["entry_micro_usd"]) == p + fee + held
            assert calc["need_cash"] == ceil(p + 2 * fee + held) and calc["restores"] is False
            assert calc["opening_ok"] is (n * deposit <= opening)
            assert rows[name]["reasons"] == ([] if n == 1 else ["opening_stop"])
    missing = rows["public_only"]
    assert missing["status"] == "hold" and missing["reasons"] == ["missing_reserve", "missing_deposit"]
    assert missing["sizing"]["raw"] is None and missing["later"] is None
    assert all(missing["ceiling"][k] is None for k in ("need_cash", "restores", "locked_micro_usd"))
    assert len(values) == 20
    return values


class Labels(HTMLParser):
    void = set("area base br col embed hr img input link meta param source track wbr".split())

    def __init__(self, keys):
        super().__init__()
        self.stack = []
        self.keys = keys
        self.values = {}
        self.visible = []
        self.rows = []

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        key = attr.get("id")
        hidden = tag in ("style", "template", "script", "head") or "hidden" in attr
        hidden |= attr.get("aria-hidden") == "true" or any(t[2] for t in self.stack)
        if tag == "tr" and not hidden:
            self.rows.append(([], []))
        if key in self.keys:
            assert not hidden and key not in self.values, f"Hidden or duplicate {key}"
            self.values[key] = ""
            if any(t[0] == "tr" for t in self.stack):
                self.rows[-1][0].append(key)
        if tag not in self.void:
            self.stack.append((tag, key, hidden))

    def handle_data(self, data):
        if self.stack and not self.stack[-1][2]:
            self.visible.append(data)
            if any(t[0] == "tr" for t in self.stack):
                self.rows[-1][1].append(data)
            for _, key, _ in self.stack:
                if key in self.keys:
                    self.values[key] += data

    def handle_endtag(self, tag):
        if tag not in self.void:
            assert self.stack and self.stack.pop()[0] == tag, tag


def check(html):
    expected = amounts()
    labels = Labels(expected)
    labels.feed(html)
    labels.close()
    assert not labels.stack
    for key, value in expected.items():
        actual = labels.values.get(key, "").strip()
        assert actual == value, (key, actual, value)
    # A consistent pair of IDs can still appear under the wrong column heading.
    rows = [(keys, " ".join(" ".join(parts).split())) for keys, parts in labels.rows]
    assert [keys for keys, _ in rows] == [
        [], ["order-lot", "build-lot"], ["order-reverse", "build-reverse"],
        ["reference-order", "reference-build"], ["reference-gross"],
        ["ceiling-order", "ceiling-build"], ["ceiling-gross"], [],
        *[[f"held-{n}", f"reference-{n}", f"ceiling-{n}"] for n in range(3)]]
    assert rows[0][1].endswith("Order 0.74% Build 0.75%")
    assert rows[7][1] == "Deposits Held Reference Ceiling"
    for n in range(3):
        assert rows[n + 8][1].split()[0] == str(n)
    for ix, text in ((3, "Reference · minus 4¢"), (4, "2¢ each way"),
                     (5, "Ceiling · minus 0.6¢"), (6, "0.3¢ each way")):
        assert text in rows[ix][1], text
    visible = " ".join(" ".join(labels.visible).split())
    for phrase in ("$1 per USDC", "$60 per SOL", "50,000 lamports per leg",
                   "754,475 lamports", "69.3537¢", "80¢ cap", "95%",
                   "Missing setup stays unresolved.", "round up to the nearest millionth"):
        assert phrase in visible, phrase
    return True


if __name__ == "__main__":
    raw = PAGE.read_bytes()
    check(raw.decode("utf-8-sig"))
    print("PASS 20 exact labels, both fee models, 0/1/2 and missing deposits", sha256(raw).hexdigest())
