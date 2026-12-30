"""PIP-335 offline verification. No caller paths, evidence or approval arguments."""
from hashlib import sha256
import io
import importlib.util
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import discovery
from progress_bars.archive import historical
from examples import pack, review, sample
from test_release import SEAL


ROLES = [
    ("evidence50","discovery.py","test_release.py","Separate retained status from synthetic discovery and check both document seals."),
    ("controls","controls/decode.py","controls/test_decode.py","Reject ambiguous bytes, duplicate keys, invalid numbers and unexpected document shapes."),
    ("status","status/identity.py","status/test_identity.py","Check market, pool and asset identity and prevent duplicate events."),
    ("calculator","calculator/freshness.py","calculator/test_freshness.py","Verify market and migration observation ages at scan and review."),
    ("months","months/coverage.py","months/test_coverage.py","Check chronological coverage and both window boundaries."),
    ("fees","fees/votes.py","fees/test_votes.py","Require the three affirmative mandatory votes and absence of a veto."),
    ("outliers","outliers/selection.py","outliers/test_selection.py","Preserve the first qualifying observation, even if it then expires."),
    ("regimes","regimes/agreement.py","regimes/test_agreement.py","Bind the review to the original bytes, timestamps and matching identities."),
    ("progress_bars","progress_bars/archive.py","progress_bars/test_archive.py","Reconcile the old anonymous sample without awarding new credit."),
    ("critic","critic/test_critic.py","critic/test_critic.py","Independently challenge the public interface and earlier score."),
]


def methods(owner, path):
    original = sys.path.copy()
    try:
        spec = importlib.util.spec_from_file_location("_verify_" + owner, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        cases = unittest.defaultTestLoader.loadTestsFromModule(module)
        stream = io.StringIO()
        run = unittest.TextTestRunner(stream=stream).run(cases)
        assert run.wasSuccessful() and run.testsRun and not run.skipped, stream.getvalue()
        return run.testsRun
    finally:
        sys.path[:] = original


def save(name, data):
    raw = (json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode()
    path = HERE/name
    if not path.exists() or path.read_bytes() != raw:
        tmp = path.with_suffix(".pending")
        tmp.write_bytes(raw)
        tmp.replace(path)
    assert json.loads(path.read_bytes()) == data
    result = sha256(raw).hexdigest()
    print(name, result)
    return result


def main():
    if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.no_site
            and sys.flags.isolated and sys.flags.dont_write_bytecode and len(sys.argv) == 1):
        raise SystemExit("Use Python 3.12 -B -I -S with no data arguments.")
    before = discovery.status()
    prior = historical()
    assert prior == dict(observations=41,mature=38,qualifying=0,selected=None,verified_trades=0,live_authority=False)
    ids = json.loads((HERE.parent/"Team.json").read_text(encoding="utf-8-sig"))
    assert len(ids)==len(ROLES) and {r["id"] for r in ids} == {r[0] for r in ROLES}
    people = []
    for who, source, test, role in ROLES:
        assert (HERE/source).is_file()
        count = methods(who,HERE/test)
        people.append(dict(id=who,team="evidence",file=source,check=test,contribution=role,methods=count))
    q = sample()
    examples = {"sealed_synthetic":discovery._sealed("synthetic",SEAL)}
    for label, timestamp in (("exactly_90s",228000), ("expired_first",228001)):
        examples[label] = discovery.exercise(pack(q),pack(review(q,timestamp,expired=timestamp>228000)),timestamp)
    for row in q["rows"]:
        row["votes"][2]["vote"] = "NO"
    examples["macro_declines"] = discovery.exercise(pack(q),pack(review(q,201000,[])),201000)
    assert all(o["synthetic"] and "gone" not in o and not o["price_pair"] and not o["costs_verified"]
               and not o["live_authority"] and not o["verified_trades"] for o in examples.values())
    assert before == discovery.status() and historical() == prior
    assert before["gone"] == 1 and before["n"] == 4 and before["verified_trades"] == 0
    total = sum(r["methods"] for r in people)
    sources = {p.relative_to(HERE).as_posix():sha256(p.read_bytes()).hexdigest()
               for p in sorted(HERE.rglob("*.py"))}
    team = save("Contributions.json",people)
    status = save("Status.json",before)
    controls = save("Controls.json",dict(historical=prior, synthetic_examples=examples))
    save("Tests.json",dict(task="PIP-335",methods=total,passed=total,failed=0,
         accepted_retained=0,verified_trades=0,live_authority=False,base_sha256=discovery._ORIGINAL,
         sources=sources, contributions=team,status=status,controls=controls,
         synthetic_snapshot=SEAL[0], synthetic_review=SEAL[1]))
    print(total,"methods passed. 1 of 4 market checks. Zero retained candidates or trades.")


if __name__=="__main__":
    main()
