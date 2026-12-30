"""Read-only by default. Reconcile illustrative paper events and the saved quote hold."""
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
STEPS = HERE.parents[1] / "steps"
PINS = {
    "initial.json": "3b269a27853fffb7a643fd5da6829a008828dc052e4990f34f34f6d48d2ecace",
    "back.json": "be0d81b57d70780264bb0307f3f5a8c7f90bfa275c5d6813ea011b89cfe28182",
    "Filtered.json": "a29b5954cc5f924e810f251bd4cd500b37928fcc8116c9d0e04896cab3efda4e",
}
simulate = run_path(str(HERE / "ledger.py"))["simulate"]


def archived():
    records = []
    for name, pin in PINS.items():
        raw = (STEPS / name).read_bytes()
        assert sha256(raw).hexdigest() == pin
        records.append(json.loads(raw))
    first, back, separate = records
    assert first["input_units"] == 500_000 and first["minimum"] == back["input_units"]
    assert first["output_mint"] == back["input_mint"] and first["input_mint"] == back["output_mint"]
    assert not first["transaction"] and not back["transaction"] and not back["allowed_labels"]
    assert separate["fees_known"] is False and separate["both_screens"] is False
    # Only test refusal. Do not post either quote as a fill or merge the separate filtered pair.
    start = int(datetime.fromisoformat(first["finish"]).timestamp())
    probe = dict(kind="buy", id="quote", asset="RAY", at=start, units=first["minimum"],
                 principal=first["input_units"], rent=None, fees=None)
    held = simulate([probe])
    assert held["cash"] == 8_000_000 and held["open"] is None and held["held"] == 1
    assert held["rows"][0]["status"] == "unknown" and not held["complete"]
    return dict(sources=PINS, minimum_units=first["minimum"], reverse_minimum=back["minimum"],
                quote_gap_before_unverified_costs=back["minimum"]-first["input_units"],
                separate_filtered_fees_known=separate["fees_known"], postings=0)


def audit(events):
    before = deepcopy(events)
    result = simulate(events)
    assert before == events and len(result["rows"]) == len(events)
    cash, reserved, net, fees, units = 8_000_000, 0, 0, 0, 0
    for e, row in zip(events, result["rows"], strict=True):
        assert row["event"] == e and row["event"] is not e
        assert (row["id"], row["kind"], row["at"]) == (e["id"], e["kind"], e["at"])
        assert row["before"] == cash
        change = row["proceeds"] + row["refund"] - row["principal"] - row["rent"] - row["fee"]
        assert row["cash_change"] == change
        cash += change
        reserved += row["rent"] - row["refund"]
        fees += row["fee"]
        net += row["net_change"]
        if row["status"] == "bought":
            units += e["units"]
        if row["status"] in ("sold", "partial"):
            assert e["minimum"] == row["proceeds"]
            units -= e["units"]
        assert units == (row["open"] or {}).get("units", 0)
        assert (cash, reserved, net) == (row["cash"], row["reserved"], row["net"])
        assert cash + reserved + (row["open"] or {}).get("basis", 0) == 8_000_000 + net
    assert (cash, reserved, net, fees) == tuple(result[k] for k in ("cash", "reserved", "net", "fees"))
    assert simulate(before) == result
    return result


