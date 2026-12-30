"""Compare independent calculations against the retained account replay."""
from hashlib import sha256
import json
from pathlib import Path
import sys

DIR = Path(__file__).resolve().parent
FILES = ["Replay.json", "exposure/Results.json", "ledger/Ledger.json", "skeptic/Ledger.json"]


def require(condition, location):
    if not condition:
        raise ValueError(location)


def digest(file):
    return sha256((DIR / file).read_bytes()).hexdigest()


def compare():
    result, daily, ledger, skeptic = (json.loads((DIR / name).read_bytes()) for name in FILES)
    for file, pin in (("replay.py", result["code_sha256"]),
                      ("exposure/replay.py", daily["program_sha256"]),
                      ("exposure/Daily.csv", daily["daily_sha256"]),
                      ("ledger/reconcile.py", ledger["code_sha256"]),
                      ("skeptic/audit.py", skeptic["code"])):
        require(digest(file) == pin, file)
    freeze = digest("freeze/Freeze.md")
    require(result["freeze_sha256"] == daily["prior_hashes"]["Freeze.md"] ==
            skeptic["inputs"]["Freeze.md"] == freeze and freeze in ledger["inputs"].values(),
            "Mismatched protocol")
    for decision in result["decisions"]:
        expected = skeptic["decisions"][decision["month"]]
        require(expected == {"start": decision["signal_start"], "through": decision["signal_end"],
                             "basket": decision["selected"]}, decision)
    checks = {"exposure": [], "ledger": [], "skeptic": []}

    def check(owner, value, expected):
        diff = abs(float(value) - float(expected))
        require(diff <= 1e-8, (owner, value, expected))
        checks[owner].append(diff)

    for rate, paths in result["paths"].items():
        for label, path in paths.items():
            short = label.replace("_skip", "_gap")
            key = (short if short.endswith("_gap") else short + "_full") + "_" + rate
            exposure = daily["results"][key]
            for k in ("final", "net", "fees"):
                check("exposure", path[k], exposure[k])
            decline = exposure["worst_decline"]
            require((decline is None) == (label == "cash"), key)
            check("exposure", path["drawdown"] * 100, 0 if decline is None else decline["loss_pct"])
            for m, row in zip(path["months"], exposure["months"], strict=True):
                require(m["month"] == row["month"] and
                        m["purchase_session"] == row["purchase_session"], key)
                for k in ("closing", "net", "fees", "turnover", "drawdown", "buys", "sales"):
                    check("exposure", m[k], row[k])
            if short.startswith("equal"):
                continue
            cash = ledger["scenarios"][rate][short]
            independent = skeptic[rate][short]
            for k in ("final", "net", "fees", "sales", "closures"):
                check("ledger", path[k], cash[k])
                check("skeptic", path[k], independent[k])
            check("ledger", path["turnover"], cash["turnover"])
            check("ledger", path["buys"], cash["buys"])
            check("ledger", 0, cash["interest"])
            check("skeptic", path["buys"], independent["purchases"])
            check("skeptic", path["drawdown"], independent["drawdown"])
            for m, row, crit in zip(path["months"], cash["months"], independent["months"], strict=True):
                require(m["month"] == row["month"] == crit["month"] and
                        m["purchase_session"] == row["purchase_session"], short)
                for k in ("closing", "net", "fees", "turnover", "drawdown", "buys", "sales", "closures"):
                    check("ledger", m[k], row[k])
                for k, alias in (("fees", "charges"), ("net", "net"), ("closing", "close")):
                    check("skeptic", m[k], crit[alias])
                check("skeptic", m["sales"] + m["buys"], crit["trades"])
        bridge = result["bridge"][rate]
        source = skeptic[rate]["difference"]
        for key, alias in (("subtraction_only_net", "original_ex_october"),
                           ("repriced_minus_subtraction", "gap_less_subtraction"),
                           ("incremental_fees", "total_extra_paid"),
                           ("gap_vs_spy_gap", "gap_less_spy_gap")):
            check("skeptic", bridge[key], source[alias])
        check("skeptic", bridge["repriced_minus_subtraction"],
              sum(float(source[k]) for k in ("november_movement_difference",
                                              "november_cost_effect", "reserve_effect")))
    return dict(numeric_checks={k: len(v) for k, v in checks.items()},
                maximum_absolute_difference={k: max(v) for k, v in checks.items()},
                control_and_gap_paths=len(daily["results"]), signals=len(result["decisions"]),
                pins={file: digest(file) for file in FILES + ["compare.py"]})


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and
            sys.flags.isolated and sys.flags.no_site, "Use Python 3.12 -B -I -S")
    require(sys.argv[1:] in (["save"], ["check"]), "Expected save or check")
    data = compare()
    raw = (json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    path = DIR / "Agreement.json"
    if sys.argv[1] == "save":
        with path.open("xb") as output:
            output.write(raw)
    require(path.read_bytes() == raw, "Agreement changed")
    print(raw.decode())
