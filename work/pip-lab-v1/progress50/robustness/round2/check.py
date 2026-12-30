"""Read the sealed comparison only. Python 3.12 -B. No new nominations or prices."""
import csv
from decimal import Decimal as D, getcontext
from hashlib import sha256
import io
import json
from pathlib import Path
import sys


getcontext().prec = 60
HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1]
RULES = ("robustness/omit_jump", "costs/impulse")
KEYS = tuple((rule, micro) for rule in RULES for micro in ("0", "200"))
BASE = D(8)
ZERO = D(0)


def selected(name):
    with (SOURCE / name).open(encoding="ascii", newline="") as f:
        for row in csv.DictReader(f):
            key = row["rule"], row["micro"]
            if key in KEYS and row["span"] == "all":
                yield key, row


def save_or_test(name, rows):
    stream = io.StringIO(newline="")
    table = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    table.writeheader()
    table.writerows(rows)
    raw = stream.getvalue().encode("ascii")
    out = HERE / name
    if sys.argv[1:] == ["--record"] and not out.exists():
        out.write_bytes(raw)
    assert out.read_bytes() == raw, name
    print(name, len(rows), "rows verified")


def pct(n, d):
    return (D(100) * n / d).quantize(D("0.000001"))


def main():
    assert __debug__ and sys.version_info[:2] == (3, 12)
    screen = json.loads((SOURCE / "Screen.json").read_text(encoding="utf-8"))
    for key, name in (("accounts", "Accounts.csv"), ("trades", "Sales.csv")):
        assert sha256((SOURCE / name).read_bytes()).hexdigest() == screen[key]
    accts = list(selected("Accounts.csv"))
    assert len(accts) == len(dict(accts)) == 4
    accounts = dict(accts)
    trades = {k: [] for k in KEYS}
    for k, row in selected("Sales.csv"):
        trades[k].append(row)
    summaries, tokens, drops, leaders = [], [], [], {}
    for key in KEYS:
        rule, micro = key
        tag = dict(rule=rule, span="all", micro=micro)
        a, rows = accounts[key], trades[key]
        status = screen["checks"][rule]
        assert not status["qualified"]
        assert [k for k, ok in status["conditions"][micro].items() if not ok] == ["no_asset"]
        assert int(a["missing"]) == int(a["unresolved"]) == 0
        assert len(rows) == int(a["sales"])
        cash, previous, grouped = BASE, "", {}
        for row in rows:
            assert previous < row["decision"] < row["entry"] <= row["exit"]
            previous = row["exit"]
            net = D(row["net"])
            assert net == D(row["credit"]) - D(row["debit"])
            cash += net
            assert cash == D(row["settled"])
            grouped.setdefault(row["symbol"], []).append(row)
        assert cash == D(a["cash"]) == BASE + D(a["total_net"])
        assert len(grouped) == int(a["assets"])
        wins = sum(D(r["net"]) > 0 for r in rows)
        total_positive = sum(max(ZERO, D(r["net"])) for r in rows)
        assert wins == int(a["positive"])
        nets, rates, debits = {}, {}, {}
        for symbol, recs in sorted(grouped.items()):
            results = [D(r["net"]) for r in recs]
            positive = sum((g for g in results if g > 0), ZERO)
            negative = sum((g for g in results if g < 0), ZERO)
            count = sum(g > 0 for g in results)
            nets[symbol] = positive + negative
            debits[symbol] = sum(D(r["debit"]) for r in recs)
            rates[symbol] = nets[symbol] / debits[symbol]
            tokens.append(dict(**tag, symbol=symbol, sales=len(results), wins=count,
                positive=positive, negative=negative, net=nets[symbol], debits=debits[symbol],
                win_count_pct=pct(count, wins), positive_dollar_pct=pct(positive, total_positive),
                net_per_debit_pct=pct(nets[symbol], debits[symbol])))
        assert sum(nets.values()) == cash - BASE
        leader = max(nets, key=nets.get)
        gain = nets[leader]
        remaining = cash - gain
        assert gain == D(a["asset_gain"]) and remaining == D(a["no_asset"]) < BASE
        ranked = sorted(rows, key=lambda r: (-D(r["net"]), r["exit"], r["symbol"]))
        leaders[key] = ranked[:5]
        active, erased = cash, None
        for i, row in enumerate(ranked[:5], 1):
            assert D(row["net"]) > 0
            active -= D(row["net"])
            assert active == BASE + sum(D(t["net"]) for t in ranked[i:])
            if i == 1:
                assert active == D(a["no_best"])
            if erased is None and active <= BASE:
                erased = i
            drops.append(dict(**tag, removed=i, symbol=row["symbol"], entry=row["entry"],
                              exit=row["exit"], sale_net=row["net"], cumulative_removed=cash-active,
                              remaining_cash=active))
        assert erased is not None
        profits = [D(r["net"]) for r in ranked if r["symbol"] == leader and D(r["net"]) > 0]
        deficit = BASE - remaining
        kept_losses = cash - sum(profits)
        required = BASE - kept_losses
        target = next(k for k in range(1, len(profits)+1) if sum(profits[:k]) > required)
        before = kept_losses + sum(profits[:target-1])
        after = before + profits[target-1]
        assert before <= BASE < after
        summaries.append(dict(**tag, sales=len(rows), wins=wins, cash=cash, leader=leader,
            leader_net=gain, no_leader=remaining, removed_to_erase=erased,
            net_needed_exclusive=deficit, net_needed_pct_approx=pct(deficit, gain),
            positive_needed_exclusive=required, positive_needed_pct_approx=pct(required, sum(profits)),
            leader_wins=len(profits), largest_wins_needed=target, one_fewer=before, enough=after,
            pooled_net_per_debit_pct=pct(cash-BASE, sum(debits.values())),
            equal_token_net_per_debit_pct=pct(sum(rates.values()), len(rates)),
            equal_others_net_per_debit_pct=pct(sum(rates.values()) - rates[leader], len(rates)-1)))
    for m in ("0", "200"):
        for n in (1, 2, 3, 5):
            x, y = [{(r["symbol"], r["entry"], r["exit"]): D(r["net"])
                     for r in leaders[name, m][:n]} for name in RULES]
            common = x.keys() & y.keys()
            assert all(x[k] == y[k] for k in common)
            print("micro", m, "top", n, "shared", len(common), "shared dollars", sum(x[k] for k in common))
    save_or_test("Influence.csv", summaries)
    save_or_test("Tokens.csv", tokens)
    save_or_test("Removals.csv", drops)
    print(sum(map(len, trades.values())), "recorded sales reconciled")


if __name__ == "__main__":
    main()
