"""Post-result QQQ attribution and cash-block test. No external services."""
from datetime import datetime, timezone
from pathlib import Path
from math import fsum
import sys
import hashlib

D = Path(__file__).resolve().parent
P = D.parent
sys.path.insert(0, str(P))
import study as s


def write(name, data):
    path = D / name
    s.require(path.parent == D and path.resolve() == path, "destination")
    if not path.exists():
        with path.open("xb") as stream:
            stream.write(data)
    s.require(path.read_bytes() == data, "result differs " + name)
    return hashlib.sha256(data).hexdigest()


def files():
    s.require(s.sha(P / "Summary.json") == "529f731f177cfc0470cbacec4aedc4fe164a927a62e0ad018c824e149d660e9e", "revision 2")
    s.require(s.loaded(s.PIN)["inputs"] == s.inputs(), "source seal")
    s.require(s.sha(s.PIN) == s.loaded(P / "Summary.json")["seal"], "seal changed")
    for name, digest in s.loaded(P / "Summary.json")["files"].items():
        s.require(s.sha(P / name) == digest, "source change " + name)
    return {p.relative_to(P).as_posix(): s.sha(p) for p in
            (D / "test.py", D / "Plan.md", P / "Summary.json", s.PIN)}


def conduct():
    s.require(s.loaded(D / "Seal.json")["inputs"] == files(), "unsealed")
    engine, sessions, weights, _ = s.market()
    results = {}
    ledgers = []
    def case(label, start="2017-01", cost="standard", idle=()):
        targets = dict(weights)
        for month in idle:
            targets["qqq", month] = {}
        a, seq = s.history(engine, sessions, targets, "qqq", start, cost, 2000, "hybrid")
        if not idle:
            baseline = [r for r in s.table(P / "Accounts.csv") if
                        (r["start"],r["strategy"],r["mode"],r["contribution"],r["cost"]) ==
                        (start, "qqq","hybrid","2000",cost)]
            s.require(len(baseline) == 1, "baseline count")
            for key, v in a.items():
                s.require(baseline[0][key] == (str(v) if v is not None else ""), "baseline " + key)
        spend = seq[60:]
        total_available = a["external_spent"] + a["released"]
        s.require(abs(s.CAPITAL + a["total_earned"] + a["gain"] - total_available
                      - a["pending"] - a["final_cash"]) < s.EPS, "household identity")
        s.require(abs(a["target"] - a["available_shortfall"] - total_available) < s.EPS, "spending")
        s.require(abs(a["gain"] - a["spending_phase_gain"] - a["start_spending_cash"]
                      + a["supplied"]) < s.EPS, "phase")
        a.update(spending_start=spend[0]["month"], first_receipt=next((r["release_day"] for r in spend if r["released"]),None),
                 last_receipt=next((r["release_day"] for r in reversed(spend) if r["released"]),None),
                 accumulation_gain=fsum(r["gain"] for r in seq[:60]),
                 accumulation_fees=fsum(r["fees"] for r in seq[:60]),
                 spending_fees=fsum(r["fees"] for r in spend),
                 received_portfolio_mean=a["released"] / len(spend),
                 received_household_mean=total_available / len(spend),
                 distributed_plus_external=total_available,
                 annual_cash_goal=s.NEED*12,
                 overall_investment_target=len(seq)*s.NEED,
                 cushion=a["gain"] - len(seq)*s.NEED,
                 spending_negative=sum(r["gain"] < 0 for r in spend),
                 all_earned_over_114=a["total_earned"] if len(seq) == 114 else None)
        results[label] = a
        ledgers.extend(dict(sensitivity=label, target="cash" if r["month"] in idle else "QQQ", **r) for r in seq)
        return seq

    rows = case("original")
    case("higher_costs", cost="stress")
    case("fresh_2021", start="2021-01")
    windows = [rows[i:i+12] for i in range(len(rows)-11)]
    findings = {}
    for name, choices in [("rolling",windows),("calendar",[t for t in windows if t[0]["month"].endswith("-01")])]:
        block = max(choices, key=lambda t: fsum(r["gain"] for r in t))
        dates = [r["month"] for r in block]
        gain = fsum(r["gain"] for r in block)
        left = results["original"]["gain"] - gain
        findings[name] = dict(start=dates[0], end=dates[-1], gain=gain,
                              share=gain / results["original"]["gain"],
                              rest_gain=left, rest_per_114=left/114, rest_per_102=left/102)
        case("cash_" + name, idle=dates)
    data = dict(cases=results, strongest=findings, rows=len(ledgers), seal=s.sha(D / "Seal.json"),
                monthly_sha256=write("Monthly.csv",s.tab(ledgers)))
    print(write("Result.json",s.pack(data)))
    print(findings)
    for name, a in results.items():
        print(name, {k: a[k] for k in ("gain","average_gain","accumulation_gain","spending_phase_gain",
              "final_cash","allocated","released","pending","full_available","available_shortfall","first_receipt",
              "last_receipt","spending_negative","fees","drawdown","cushion","received_household_mean")})


if __name__ == "__main__":
    s.require(sys.version_info[:2] == (3,12) and sys.dont_write_bytecode, "use 3.12 -B")
    if sys.argv[1:] == ["seal"]:
        s.require(not (D / "Seal.json").exists(), "already sealed")
        print(write("Seal.json", s.pack(dict(utc=datetime.now(timezone.utc).isoformat(), inputs=files()))))
    else:
        s.require(not sys.argv[1:], "unexpected argument")
        conduct()
