"""Two retrospective perturbations using the frozen, local-only PIP-282 portfolio engine."""
from datetime import datetime, timezone
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE))
import account
from checks import archive, digest, load, table, validate
from account import check, close
from study import pack, render


def write(name, raw):
    path = HERE / name
    check(path.parent == HERE and path.resolve() == path, "write target")
    if not path.exists():
        with path.open("xb") as out:
            out.write(raw)
    check(path.read_bytes() == raw, "output differs")
    return digest(path)


def inputs():
    check(digest(BASE/"Summary.json") == "324fc041ce5de93d19acc53e869c8f21dbd1c19a48698a015f2b030bf1e49530", "main output")
    check(digest(BASE/"original/breakpoints/Result.json") == "014732a6583e6ae745ebe193577ac385fc1aaf483e697c7409cb5ce11e71a8db", "earlier follow-up")
    original = load(BASE/"Summary.json")
    check(digest(BASE/"Seal.json") == original["seal_sha256"], "main seal")
    check(load(BASE/"Seal.json")["inputs"] == validate(), "main sources")
    check(digest(BASE/"Accounts.csv") == original["files"]["Accounts.csv"], "endpoints")
    return {p.relative_to(BASE).as_posix(): digest(p) for p in
            (BASE/"Seal.json", BASE/"Summary.json", BASE/"Accounts.csv", HERE/"Plan.md", HERE/"brackets.py",
             BASE/"Revision.md", BASE/"original/breakpoints/Result.json")}


def challenge():
    check(load(HERE/"Seal.json")["inputs"] == inputs(), "sealed follow-up")
    data, _ = archive()
    history = {(r["fund"],r["policy"],r["cost"],r["scenario"]): float(r["final_cash"])
               for r in table(BASE/"Accounts.csv") if r["contribution"] == "2000" and r["start"] == "2017-01"}
    ledger, brackets = [], []
    for fund in ("QQQ", "SPY"):
        for factor in ("gap_percent", "rate_bp"):
            def evaluate(x, step):
                shift, charge = (x/100, 5) if factor == "gap_percent" else (0, x)
                # Apply to the in-memory research simulator only. No underlying files change.
                account.COST["diagnostic"] = 1., charge/10000
                timeline = data if not shift else {
                    m: [(day, {fund: p[fund] * (1 + shift)}) for day, p in sessions] if m > "2022-01" else sessions
                    for m, sessions in data.items()}
                row = dict(fund=fund, factor=factor, step=step, x=x)
                for policy in ("full", "partial"):
                    label = dict(start="2017-01", fund=fund, contribution=2000, cost="diagnostic", scenario="base",
                                 policy=policy)
                    a, periods, _ = account.run(timeline, label)
                    check(a["allocated"] == 108000 and a["released"] == 106000 and
                          a["pending"] == 2000 and a["full_available"] == 53, "different cashflows")
                    margin = min(p["closing"] - p["supplied"] for p in periods[60:])
                    check(margin > 0 and all(p["allocated"] == 2000 for p in periods[60:]), "cap binding")
                    row[policy] = a["final_cash"]
                    row[policy + "_margin"] = margin
                    row[policy + "_bills"] = a["full_available"]
                    if x == (0 if factor == "gap_percent" else 5):
                        close(row[policy], history[fund,policy,"standard","base"], "replicate base")
                    if factor == "gap_percent":
                        if x == -10:
                            close(row[policy], history[fund,policy,"standard","gap_down"], "replicate shock")
                        if policy == "full":
                            close(row[policy], history[fund,policy,"standard","base"], "seller flat across gap")
                    elif x == 20:
                        close(row[policy], history[fund,policy,"stress","base"], "replicate high costs")
                row["difference"] = row["partial"] - row["full"]
                ledger.append(row)
                return row

            grid = range(-10,11) if factor == "gap_percent" else [i/2 for i in range(41)]
            values = [evaluate(x, "grid") for x in grid]
            intervals = [(a, b) for a, b in zip(values, values[1:]) if a["difference"] * b["difference"] < 0]
            check(len(intervals) == 1, "ambiguous grid")
            left, right = intervals[0]
            check(left["difference"] < 0 < right["difference"], "unexpected crossing direction")
            for n in range(1,37):
                mid = evaluate((left["x"] + right["x"]) / 2, "bisect_" + str(n))
                if mid["difference"] > 0:
                    right = mid
                else:
                    left = mid
            tie = (left["x"] + right["x"])/2
            at = evaluate(tie,"tie")
            low = evaluate(tie-.01,"below")
            high = evaluate(tie+.01,"above")
            check(low["difference"] < 0 < high["difference"], "local sign reversal")
            close(at["difference"], 0, "equality")
            brackets.append(dict(fund=fund, factor=factor, lower=left["x"], upper=right["x"], crossing=tie,
                                 lower_difference=left["difference"], upper_difference=right["difference"],
                                 tied_final=at["full"], below_by_001=low["difference"],
                                 above_by_001=high["difference"], full_bills=at["full_bills"],
                                 partial_bills=at["partial_bills"], minimum_margin=min(
                                 min(v["full_margin"], v["partial_margin"]) for v in ledger
                                 if v["fund"] == fund and v["factor"] == factor)))
    summary = dict(utc_seal=digest(HERE/"Seal.json"), design="PIP-282 post-result arithmetic",
                   checks=len(ledger), brackets=brackets, all_accounts_preserve_payments=True,
                   files={"Evaluations.csv": write("Evaluations.csv", render(ledger)),
                          "Crossings.csv": write("Crossings.csv", render(brackets))})
    check(summary["files"] == load(BASE/"original/breakpoints/Result.json")["files"], "changed sensitivity")
    summary["unchanged_under_revision_2"] = True
    print(write("Result.json",pack(summary)))
    print(*brackets, sep="\n")


if __name__ == "__main__":
    check(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "Python 3.12 -B")
    if sys.argv[1:] == ["seal"]:
        check(not (HERE/"Seal.json").exists(), "already sealed")
        print(write("Seal.json",pack(dict(utc=datetime.now(timezone.utc).isoformat(), inputs=inputs()))))
    else:
        check(not sys.argv[1:], "unexpected argument")
        challenge()
