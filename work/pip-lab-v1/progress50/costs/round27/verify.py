"""Recheck synthetic Costs examples against the separate Evidence reader."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
SUPPLEMENT = HERE.parents[1] / "evidence/round27/supplement.py"
MODULES = {
    "breadth/conserve": ("check", 23), "churn/malformed": ("challenge", 17),
    "critic/challenge": ("challenge", 11), "distance/deferred": ("verify", 9),
    "efficiency/split": ("check", 7), "impulse/units": ("challenge", 17),
    "range_room/installments": ("challenge", 6), "reversal/open_lot": ("challenge", 11),
    "separation/link": ("check", 10),
}


def refused(f, argument):
    try:
        f(argument)
    except ValueError as error:
        return str(error)
    raise AssertionError("Unexpectedly accepted incompatible data")


def guards(adapt, sample, exercise):
    first = HERE / "Before-guards.txt"
    assert sha256(first.read_bytes()).hexdigest() == "d3dbe87c8dd38a7055dde6d4fc978515b740472e0ba2b9e05d7117448df35d5a"
    initial = run_path(str(first))["adapt"]
    low, repeated = sample(), sample()
    low["events"][1]["minimum"] = 501
    repeated["events"][2]["id"] = repeated["signal"]["id"]
    for key, packet in (("negative proceeds", low), ("duplicate identifier", repeated)):
        print(key, "old reader refusal", refused(exercise, initial(packet)["envelope"]))
        print(key, "new adapter refusal", refused(adapt, packet))


def scenarios(sample):
    month = run_path(str(HERE / "distance/deferred.py"))["example"](sample)
    yield "month_boundary", month
    part = deepcopy(month)
    part["events"].pop()
    yield "partial", part
    unpaid = deepcopy(part)
    unpaid["events"].pop()
    unpaid["due_at"] = None
    yield "no_return", unpaid
    same = sample()
    same["events"][2]["at"] = same["events"][1]["at"]
    yield "same_second", same
    zero = sample()
    zero["events"][1]["minimum"] = 502
    yield "zero_net_proceeds", zero
    gap = sample()
    buy, sale = gap["events"][:2]
    gap.update(role="missing", due_at=None, events=[buy, dict(kind="missing", id="gap",
               at=sale["at"], asset=buy["asset"])])
    yield "open", gap
    no_rent = sample()
    no_rent["events"][0]["rent"] = 0
    no_rent["events"].pop()
    no_rent["due_at"] = None
    yield "no_deposit", no_rent


def compare(adapt, sample, exercise):
    saved, controls = {}, {}
    for key, packet in scenarios(sample):
        original = deepcopy(packet)
        state = adapt(packet)
        report = exercise(deepcopy(state["envelope"]))
        assert original == packet
        for obj in (state, report):
            assert obj["synthetic"] is True and obj["live_authority"] is False and obj["verified_trades"] == 0
        for field in ("cash", "reserved", "returned", "held"):
            assert type(report[field]) is type(state[field]) and report[field] == state[field], (key, field)
        row, = state["envelope"]["case"]["rows"]
        opened = row["status"] == "open"
        assert (report["open"], report["completed"]) == (int(opened), int(not opened))
        assert report["refunds"] == len(state["envelope"]["refunds"])
        assert report["outstanding"] == (8_000_000-row["after_entry"] if opened else 0)
        assert row["after"] + state["returned"] == state["cash"]
        if key == "month_boundary":
            jan, feb = report["months"]
            assert (jan["closing_cash"], jan["closing_refundable"]) == (7_874_499, 117_999)
            assert (feb["opening_cash"], feb["refunds"], feb["closing_cash"]) == (7_874_499, 117_999, 7_992_498)
            assert state["net"] == -7_502
            saved.update(packet=packet, result=state, dated_events=report["events"], months=report["months"])
        if key in ("partial", "no_return"):
            assert row == saved["result"]["envelope"]["case"]["rows"][0]
        controls[key] = {k: state[k] for k in ("cash", "reserved", "returned", "fees", "net", "held")}
        controls[key]["sale_row_after"] = row["after"] if not opened else None
        print(key, state["cash"], state["reserved"], state["net"], state["held"])
    return saved, controls


def main():
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and
            sys.flags.no_site and sys.dont_write_bytecode and sys.argv[1:] in ([], ["save"])):
        raise SystemExit("Use Python 3.12 -B -I -S verify.py [save]")
    api = run_path(str(HERE / "adapter.py"))
    adapt, sample = api["adapt"], api["sample"]
    for module, (name, expected) in MODULES.items():
        f = run_path(str(HERE / (module + ".py")))[name]
        count = f() if name == "check" else f(adapt, sample)
        assert count == expected, (module, count)
        print(module, count)
    assert sha256(SUPPLEMENT.read_bytes()).hexdigest() == "73b401d0754e23f462d24a3e6bf9c165c3b3fcc569249ef0bd9920e9db3f0a03"
    exercise = run_path(str(SUPPLEMENT))["exercise"]
    guards(adapt, sample, exercise)
    saved, controls = compare(adapt, sample, exercise)
    bundle = dict(synthetic=True, verified_trades=0, live_authority=False,
                  unit="micro-USDC", month_boundary=saved, comparison=controls)
    raw = (json.dumps(bundle, sort_keys=True, indent=2) + "\n").encode("ascii")
    target = HERE / "Returns.json"
    if sys.argv[1:]:
        with target.open("xb") as f:
            f.write(raw)
    assert target.read_bytes() == raw
    print(sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
