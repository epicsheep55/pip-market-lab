"""Follow-up to the nine-minute negative control. Consistent prior safety readings."""
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys


HERE = Path(__file__).resolve().parent
LEAD = HERE / "challenge.py"
FIELDS = {"largest_pct": 100000, "top10_pct": 400000, "lp_locked_pct": 990000}


def main():
    if sha256(LEAD.read_bytes()).hexdigest() != "af1787459c0d1d0abe5f4acc21ab4b7bef1f9eefc62364b68c2fefc526a9ed13":
        raise ValueError("The original probe changed")
    code = runpy.run_path(str(LEAD))
    check = code["check"]
    lib = code["load"]()
    env = lib["E"]
    records = []
    for field, bound in FIELDS.items():
        for delta in (-1, 0, 1):
            changes = {key: value / 10000 for key, value in FIELDS.items()}
            changes[field] = (bound + delta) / 10000
            ctx = code["context"](lib, changes)
            past = tuple(replace(p, top=40., largest=10.) for p in ctx.market.previous)
            ctx.market = replace(ctx.market, previous=past)
            check(ctx.token.age_minutes == 30 and env["usable"](ctx), "Inconsistent control")
            ballots = [lib["vote"](ctx, name) for name in env["AGENTS"]]
            decision = env["tally"](ballots)
            gate = lib["gate"](decision, ctx)
            reasons = {v["agent"]: v["reason"] for v in ballots}
            no = {v["agent"] for v in ballots if v["vote"] == "NO"}
            lock = field == "lp_locked_pct"
            refused = delta < 0 if lock else delta > 0
            expected = {"WHALE_TRACKER"}
            if refused:
                expected.add("RUG_GUARD")
                if lock:
                    expected.add("LIQUIDITY_WARDEN")
                check(f"{bound / 10000:.2f}%" in reasons["RUG_GUARD"], "Display changed")
            check(no == expected and not decision.faults and decision.yes == 12 - len(no),
                  (field, delta, no))
            check(bool(decision.vetoes) == refused and decision.approved == gate == (not refused),
                  "Unexpected decision")
            records.append(dict(field=field, share_pct=f"{changes[field]:.4f}",
                                prior_largest_pct="10.0000", prior_top_ten_pct="40.0000",
                                yes=decision.yes, no=sorted(no), strength=gate,
                                rug_reason=reasons["RUG_GUARD"], holder_reason=reasons["DEV_WATCHER"]))
    result = dict(scope="Synthetic risk predicates only. No new observation.",
                  source_sha256=code["digest"](Path(__file__).resolve()),
                  scope_sha256=code["digest"](HERE / "Followup.md"), cases=records)
    data = (json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode()
    out = HERE / "Limits.json"
    if sys.argv[1:] == ["write"]:
        with out.open("xb") as f:
            f.write(data)
    else:
        check(sys.argv[1:] in ([], ["verify"]) and data == out.read_bytes(), "Mismatch")
    print("Nine cases checked against exact integer safety limits. Three adverse displays tested.")


if __name__ == "__main__":
    main()
