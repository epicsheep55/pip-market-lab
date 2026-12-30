"""Offline cross-check of all Lab.html choices. Run with Python 3.12 -B -I -S."""
from fractions import Fraction as F
from hashlib import sha256
from html.parser import HTMLParser
from itertools import product
import json
from math import ceil, isclose
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / "operator/native/Outcome.json"
PAGE = HERE.parents[6] / "outputs/Pip-Strategies/Lab.html"
DIGEST = "358e3571ad3036b3d074b5ab7ebdae4c82633d09305d1ede43253d3ffdc55632"
METHODS = {"Order": 74, "Build": 75}
FEES = {"ceiling": F(50_000 * 60, 1000), "reference": F(20_000)}
HELD = {"no_new_deposit": 0, "one": 1, "two": 2, "unknown": None}
KEYS = tuple(product(METHODS, FEES, HELD))
FIELDS = ("available", "gap", "what", "cash", "allow", "fees", "locked", "need", "verdict", "note")
FEE_NOTE = {"ceiling": "Illustrative network limit at $60 per SOL.",
            "reference": "Fixed estimate used in the reference screen."}


def strict(pairs):
    result = dict(pairs)
    assert len(result) == len(pairs), "Duplicate JSON key"
    return result


def source():
    raw = SOURCE.read_bytes()
    assert sha256(raw).hexdigest() == "293dfd2ca8912abfff67e25c0472eeed031f1a01f4df56d0519fd87488c1f40d"
    data = json.loads(raw, object_pairs_hook=strict)
    assert data["actual_fees"] is data["actual_profit"] is None and data["authority"] is False
    assert data["external_reads"] == data["market_observations"] == data["qualifying_sales"] == data["milestone_credit"] == 0
    assert len(data["cases"]) == 31 and len({(x["method"], x["fault"]) for x in data["cases"]}) == 31
    for x in data["cases"]:
        assert not x["observed"] and not x["authority"]
        assert (x["fault"] == "clean") == (x["outcome"] == "synthetic_complete")
    assert {x["method"] for x in data["cases"] if x["fault"] == "clean"} == set(METHODS)
    return data["results"]


EVIDENCE = source()


def cents(micro):
    # Keep half-microdollar deposits exact. Only the break-even quote rounds upward.
    ticks = F(micro) * 10
    assert ticks.denominator == 1 and ticks >= 0
    whole, part = divmod(int(ticks), 100_000)
    return f"{whole}.{part:05d}".rstrip("0").rstrip(".") + "¢"


def state(method, fee, held):
    evidence, bps = EVIDENCE[method], METHODS[method]
    proj = evidence["projections"][held]
    model, pair = proj["model"], evidence["pair"]
    principal = model["profile"]["equity_micro_usd"] * evidence["size"]["allocation_bps"] // 10_000
    assert principal == evidence["size"]["amount_raw"] == pair["amount"] == 600_000
    assert model["profile"]["cash_micro_usd"] == 7_400_000
    assert pair["origin"] == "synthetic" and pair["cost"] == "cost_unknown"
    assert pair["status"] == "valid_exact_pair" and pair["method"] == method.lower()
    amount = principal
    for key in ("entry", "sale"):
        leg = pair[key]
        quote = leg["quote"]
        assert amount == leg["amount"] == quote["amount"] == quote["nominal"]
        assert leg["bps"] == quote["bps"] == bps
        amount -= amount * bps // 10_000
        assert quote["minimum"] == amount
    each = FEES[fee]
    charges, allowance, target = 2 * each, principal - amount, principal * 95 // 100
    net = amount - charges
    risk = net >= target
    ref = model[fee]
    assert F(ref["net_before_setup_micro_usd"]) == net and ref["risk_ok"] is risk
    assert ref["need95"] == target + charges
    assert F(ref["each_micro_usd" if fee == "reference" else "fee_each_micro_usd"]) == each
    assert model["actual_fee"] is model["actual_rent"] is model["actual_profit"] is None
    assert model["verified_trades"] == 0 and model["live_authority"] is False
    count = HELD[held]
    ceiling = model["ceiling"]
    if count is None:
        assert model["reasons"] == ["missing_reserve", "missing_deposit"] and model["status"] == "hold"
        assert model["sizing"]["raw"] is proj["unavailable_micro_usd"] is None
        assert ceiling["need_cash"] is ceiling["locked_micro_usd"] is ceiling["restores"] is None
        available, what, gap = cents(net), "After fees, before setup", "Setup costs unknown"
        cash = locked = need = "Unknown"
        note = "The plan stays on hold until setup costs and the amount available to trade are known."
        shares = None
    else:
        deposit = F(count * 754_475 * 60, 1000)
        assert F(ceiling["locked_micro_usd"]) == deposit
        assert ceiling["need_cash"] == ceil(principal + 2 * FEES["ceiling"] + deposit)
        assert ceiling["opening_ok"] is (count < 2)
        assert model["reasons"] == (["opening_stop"] if count == 2 else [])
        assert F(proj["unavailable_micro_usd"]) == allowance + 2 * FEES["ceiling"] + deposit
        parts = [net - deposit, allowance, charges, deposit]
        assert sum(parts) == principal and all(n >= 0 for n in parts)
        shares = [float(F(n * 100, principal)) for n in parts]
        cash = available = cents(net - deposit)
        what = "Cash available from 60¢"
        gap = cents(principal - net + deposit) + " short"
        locked, need = cents(deposit), cents(ceil(principal + charges + deposit))
        note = ("Illustration only. Two deposits would trigger the separate opening stop in the network model."
                if count == 2 else "The check allows up to a 3¢ loss before deposits. "
                "The resale must also cover both fees and any held cash to break even.")
    word = "clears" if risk else "misses"
    verdict = f"{cents(net)} {word} the {cents(target)} check before deposits."
    return dict(available=available, gap=gap, what=what, cash=cash, allow=cents(allowance),
                fees=cents(charges), locked=locked, need=need, verdict=verdict, note=note,
                risk=risk, shares=shares)


