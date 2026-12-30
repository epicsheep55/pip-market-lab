"""Test the complete approved vocabulary on both public output layers."""
from pathlib import Path
import json
import runpy

HERE = Path(__file__).resolve().parent
A = runpy.run_path(str(HERE / "adapter.py"))
A["originals"]()
PUB = runpy.run_path(str(HERE.parent / "public_fields.py"))
M = PUB["MATRIX"]
NOW = M["NOW"]


def records():
    sample = PUB["sample"]
    record = sample()
    record["run_id"] = "different"
    yield "pending", record
    record = sample()
    record["at"] = record["quote_monitor"]["at"] = NOW - 150
    record["scans"][0]["at"] = NOW - 151
    yield "stale", record
    record = sample(True)
    record["quote_monitor"]["cycle"] = 7
    yield "invalid", record
    record = sample()
    record.update(scans=[], feed_outages=1)
    record["quote_monitor"].update(requested=0, failed=0)
    yield "no_candidates", record
    for name, label in (("skipped", "Quote deferred · required Sniper chart check failed"),
                        ("safety_skipped", "Quote skipped after a failed safety check")):
        record = sample()
        record["scans"][0]["quote_status"] = label
        record["quote_monitor"].update(skipped=1, requested=0, failed=0)
        yield name, record
    yield "failed", sample()
    record = sample(True)
    record["quote_monitor"]["fresh_until"] = NOW - 0.5
    yield "expired", record
    yield "recent", sample(True)
    for name, suffix in (("legacy_recent", ""), ("legacy_unverified", PUB["MARK"])):
        record = sample()
        del record["quote_monitor"]
        row = record["scans"][0]
        del row["quote_status"], row["quote_coverage"]
        record["sources"]["Jupiter"] = "1/3 USD marks · two-way quote" + suffix
        yield name, record


def check(env):
    rows = []
    for wanted, record in records():
        record["sources"]["Entry/exit"] = {"raw": PUB["DETAIL"]}
        record["sources"]["GMGN"] = "timeout / " + PUB["DETAIL"]
        record["diagnostic"] = [{"note": PUB["MARK"]}]

        def read():
            return M["report"](env, record)

        direct = read()
        wire, decoded = PUB["serialize"](read)
        for data in (direct, decoded):
            PUB["allowlist"](data, {"jupiter_quote_state": A["state_ok"]})
        A["require"](direct == decoded, "envelope changed health")
        wire_size = len(PUB["encoded"](wire))
        A["require"](wire_size <= 3072, "envelope budget")
        rows.append(dict(wanted=wanted, observed=direct["jupiter_quote_state"],
                         expected_quote=wanted in {"recent", "legacy_recent"},
                         actual_quote=direct["jupiter_recent_quotes"], wire_bytes=wire_size))
    A["require"]({r["wanted"] for r in rows} == A["VOCAB"] and len(rows) == 11, "vocabulary size")
    return rows


def run(validator_source, health_source, oracle=None):
    _, env = A["build"](validator_source, health_source, M, oracle)
    return check(env)


def verify_oracle():
    oracle = runpy.run_path(str(HERE / "oracle_only.py"))["oracle"]
    rows = run(None, A["bounded"](HERE / "Consumer1.txt"), oracle)
    A["require"](rows == json.loads((HERE / "OracleLabels.json").read_text("utf-8")), "oracle drift")
    return len(rows)


if __name__ == "__main__":
    print(verify_oracle())