def examples():
    f = dict(network=400, priority=100, setup=0, other=0)
    b = dict(kind="buy", id="b", asset="TEST", at=100, units=7, principal=500_000,
             fees=dict(network=315, priority=85, setup=1_600, other=0), rent=118_000)
    s = dict(kind="sell", id="s", asset="TEST", at=200, units=7, minimum=495_000, fees=f)
    r = dict(kind="refund", id="r", buy_id="b", amount=118_000, at=201)
    miss = dict(kind="missing", id="gap", at=199, asset="TEST")
    attempt = dict(kind="failed", id="attempt", at=180, side="sell", asset="TEST",
                   fees=dict(f, priority=0))
    loss = audit([b, s, r])
    assert [row["cash"] for row in loss["rows"]] == [7_380_000, 7_874_500, 7_992_500]
    assert loss["fees"] == 2_500 and loss["net"] == -7_500 and loss["complete"]
    assert [row["net_change"] for row in loss["rows"]] == [0, -7_500, 0]
    split = audit([b, dict(s, id="part", at=150, units=2, minimum=159_500), attempt,
                   dict(s, units=5, minimum=360_000), r])
    assert split["fees"] == 3_400 and split["cash"] == 8_016_100 and split["net"] == 16_100
    assert split["rows"][1]["open"]["basis"] == 358_572 and split["complete"]
    gap = audit([b, miss, dict(s, minimum=1_000_000), r])
    assert [row["status"] for row in gap["rows"]] == ["bought", "missing", "frozen", "frozen"]
    assert gap["cash"] == 7_380_000 and gap["open"]["units"] == 7 and not gap["complete"]
    return {"closed_loss": loss, "partial_with_failure": split, "missing_exit": gap}


def extra_cases():
    f = dict(network=0, priority=0, setup=0, other=0)
    b = dict(kind="buy", id="b", asset="TEST", at=100, units=7, principal=500_000, fees=f, rent=0)
    s = dict(kind="sell", id="s", asset="TEST", at=200, units=7, minimum=495_000, fees=f)
    cases = [
        ([dict(b, principal=499_999)], "principal"),
        ([dict(b, rent=120_001)], "cap"),
        ([dict(b, rent=None)], "unknown"),
        ([dict(b, fees={})], "unknown"),
        ([{k: v for k, v in b.items() if k != "fees"}], "unknown"),
        ([dict(b, units=None)], "unknown"),
        ([b, dict(s, minimum=None)], "missing"),
        ([b, dict(s, minimum=0)], "missing"),
        ([b, dict(s, asset="OTHER")], "mismatch"),
        ([b, dict(s, units=8)], "oversell"),
        ([b, dict(s, at=100)], "time"),
        ([s], "absent"),
        ([b, dict(b, id="repeat")], "busy"),
        ([dict(kind="failed", id="f", asset="TEST", at=99, side="buy",
               fees=dict(f, network=dict(units=1, denomination="lamports", included=True)))], "unknown"),
    ]
    for events, expected in cases:
        state = audit(events)
        assert not state["complete"] and state["rows"][-1]["status"] == expected
        assert state["rows"][-1]["cash_change"] == 0
    # A single timestamp can contain two actual partial sales of an earlier purchase.
    together = audit([b, dict(s, units=1, minimum=1, id="one"), dict(s, units=6)])
    assert together["complete"] and together["cash"] == 7_995_001
    assert audit([])["complete"] is False
    return len(cases) + 2


def main():
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
            and sys.flags.no_site and sys.dont_write_bytecode and sys.argv[1:] in ([], ["save"])):
        raise SystemExit("Use Python 3.12 -B -I -S verify.py [save]")
    tests = sorted(HERE.glob("*/test.py"))
    assert len(tests) == 7
    for test in tests:
        report = subprocess.run([sys.executable, "-B", "-I", "-S", str(test)],
                                capture_output=True, text=True)
        if report.returncode:
            raise AssertionError(report.stdout + report.stderr)
        print(test.parent.name, (report.stdout or report.stderr).strip().splitlines()[-1])
    checks = {owner: run_path(str(HERE / path))[function](simulate) for owner, path, function in (
        ("separation", "separation/check.py", "check"), ("critic", "critic/challenge.py", "challenge"))}
    assert checks == {"separation": 31, "critic": 21}
    receipt = dict(unit="micro-USDC", archived_hold=archived(), synthetic=examples(),
                   independent_cases=checks, additional_cases=extra_cases())
    raw = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode("ascii")
    output = HERE / "Examples.json"
    if sys.argv[1:]:
        with output.open("xb") as f:
            f.write(raw)
    assert raw == output.read_bytes()
    print("Independent", checks, "additional", receipt["additional_cases"], "examples", len(receipt["synthetic"]))
    print("Verified", sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
