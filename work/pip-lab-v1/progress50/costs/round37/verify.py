"""PIP-358. Reproduce the archived static source checks and synthetic examples only."""
from collections import Counter
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT.parents[2] / "entry_clock/boundary3/scratch"
SOURCE = [
    "agents/common.py", "agents/proof.py", "live/admission.py", "live/book.py",
    "live/exchange.py", "live/ledger.py", "live/orders.py", "live/preflight.py",
    "live/recovery.py", "live/routes.py", "live/rpc.py", "live/session.py", "live/tokens.py",
]
RESEARCH = {
    "Plan.md": "50cfa99b32390b2f22e17aacfa96e2741d0d8d34a7b77b51fee0aa5a0c4110eb",
    "../../../teams/refund_test/README.md": "e8a8df58e4334a527e9322904d4cb7365fd85dbd5bf3f512046e0bed6f540046",
    "../../../teams/setup_once/README.md": "1c3d624fa16591eaf086d4faaede22650379349161e2be49153ff9bdb99e1965",
    "../round35/Results.json": "ba431b472b44306dffd98bbc27dba55a13760e485caa8e7bc9f95144916ac395",
    "../round27/Returns.json": "e1b4f122cbfd97e7f831825aa64e9dc4850c92c8b36560bf6521f617a55eab92",
    "../../steps/size/Conditional.json": "65bd219328552fdcf74684fc7dbf9e5f3994576a5df34920ac2034443c0a8f91",
    "../../steps/size/Rents.json": "7e3286dc3befc3d50ba23d53208fc5f84af7fc596f76626dd186a1819c0bce6f",
    "../../steps/size/Prices.json": "090a484274353561c70b916adba18ff50b231799bf64192b62eecb54b90edb92",
}
ROLES = {
    "impulse":"reverse", "reversal":"created", "distance":"identity",
    "separation":"occupied", "churn":"stale", "breadth":"receipt",
    "range_room":"setup", "efficiency":"marginal", "critic":"challenge",
}


def stamp(path):
    assert path.resolve().is_file()
    return sha256(path.read_bytes()).hexdigest()


def encoding(x):
    if type(x) is F:
        return x.numerator if x.denominator == 1 else str(x)
    raise TypeError(type(x))


def save_or_verify(name, obj, write):
    path = ROOT/name
    blob = (json.dumps(obj,sort_keys=True,indent=2,default=encoding)+"\n").encode("ascii")
    if write:
        with path.open("xb") as f:
            f.write(blob)
    assert path.read_bytes()==blob, name
    return stamp(path)


def freeze(create):
    scripts = ["verify.py","bridge.py"] + [k+"/"+v+".py" for k,v in ROLES.items()]
    source = {k:stamp(ARCHIVE/k) for k in SOURCE}
    if create:
        # One-time comparison of public static .py source files, never imported.
        installed = ROOT.parents[4] / "outputs/crypto_consensus"
        assert source == {k:stamp(installed/k) for k in SOURCE}
    assert RESEARCH == {k:stamp(ROOT/k) for k in RESEARCH}
    data = dict(public_source_match_at_freeze=source, prior=RESEARCH,
                scripts={k:stamp(ROOT/k) for k in scripts})
    return save_or_verify("Frozen.json",data,create)


def data(path):
    assert path in RESEARCH
    return json.loads((ROOT/path).read_bytes())


def run(fingerprint):
    roles = {k:run_path(str(ROOT/k/(v+".py"))) for k,v in ROLES.items()}
    lead = run_path(str(ROOT/"bridge.py"))
    counts = {k:m["tests"]() for k,m in roles.items()}
    assert all(type(n) is int and n > 0 for n in counts.values())
    local = lead["synthetic"](roles)
    independent = lead["challenge"](roles)
    conflicts = [r for r in independent if r["status"] != r["expected"]]
    assert not conflicts, conflicts
    pairs = lead["cash"](roles, data("../round35/Results.json"),
                          data("../../steps/size/Conditional.json"), data("../../steps/size/Prices.json"),
                          data("../../steps/size/Rents.json"))
    comparison = lead["controls"](data("../round27/Returns.json"))
    summary = []
    for entry in (50_000,21_000):
        group = [r for r in pairs if r["entry"]==entry]
        assert len(group) == 12
        summary.append(dict(entry=entry, matching_sizes=len(group),
                            mark_room_existing=sum(r["room_without"] for r in group),
                            mark_room_new=sum(r["room_with"] for r in group),
                            gross_sale_change_micro_usdc=sorted({r["saved_gross"] for r in group}),
                            prior_same_capital_change_micro_usdc=sorted({r["same_capital_saving"] for r in group})))
    return dict(frozen=fingerprint, synthetic_only=True, verified_trades=0, approval=False,
                default=lead["BASE"], specialist_controls=counts, lead_cases=local,
                challenge_counts=dict(Counter(r["status"] for r in independent)),
                independent_cases=independent, cash_summary=summary,
                matched_principals=pairs, prior_ledger_control=comparison)


if __name__ == "__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
            and sys.dont_write_bytecode and sys.flags.no_site
            and sys.argv[1:] in ([],["save"],["freeze"])):
        raise SystemExit("Use Python 3.12 -B -I -S verify.py [freeze|save]")
    seal = freeze(sys.argv[1:]==["freeze"])
    print("Frozen",seal)
    if sys.argv[1:] != ["freeze"]:
        result = run(seal)
        assert freeze(False)==seal
        print("Results",save_or_verify("Results.json",result,sys.argv[1:]==["save"]))
        print(result["specialist_controls"],len(result["lead_cases"]),result["challenge_counts"])
        print(result["cash_summary"])
