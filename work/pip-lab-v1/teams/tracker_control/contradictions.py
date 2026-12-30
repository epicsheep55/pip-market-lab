"""Adversarial extension. Retain earlier probes and introduce strictly conserved inconsistencies."""
import asyncio
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import matrix
from matrix import fx, expect, digest


def assert_faithful(r, reference):
    names, loaded = fx.keys(reference, r.test_tables)
    pre, post = r.sim["preBalances"], r.sim["postBalances"]
    expect(len(names) == len(pre) == len(post) and len(names) == len(set(names)), "count")
    expect(sum(pre) - sum(post) == fx.f.FEE, "conservation")
    for j in range(len(names)):
        expect(reference.is_maybe_writable(j) or pre[j] == post[j], "baseline read-only change")
    for key, account in zip(r.test_addresses, r.after, strict=True):
        if key not in names:
            expect(account is None and key == r.test_addresses[-1], "unexpected missing key")
            continue
        j = names.index(key)
        expect(type(account["lamports"]) is int and post[j] == account["lamports"], "baseline account")
        prior = r.initial[r.test_keys.index(key)]
        expect(pre[j] == (prior["lamports"] if prior else 0), "baseline prior")
    return names, loaded


def contradict(r, reference, problem):
    """The payer, fee, total debit and tracker balance remain identical to the faithful control."""
    names, loaded = assert_faithful(r, reference)
    before, after = r.sim["preBalances"], r.sim["postBalances"]
    tracker = names.index(fx.tracker)
    original = after[0], after[tracker]
    pool = names.index(next(iter(r.route.candidate_pools)))
    expect(reference.is_maybe_writable(pool), "spare must be writable")
    if problem in ("static_readonly", "leg_readonly"):
        key = fx.f.USDC if problem == "static_readonly" else fx.route.address(86)
        j = names.index(key)
        expect(not reference.is_maybe_writable(j), "fixture key is writable")
        if problem == "static_readonly":
            expect(j < len(reference.account_keys), "static index moved")
        else:
            expect((key in loaded["readonly"]) == (tracker >= len(reference.account_keys)),
                   "fixture lookup layout changed")
        after[j] += 1
        after[pool] -= 1
    elif problem in ("input", "output", "wrapped", "paired_offset"):
        i = {"input": 1, "output": 2, "wrapped": 3, "paired_offset": 1}[problem]
        j = names.index(r.test_addresses[i])
        expect(reference.is_maybe_writable(j), "owner slot must be writable")
        after[j] += 1
        destination = names.index(r.test_addresses[2]) if problem == "paired_offset" else pool
        after[destination] -= 1
    elif problem == "bad_numeric_type":
        r.after[1]["lamports"] = float(r.after[1]["lamports"])
    elif problem == "missing_lamports":
        del r.after[2]["lamports"]
    elif problem == "missing_row":
        r.after[1] = None
    else:
        expect(problem == "control", "unknown perturbation")
    expect(min(after) >= 0 and sum(before) - sum(after) == fx.f.FEE, "perturbation conservation")
    expect(original == (after[0], after[tracker]), "payer or tracker changed")


async def compare(version):
    matrix.configure(version)
    seen, issues = [], []
    outcomes, positions = Counter(), Counter()
    for bridge in (False, True):
        for layout in ("none", "pool", "loaded", "split"):
            shape = "bridge" if bridge else "direct"
            reference = fx.setup(bridge, layout)
            msg = (await reference.prepare()).message
            fx.verify_reads(reference, False)
            problems = ["control", "static_readonly", "leg_readonly", "input", "output", "paired_offset",
                        "bad_numeric_type", "missing_lamports", "missing_row"] + (["wrapped"] if bridge else [])
            for prior, vector, label in (("absent", "gain", "tracker increase"),
                                        ("present", "same", "tracker unchanged"),
                                        ("absent", "omit_loaded", "tracker increase")):
                for problem in problems:
                    fixture = fx.setup(bridge, layout, prior)
                    matrix.alter(fixture, msg, prior, vector)
                    contradict(fixture, msg, problem)
                    try:
                        await fixture.prepare()
                    except fx.pf.PreflightError as exc:
                        actual = str(exc).removeprefix("Unexpected SOL movement (").removesuffix(")")
                    else:
                        raise AssertionError("previously refused trial accepted")
                    fx.verify_reads(fixture, True)
                    expected = "more" if version == "v2" or (version == "v4" and problem != "control") else label
                    if actual != expected:
                        issues.append([shape, layout, vector, problem, "different description"])
                    outcomes[actual if actual == expected else "unexpected"] += 1
                    positions[problem] += 1
                    seen.append([shape, layout, vector, problem, digest(json.dumps(fixture.calls, sort_keys=True).encode())])
    expect(not fx.DENIED, "attempted non-mock I/O")
    return dict(version=version, inputs=digest((HERE / "matrix.py").read_bytes()),
                fixtures=digest((HERE / "fixtures.py").read_bytes()), checker=digest(Path(__file__).read_bytes()),
                preflight_sha256=digest(Path(fx.pf.__file__).read_bytes()),
                refusals=len(seen), accepted=0, calls_and_decisions=digest(json.dumps(seen).encode()),
                interventions=dict(positions), results=dict(outcomes), differences=issues, external_calls=0)


if __name__ == "__main__":
    expect(sys.argv[1:] in (["v2"], ["v3"]), "expected v2 or v3")
    report = asyncio.run(compare(sys.argv[1]))
    print(json.dumps(report, indent=2, sort_keys=True))
    expect(not report["differences"], "unexpected classification")
