"""PIP-461. Bounded, read-only reproduction on archived sources. Python 3.12 -B -I -S."""
from email.utils import formatdate
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

HERE = Path(__file__).resolve().parent


def tool(name):
    return runpy.run_path(str(HERE/(name+".py")))


def inventory():
    if not __debug__ or not sys.dont_write_bytecode or sys.version_info[:2] != (3,12):
        raise RuntimeError("use Python 3.12 -B -I -S")
    owners = json.loads((HERE/"Owners.json").read_bytes())
    assert len(owners) == 3 and {r["id"] for r in owners} == {"execution","critic","stop_gap"}
    assert len({r["task"] for r in owners}) == len({r["file"] for r in owners}) == 3
    assert all((HERE/r["file"]).is_file() and set(r) == {"id","task","file"} for r in owners)
    files = list(HERE.glob("*.py")) + list(HERE.glob("*.diff"))
    for folder in ("critic", "stop_gap"):
        files += list((HERE/folder).glob("*.py"))
    files += [HERE/n for n in ("Pair.json","Owners.json","Handoffs.md")]
    return {f.relative_to(HERE).as_posix():sha256(f.read_bytes()).hexdigest() for f in sorted(set(files))}


def build(pins):
    assert pins["Pair.json"] == "761607a7db0b0d06b1eec72a24ced0b36bff0958a802e07950c72d7c0b6cf1c9"
    s = tool("shadow")
    body = s["B"]
    h = body["H"]
    r = h["R"]
    cases, extended, shadow = h["run"],body["make_runner"](),s["constrained_run"]
    assert json.loads((HERE/"Pair.json").read_bytes()) == r["pair_control"]()
    for name, env in (("header_trial",h), ("body_trial",body)):
        assert (HERE/(name+".diff")).read_text(encoding="utf-8") == env["diff"]()
    header = tool("critic/header")
    critique = dict(
        impact=tool("critic/audit")["check"](),
        percentage=tool("critic/percent")["check"](r["fixture"],r["challenge"]),
        encoding=header["check"](h["repaired"]),
        emitted=header["check_patch"](h["source"],h["repaired"],cases),
        first_failure=header["cross_layer"](cases),
        both_legs=tool("critic/conflict")["check"](cases,extended,shadow))
    timing = {name:tool("stop_gap/"+name)["check"]() for name in
              ("audit","headers","freshness","queue","carry","date")}
    assert timing["audit"]["pins"]["entry_quotes.py"] == r["PINS"]["data/entry_quotes.py"]
    assert timing["date"]["additional_holds"] == 6
    # Negative control on the exact Date parser that passed the earlier recheck.
    for side in (0,1):
        stamp = h["T"] + side*2
        good = formatdate(stamp,usegmt=True)
        stale = formatdate(stamp-60,usegmt=True)
        for date in (good,good+" , "+stale,good+" (extra)",good[:-3]+"+0000"):
            changes = {side:{"headers":{"content-encoding":"Identity","date":date}}}
            assert extended(True,changes)[2]
            assert shadow(True,changes)[2] is (date == good)
    return dict(task="PIP-461",contributors=3,source_at_audit=r["PINS"],file_sha256=pins,
                route=r["check"](),case_only=h["check"](),body_end=body["check"](),
                pair_shadow=s["check"](),date_comparison=dict(canonical_kept=2, ambiguous_or_noncanonical_held=6),
                timing=timing, independent=critique, observed_provider_occurrences=None,
                recommendation="No live relaxation from synthetic compatibility checks.",
                live_authority=False,installed_edits=0,external_requests=0,verified_trades=0)


if __name__ == "__main__":
    inventory_receipt = inventory()
    saved = json.loads((HERE/"Result.json").read_bytes())
    assert saved["file_sha256"] == inventory_receipt
    result = build(inventory_receipt)
    assert json.dumps(result,sort_keys=True) == json.dumps(saved,sort_keys=True)
    followup = runpy.run_path(str(HERE/"next"/"verify.py"))["verify"]()
    print(json.dumps({"task":result["task"],"disproof":result["independent"]["both_legs"],
                      "eof_candidate":followup["suite"],
                      "real_requests":result["external_requests"],"verified_trades":result["verified_trades"]}))