def expected(method, fee, held):
    """Eleven text fields keyed by their public HTML element IDs."""
    s = state(method, fee, held)
    return {**{k: s[k] for k in FIELDS}, "feeNote": FEE_NOTE[fee]}


def compare_shares(actual, expected_values, key, tolerance):
    if expected_values is None:
        assert actual is None, (key, "unknown setup cannot have shares")
        return
    assert type(actual) is list and len(actual) == 4, (key, "shares")
    for value, need in zip(actual, expected_values):
        assert type(value) in (int, float) and isclose(value, need, abs_tol=tolerance, rel_tol=0), (key, value, need)


def check_rows(rows):
    """One 16-state browser sweep. Fields may be flat or in row['text']."""
    seen = set()
    for row in rows:
        key = tuple(row[n] for n in ("method", "fee", "held"))
        assert key in KEYS and key not in seen, key
        seen.add(key)
        text = row.get("text", row)
        for k, need in expected(*key).items():
            assert text.get(k) == need, (key, k, text.get(k), need)
        s = state(*key)
        if "ruler" in row:
            assert row["ruler"] is (s["shares"] is not None), (key, "ruler")
        if "risk" in row:
            assert row["risk"] is s["risk"], (key, "risk")
        if "shares" in row:
            # Browser CSS serialization may round long decimals.
            compare_shares(row["shares"], s["shares"], key, .0001)
    assert seen == set(KEYS), set(KEYS) - seen
    return True


class Labels(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids, self.radios, self.ledger, self.progress = {}, [], [], []
        self.label = None
        self.term = None

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        key = attr.get("id")
        if key is not None:
            assert key not in self.ids, key
            self.ids[key] = attr
        if tag == "input":
            assert attr["type"] == "radio" and "disabled" not in attr
            self.label = []
            self.radios.append([attr["name"], attr["value"], "checked" in attr])
        if tag == "dt":
            self.term = []
        if tag == "dd":
            self.ledger.append((key, "".join(self.term).strip()))
            self.term = None
        if tag == "progress":
            self.progress.append((attr["value"], attr["max"]))

    def handle_data(self, data):
        if self.label is not None:
            self.label.append(data)
        if self.term is not None:
            self.term.append(data)

    def handle_endtag(self, tag):
        if tag == "label":
            self.radios[-1].append("".join(self.label).strip())
            self.label = None


def check_page():
    raw = PAGE.read_bytes()
    assert sha256(raw).hexdigest() == DIGEST, "Page changed. Review the revised copy and renderer."
    html = raw.decode("utf-8-sig")
    markup = Labels()
    markup.feed(html)
    markup.close()
    assert set(FIELDS + ("feeNote", "options", "result")) <= markup.ids.keys()
    assert markup.progress == [("1", "4"), ("0", "100")]
    assert markup.radios == [
        ["method", "Order", True, "Order"], ["method", "Build", False, "Build"],
        ["fee", "ceiling", True, "0.3¢"], ["fee", "reference", False, "2¢"],
        ["held", "no_new_deposit", True, "None"], ["held", "one", False, "One"],
        ["held", "two", False, "Two"], ["held", "unknown", False, "Unsure"]]
    assert markup.ledger == [
        ("cash", "Available after resale"), ("allow", "Price allowances"), ("fees", "Two fees"),
        ("locked", "Deposits held"), ("need", "Resale needed to break even")]
    for label in ("Try a 60¢ purchase", "$7.40 in cash", "about 4.53¢", "Price method",
                  "Estimated fee each way", "Setup deposits held", "1 of 4 · 25%", "0 of 100",
                  "29 deliberately invalid cases were rejected"):
        assert label in html, label
    script, = re.findall(r"<script>(.*?)</script>", html, re.S)
    literal, = re.findall(r"^const study=(.+);$", script, re.M)
    study = json.loads(literal, object_pairs_hook=strict)
    assert set(study) == set(METHODS)
    assert all(set(x) == set(FEES) and all(set(y) == set(HELD) for y in x.values()) for x in study.values())
    ids = ",".join(repr(name) for name in FIELDS)
    assert "for(const key of [" + ids + "]) show(key,a[key]);" in script
    assert "show('feeNote',rate==='ceiling'?'%s':'%s');" % tuple(FEE_NOTE.values()) in script
    assert "bar.style.display=a.shares?'flex':'none';" in script
    assert "node.style.width=a.shares[i]+'%';" in script
    for key in KEYS:
        method, fee, held = key
        saved, wanted = study[method][fee][held], state(*key)
        assert saved.keys() == wanted.keys()
        for field in FIELDS:
            assert saved[field] == wanted[field], (key, field, saved[field], wanted[field])
        assert saved["risk"] is wanted["risk"], key
        compare_shares(saved["shares"], wanted["shares"], key, 1e-12)
    return True


if __name__ == "__main__":
    check_page()
    print("PASS 16 states, 176 texts, 12 chart breakdowns and four unresolved cases", DIGEST)
