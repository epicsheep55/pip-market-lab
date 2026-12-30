"""Retrospective only. Check the two closed archives separately without importing a reader."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

if sys.version_info[:2] != (3, 12) or not (
    sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and __debug__
):
    raise SystemExit("Use Python 3.12 -B -I -S")

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / "live33" / "fixed" / "operator"


def verify(native):
    folder = SOURCE / ("sixty" if native else "study")
    manifest = folder / ("ObservedHashes.json" if native else "Seals.json")
    digest = json.loads(manifest.read_bytes())
    stream = {}
    assert len(digest) == (18 if native else 6)
    for name, expected in digest.items():
        assert Path(name).name == name and name.endswith(".json")
        data = (folder / "one" / name).read_bytes()
        assert sha256(data).hexdigest() == expected
        stream[name] = json.loads(data)
    profile = stream["Research.json"]["profile"]
    if native:
        assert sha256((folder / "v4.py").read_bytes()).hexdigest() == stream["Research.json"]["code"]
    assert (profile["equity"], profile["cash"]) == ((8, 7.4) if native else (10, 10))
    assert profile["reference_only"] and not profile["authorized"]
    details = stream["Detail.json"]
    assert details["authorization"] is False
    cycles = stream["Observations.json"]["cycles"]
    assert [c["position"] for c in cycles] == list(range(1, 13))
    assert cycles == [c for i in range(1, 4) for c in stream[f"Round{i}.json"]["cycles"]]
    diagnostics = {(d["position"], d["slot"]): d for d in details["diagnostics"]}
    assert len(diagnostics) == len(details["diagnostics"]) == 36
    rows = []
    seen = set()
    previous_digest = digest["Research.json"]
    previous_review = 0
    for cycle in cycles:
        p = cycle["position"]
        assert previous_review < cycle["screen_us"] <= cycle["review_us"]
        previous_review = cycle["review_us"]
        assert [r["slot"] for r in cycle["rows"]] == [1, 2, 3]
        if native:
            name = f"Cut{p:02}.json"
            cut = stream[name]
            assert cut["position"] == p and cut["previous"] == previous_digest
            assert cut["assigned_slots"] == cycle["assigned_slots"]
            assert len(cut["original"]) == 3
            assert cut["enrolled_us"] == cycle["enrolled_us"]
            assert cycle["screen_us"] <= cut["enrolled_us"] <= cycle["review_us"]
            if p == 7:
                assert not cut["assigned_slots"]
                assert cut["enrolled_us"] == 1798644683732274 and cycle["review_us"] == 1798644683742297
            previous_digest = digest[name]
        for row in cycle["rows"]:
            s = row["slot"]
            d = diagnostics[p, s]
            v = d["votes"]
            assert len(v) == 12 and sum(v.values()) == d["yes"] and not d["faults"]
            assert not v["MACRO_CHIEF"] and d["yes"] <= 2
            assert row["selected"] and not row["started"]
            if native:
                item = cut["original"][s - 1]
                assert item["original"] == {**row, "attempt": None}
                assert "chart_ready" not in item["inputs"]
                assert all(d[k] == val for k, val in item["inputs"].items())
                assert item["inputs"]["target_8"] == row["amount"]
            if row["coin"] in seen:
                assert d["reason"] == "repeat" and row["preflight"] is None
                assert row["attempt"] is None and d["yes"] == 0
                continue
            seen.add(row["coin"])
            assert d["reason"] != "repeat"
            flags = d["flags"]
            assert flags["report"] and flags["safety"] == (not d["rug"])
            supported = flags["safety"] and flags["recent_sale"]
            assert v["RUG_GUARD"] == supported and v["MIGRATION"] == flags["migration"]
            assert d["yes"] == int(supported) + int(flags["migration"])
            assert (d["reason"] == "assigned") == row["preflight"] == bool(row["attempt"])
            result = {
                "screen_slot": f"{p}.{s}", "first_reason": d["reason"],
                "rug_labels": d["rug"], "macro_observed": d["macro_observed"],
                "rug_yes": v["RUG_GUARD"], "macro_yes": v["MACRO_CHIEF"],
                "chart_ready": d["chart_ready"], "nominal_micro": row["amount"],
                "attempt_stop": (row["attempt"] or {}).get("reason")
            }
            if native:
                f = d["features"]
                assert f["whale_wallets"] is None
                result["depth_at_least_50000"] = f["liquidity_usd"] >= 50000
                assert d["macro_observed"] == flags["macro"]
                if d["reason"].startswith("issuer_"):
                    assert not any(flags[k] for k in ("macro", "migration", "recent_sale", "tape_checked"))
                    assert all(f[k] is None for k in ("btc_change_pct", "sol_change_pct", "volatility_pct"))
                    assert not supported and row["amount"] == 400000
            rows.append(result)
    return {"firsts": rows, "repeats": 36 - len(rows),
            "manifest_sha256": sha256(manifest.read_bytes()).hexdigest()}


native = verify(True)
reference = verify(False)
firsts = native["firsts"]
issuer = [r for r in firsts if r["first_reason"].startswith("issuer_")]
unflagged = [r for r in issuer if not r["rug_labels"]]
deep = [r for r in unflagged if r["depth_at_least_50000"]]
assert len(firsts) == 11 and len(issuer) == 5 and len(unflagged) == 4
assert [r["screen_slot"] for r in issuer] == ["1.2", "2.3", "3.3", "7.1", "8.1"]
assert [r["screen_slot"] for r in unflagged] == ["2.3", "3.3", "7.1", "8.1"]
assert [r["screen_slot"] for r in deep] == ["2.3", "3.3", "7.1"]
assert [r["screen_slot"] for r in deep if r["chart_ready"]] == ["7.1"]
assert [r["screen_slot"] for r in issuer if r["rug_labels"]] == ["1.2"]
assert Counter(l for r in firsts for l in r["rug_labels"]) == {
    "contract_refused": 2, "largest_refused": 1, "lp_lock_refused": 1}
assert [r["screen_slot"] for r in firsts if r["rug_yes"]] == ["1.1", "4.2", "4.3", "8.3"]
assert sum(bool(r["attempt_stop"]) for r in firsts) == 3
assert len(reference["firsts"]) == 8
assert sum(r["rug_yes"] for r in reference["firsts"]) == 5
assert sum(bool(r["attempt_stop"]) for r in reference["firsts"]) == 5
receipt = json.dumps({"native_8": native, "reference_10": reference}, indent=2) + "\n"
if sys.argv[1:] == ["save"]:
    with (HERE / "Audit.json").open("x", encoding="utf-8", newline="\n") as out:
        out.write(receipt)
else:
    assert len(sys.argv) == 1 and receipt == (HERE / "Audit.json").read_text(encoding="utf-8")
print("24 files verified. Native issuer holds 5, no explicit Rug flag 4, depth threshold 3, chart ready 1. Neither study has a Macro YES.")
