"""Arithmetic on closed sales only. No quotes, entries or exit decisions generated."""
import csv
from collections import defaultdict
from decimal import Decimal as D
from hashlib import sha256
import io
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RECEIPT = "7f7de6894280abab20546e6508650d13a84022c5e34d9c88a42b29dca1db082f"
KEYS = [(p, m) for p in ("early", "later", "recent") for m in (0, 200, 310, 3100)]
ZERO = D(0)


def verify_file(path, digest):
    body = (ROOT / path).read_bytes()
    assert sha256(body).hexdigest() == digest, path
    return body.decode("utf-8-sig")


def load():
    closing = json.loads(verify_file("continuation/Receipt.json", RECEIPT))
    setup = json.loads(verify_file("continuation/Inputs.json", closing["seal"]))
    verify_file("continuation/Plan.md", setup["frozen"]["continuation/Plan.md"])
    agreement = json.loads(verify_file("support/Agreement.json", setup["frozen"]["support/Agreement.json"]))
    assert agreement["aligned"] is True and setup["accounts"] == len(KEYS)
    daily = json.loads(verify_file("support/Receipt.json", agreement["ledger"]))
    books, accounts, effects = {}, {}, {}
    for name, proof in (("support", daily), ("continuation", closing)):
        for filename in ("Accounts", "Sales", "Effects") if name == "continuation" else ("Accounts", "Sales"):
            fn = filename + ".csv"
            body = verify_file(name + "/" + fn, proof["files"][fn])
            rows = list(csv.DictReader(io.StringIO(body), strict=True))
            required = closing["length"][filename] if name == "continuation" else agreement[filename.lower()]
            assert len(rows) == required
            for r in rows:
                if name == "support" and r["strategy"] != "plurality":
                    continue
                k = r["period"], int(r["micro"])
                assert k in KEYS
                if filename == "Sales":
                    events = books.setdefault((name, k), {})
                    entry = (r["entry"], r["symbol"])
                    assert entry not in events
                    events[entry] = r
                elif filename == "Accounts":
                    assert (name, k) not in accounts
                    accounts[name, k] = r
                else:
                    assert k not in effects
                    effects[k] = r
    assert len(books) == len(accounts) == 24 and len(effects) == 12
    assert sum(len(books["support", k]) for k in KEYS) == setup["sales"]
    return accounts, books, effects


def profile(ledger, account, side):
    assert len(ledger) == int(account["sales"])
    assert int(account["unresolved"]) == int(account.get("missing", "0")) == 0
    by_name = defaultdict(lambda: defaultdict(D))
    balance = D(8)
    previous = ""
    for r in ledger.values():
        assert previous < r["decision"] < r["entry"] <= r["exit"]
        previous = r["exit"]
        units, buy, sell, net, gross, debit, credit = [
            D(r[f]) for f in "units buy sell net gross debit credit".split()]
        bought, sold = units * buy, units * sell
        assert debit == bought * D("1.001") + side
        assert credit == sold * D(".999") - side
        commission = (bought + sold) / 1000
        price = gross - (sold - bought)
        assert price >= 0 and gross - price - commission - 2 * side == net == credit - debit
        balance += net
        assert D(r["settled"]) == balance
        data = by_name[r["symbol"]]
        for name, value in (("gross", gross), ("price_tick", price), ("commission", commission),
                            ("fixed", 2 * side), ("net", net)):
            data[name] += value
        data["sales"] += 1
    # The daily control takes no deduction when every coin's aggregate net is nonpositive.
    top = min((s for s in by_name if by_name[s]["net"] > 0),
              key=lambda s: (-by_name[s]["net"], s), default="")
    assert top == account.get("top", top)
    def totals(omit):
        t = {f: sum((v[f] for s, v in by_name.items() if s != omit), ZERO)
             for f in ("sales", "gross", "price_tick", "commission", "fixed", "net")}
        t["fees"] = t["commission"] + t["fixed"]
        t["cash"] = 8 + t["net"]
        t["fees_refunded"] = t["cash"] + t["fees"]
        t["all_refunded"] = t["fees_refunded"] + t["price_tick"]
        assert t["all_refunded"] == 8 + t["gross"]
        return t
    full, without = totals(None), totals(top)
    assert full["cash"] == balance == D(account["cash"])
    assert full["gross"] == D(account["gross"])
    assert full["price_tick"] + full["fees"] == D(account["cost"])
    assert without["cash"] == D(account["no_asset"])
    assert (by_name[top]["net"] if top else ZERO) == D(account.get("top_net") or account["asset_gain"])
    assert full["cash"] - max(D(t["net"]) for t in ledger.values()) == D(account["no_best"])
    return full, top, without


def bridge(daily, extended, effect):
    kept = daily.keys() & extended.keys()
    added = extended.keys() - daily.keys()
    displaced = daily.keys() - extended.keys()
    parts = dict(
        shared=len(kept), added=len(added), foregone=len(displaced),
        first_day_change=sum(D(extended[i]["first_net"]) - D(daily[i]["net"]) for i in kept),
        sale_effect=sum(D(r["net"]) - D(r["first_net"]) for r in extended.values()),
        new_first_day=sum(D(extended[i]["first_net"]) for i in added),
        displaced=sum(D(daily[i]["net"]) for i in displaced))
    for key, v in parts.items():
        assert v == D(effect[key])
    combined = parts["sale_effect"] + parts["first_day_change"] + parts["new_first_day"] - parts["displaced"]
    assert combined == D(effect["total_change"])
    return combined


def compare(accounts, books, effects):
    for key in KEYS:
        period, micro = key
        fee = D(micro) / 1_000_000
        a, b = (accounts[n, key] for n in ("support", "continuation"))
        old, new = (books[n, key] for n in ("support", "continuation"))
        d, old_top, old_drop = profile(old, a, fee)
        c, new_top, new_drop = profile(new, b, fee)
        assert d["cash"] == D(b["control"]) and D(a["passive"]) == D(b["passive"])
        delta = c["cash"] - d["cash"]
        assert delta == bridge(old, new, effects[key]) == D(b["delta"])
        gross = c["gross"] - d["gross"]
        price_saved = d["price_tick"] - c["price_tick"]
        commission_saved = d["commission"] - c["commission"]
        fixed_saved = d["fixed"] - c["fixed"]
        assert delta == gross + price_saved + commission_saved + fixed_saved
        out = dict(period=period, micro=micro, daily_sales=d["sales"], continuation_sales=c["sales"],
                   daily_withheld=a["unresolved"], continuation_withheld=b["unresolved"],
                   daily_cash=d["cash"], continuation_cash=c["cash"], gross_change=gross,
                   price_tick_saved=price_saved, commission_saved=commission_saved, fixed_saved=fixed_saved,
                   fees_saved=commission_saved + fixed_saved, net_change=delta)
        for label, whole, winner, remaining in (("daily", d, old_top, old_drop), ("continuation", c, new_top, new_drop)):
            for field in ("gross", "price_tick", "commission", "fixed", "fees_refunded", "all_refunded"):
                out[label + "_" + field] = whole[field]
            out[label + "_top"] = winner
            for field in ("sales", "cash", "fees_refunded", "all_refunded"):
                out[label + "_without_top_" + field] = remaining[field]
        yield out


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and __debug__
    output = list(compare(*load()))
    path = HERE / "Costs.csv"
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=output[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(output)
    print("Matched comparisons", len(output), "output SHA-256", sha256(path.read_bytes()).hexdigest())
    for n in ("daily", "continuation"):
        print(n, "priced", sum(r[n + "_sales"] for r in output),
              "unresolved", sum(int(r[n + "_withheld"]) for r in output))
