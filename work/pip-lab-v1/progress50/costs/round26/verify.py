"""Exercise the released Evidence reader on synthetic data only. No published status."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent


def refused(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("Unacceptable input was exported")


def main():
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and
            sys.flags.no_site and sys.dont_write_bytecode and sys.argv[1:] in ([], ["save"])):
        raise SystemExit("Use Python 3.12 -B -I -S verify.py [save]")
    code = run_path(str(HERE / "adapter.py"))
    adapt, sample = code["adapt"], code["sample"]
    sys.path.insert(0, str(code["EVIDENCE"]))
    import engine
    assert Path(engine.__file__).resolve() == code["EVIDENCE"] / "engine.py"
    count = run_path(str(HERE / "separation/challenge.py"))["challenge"](adapt, sample)
    assert count == 24
    for seconds in range(13):
        p = sample()
        p["role"] = "indicative"
        buy, sale, refund = p["events"]
        sale["at"] = refund["at"] = buy["at"] + seconds
        output = adapt(p)
        assert output["case"] is None and output["status"] == "held" and output["cash"] == 8_000_000
    for field, value in (("synthetic", False), ("synthetic", 1), ("as_of", 1_800_000_000.5)):
        refused(adapt, dict(sample(), **{field: value}))
    bad = sample()
    bad["events"][0]["fees"]["network"] = 301.0
    refused(adapt, bad)

    saved = {}
    for label in ("closed", "held", "open", "stop"):
        packet = sample()
        buy, sale, refund = packet["events"]
        if label == "held":
            packet["events"].pop()
        elif label == "open":
            packet.update(role="missing", events=[buy, dict(id="gap", at=sale["at"],
                          kind="missing", asset=buy["asset"])])
        elif label == "stop":
            packet.update(role="stop", stop_at=buy["at"]+1723)
            sale["at"] = refund["at"] = packet["stop_at"]
        before = deepcopy(packet)
        out = adapt(packet)
        assert packet == before and out["synthetic"] and not out["live_authority"] and not out["verified_trades"]
        if label in ("closed", "held"):
            saved[label] = dict(packet=packet, result=out)
        if label == "held":
            assert out["case"] is None and out["cash"] == 7_874_499 and out["reserved"] == 117_999
            continue
        case = out["case"]
        assert all(case[k] == [False]*4 for k in ("market", "candidate_rule", "challenges"))
        report = engine.exercise(case)
        assert report["synthetic"] is True and report["verified_trades"] == 0 and not report["live_authority"]
        assert report["record"]["cash"] == out["cash"] and all(not s["gone"] for s in report["steps"])
        row, = case["rows"]
        items = case["receipts"][row["costs_ref"]]["items"]
        assert len({v["source"] for v in items.values()}) == len(items)
        if label == "open":
            assert report["record"]["open"] == 1 and row["after"] == row["after_entry"] == 7_380_000
            assert row["review_ref"] is None and row["exit_ref"] is None and row["exit"] is None
        else:
            assert report["record"]["completed"] == 1 and row["after"] == 7_992_498
            assert out["net"] == -7_502 and out["reserved"] == 0
            # Same aggregate, wrong allocation. Arithmetic must reject even before hashing.
            changed = deepcopy(items)
            changed["setup"]["amount"] -= 1
            changed["entry_fee"]["amount"] += 1
            refused(code["verify"], packet, row, changed)
            stale = deepcopy(case)
            stale["receipts"][row["costs_ref"]]["items"]["entry_fee"]["source"] = items["setup"]["source"]
            refused(engine.exercise, stale)
    raw = (json.dumps(dict(synthetic=True, verified_trades=0, live_authority=False, examples=saved),
                      sort_keys=True, indent=2) + "\n").encode("ascii")
    target = HERE / "Handoff.json"
    if sys.argv[1:]:
        with target.open("xb") as stream:
            stream.write(raw)
    assert raw == target.read_bytes()
    print(count, "independent challenges, 13 indicative seconds, timed, stop, open and held verified")
    print(sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
