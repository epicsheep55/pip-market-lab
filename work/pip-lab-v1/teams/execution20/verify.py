"""Reproduce the PIP-162 examples, source snapshot and comparison receipts."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from binding import evaluate_bound
from examples import examples
from published import screen
from reconcile import evaluate


def exact(observed, expected, name):
    if type(observed) is not type(expected) or observed != expected:
        raise ValueError(f"{name} expected {expected!r}, observed {observed!r}")


def bundle(case, units):
    identity = dict(lot="lot-A", cycle="cycle-A", quote_id="ref-A", asset="LAB-A",
                    route="pool-A", decimals=6, settlement="USDC")

    def linked(event, i):
        return dict(origin=identity.copy(), id=event["id"],
                    transaction=f"charge-{i}" if event.get("kind", "fill") == "fill" else None)

    return dict(case=deepcopy(case), reference=identity.copy(), observation=identity.copy(),
                check=identity.copy(), entry_link=linked(case["entry"], 0),
                exit_links=[linked(e, i) for i, e in enumerate(case["exits"], 1)],
                ending_units=units)


def links(cases, expected):
    checked = {}

    def test(name, record, expected_case=None):
        result = evaluate_bound(record)
        reference = (expected[expected_case] if expected_case else
                     dict(status="unknown", cash=None, realized=None, remaining=None))
        for key, value in reference.items():
            exact(result[key], value, (name, key))
        checked[name] = dict(status=result["status"], reason=result["reason"])

    for label in ("full_win", "split_win", "partial", "fee_loss", "held_rent",
                  "deposit_loss", "exit_refused", "exit_quote"):
        test(label, bundle(cases[label], expected[label]["remaining"]), label)
    base = bundle(cases["split_win"], 0)
    for location in ("observation", "check", "entry_link", "exit_0", "exit_1"):
        for key, value in base["reference"].items():
            for action in ("absent", "changed"):
                changed = deepcopy(base)
                if location.startswith("exit_"):
                    record = changed["exit_links"][int(location[-1])]["origin"]
                elif location == "entry_link":
                    record = changed[location]["origin"]
                else:
                    record = changed[location]
                if action == "absent":
                    del record[key]
                else:
                    record[key] = 8 if key == "decimals" else value + "-other"
                test(f"{location}_{key}_{action}", changed)
    reused = deepcopy(base)
    reused["exit_links"][1]["transaction"] = reused["exit_links"][0]["transaction"]
    test("two_fills_one_fee_reference", reused)
    test("reordered_exits", dict(base, exit_links=list(reversed(base["exit_links"]))))
    test("omitted_link", dict(base, exit_links=base["exit_links"][:-1]))
    test("hidden_units", dict(base, ending_units=1))
    test("missing_units", dict(base, ending_units=None))
    test("boolean_units", dict(base, ending_units=False))
    return dict(synthetic=True, example=base, passed=len(checked), results=checked)


def build():
    cases, expected = examples()
    exact(set(cases), set(expected), "case names")
    outcomes = {}
    for key, case in cases.items():
        result = evaluate(deepcopy(case))
        for field, value in expected[key].items():
            exact(result[field], value, (key, field))
        if result["status"] in ("win", "loss", "flat", "open"):
            filled = [row for row in case["exits"] if row["kind"] == "fill"]
            fees = sum(row["gross"] // 200 for row in [case["entry"], *filled])
            network = 3_000_000 * (1 + len(filled))
            exact(result["platform"], fees, key + " explicit platform charges")
            exact(result["network"], network, key + " per-transaction network charges")
            cash = (case["opening"] - 620_000_000 - fees - network - case["rent_locked"]
                    + case["rent_returned"] + case["deposit"]
                    + sum(row["gross"] for row in filled))
            exact(result["cash"], cash, key + " independent gross-based balance")
        outcomes[key] = result
    exact(outcomes["full_win"]["cash"] - outcomes["split_win"]["cash"],
          3_000_000, "extra network payment")
    exact(outcomes["deposit_loss"]["realized"], outcomes["fee_loss"]["realized"],
          "deposit changes only cash")
    exact(outcomes["held_rent"]["spendable_change"], -27_618_500, "unreleased reserve")
    exact(outcomes["late_no"]["trace"]["ballot"]["tenth_ms"], 2200, "late non-yes")
    exact(outcomes["expired"]["trace"]["quote"]["age_ms"], 3001, "age at last check")
    bound = links(cases, expected)
    output = {"fixtures.json": cases, "Results.json": outcomes,
              "Bindings.json": bound, "Published.json": screen()}
    encoded = {path: (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode()
               for path, obj in output.items()}
    files = ("Plan.md", "Binding-plan.md", "reconcile.py", "binding.py", "published.py",
             "verify.py", "examples.py", "quantity/ledger.py", "quantity/Checks.json",
             "cost_boundary/cash.py", "cost_boundary/Receipt.json", "quote_age/check.py",
             "quote_age/Synthetic.json", "execution_critic/Run-1.json",
             "execution_critic/Stress-1.json", "execution_critic/Links-1.json")
    inputs = {name: sha256((HERE / name).read_bytes()).hexdigest() for name in files}
    critic = {}
    for name in ("Run-1", "Stress-1", "Links-1"):
        review = json.loads((HERE / "execution_critic" / (name + ".json")).read_bytes())
        exact(review["tests"], review["passed"], name + " independent challenge")
        critic[name] = review["passed"]
    key_rows = ("full_win", "split_win", "partial", "fee_loss", "deposit_loss",
                "held_rent", "exit_quote", "expired", "refused", "unknown_submission")
    summary = dict(
        task="PIP-162", date_utc="2026-12-28", python=sys.version.split()[0],
        purpose="Synthetic reconciliation only. The public aggregates are separate.",
        independent_challenges=critic, named_cases=len(cases), binding_cases=bound["passed"],
        synthetic_case_statuses=Counter(row["status"] for row in outcomes.values()),
        money_unit="USD 0.000000001", real_trades_in_test=0,
        selections={key: {field: outcomes[key][field] for field in (
            "status", "reason", "cash", "realized", "remaining", "rent_held", "spendable_change")}
                    for key in key_rows},
        sha256={**inputs, **{name: sha256(content).hexdigest() for name, content in encoded.items()}},
    )
    encoded["Receipt.json"] = (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode()
    return encoded


def main():
    if sys.argv[1:] not in ([], ["--record"]) or sys.version_info[:2] != (3, 12):
        raise SystemExit("Run with Python 3.12, no arguments for verification.")
    for script, *args in (("quantity/check.py",), ("cost_boundary/receipt.py",),
                          ("quote_age/test.py",), ("execution_critic/review.py", "--verify", "1"),
                          ("execution_critic/stress.py", "--verify", "1"),
                          ("execution_critic/links.py", "--verify", "1")):
        subprocess.run([sys.executable, "-I", "-S", "-B", str(HERE / script), *args], check=True)
    encoded = build()
    if sys.argv[1:]:
        if any((HERE / name).exists() for name in encoded):
            raise SystemExit("Retain existing evidence. Use a new directory for revisions.")
        for name, content in encoded.items():
            with (HERE / name).open("xb") as target:
                target.write(content)
    for name, content in encoded.items():
        if (HERE / name).read_bytes() != content:
            raise SystemExit(f"{name} changed. Preserve the original and investigate.")
    receipt = json.loads(encoded["Receipt.json"])
    print("PIP-162 reproduced", receipt["named_cases"], "cases and", receipt["binding_cases"],
          "binding checks. Synthetic status counts:", receipt["synthetic_case_statuses"])


if __name__ == "__main__":
    main()
