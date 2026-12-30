"""In-memory images of disposable synthetic fixtures. No backup service or saved register."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tempfile
from threading import Barrier

HERE = Path(__file__).resolve().parent
assert __debug__ and sys.version_info[:2] == (3,12) and sys.dont_write_bytecode
assert sys.flags.isolated and sys.flags.no_site
sys.path.insert(0, str(HERE))
import reconcile as a
sys.path.pop(0)
sys.path.insert(0, str(HERE.parent/"round5"))
from test_journal import fixture
sys.path.pop(0)
BUY, GAIN, NAME = fixture(), fixture(True), "weekly"


def run(root):
    checks = []
    def check(name, result):
        assert result and name not in checks, name
        checks.append(name)
    def issue(name):
        folder = root/name
        folder.mkdir()
        return a.r.issue(folder)

    b = issue("history")
    files = a.r.paths(b.root)
    def image():
        return tuple(f.read_bytes() for f in files)
    def simulate(pair):
        for f, payload in zip(files, pair, strict=True):
            assert f.resolve().parent == root/"history" and root.parent == HERE
            f.write_bytes(payload)
    def blocked(name, fn, *args, error=a.Conflict):
        before = image()
        try:
            fn(b, *args)
        except error:
            check(name, before == image())
        else:
            raise AssertionError(name)

    # Immutable bytes model each separately retained receipt after known fixture acceptance.
    start = a.snapshot(b)
    empty = image()
    check("new binding", a.read(b, start)["state"] == "ready")
    for name, token in [("missing",None), ("mutated",start+b" "), ("mutable",bytearray(start)),
                        ("another assignment",a.snapshot(issue("foreign")))]:
        blocked(name, a.enter, token, NAME, BUY)
    pending = a.enter(b, start, NAME, BUY)
    blocked("local purchase ahead of receipt", a.read, start)
    blocked("sale blocked before purchase acknowledged", a.exit_attempt, start, NAME, GAIN)
    purchase = a.snapshot(b)
    bought = image()
    check("accepted purchase", a.read(b,purchase)==pending and pending["debit"]==610610000)
    blocked("renamed purchase", a.enter, purchase, "other", BUY, error=a.Reused)
    unresolved = a.exit_attempt(b, purchase, NAME, None)
    blocked("local sale ahead of receipt", a.exit_attempt, purchase, NAME, GAIN)
    missing = a.snapshot(b)
    failed = image()
    check("retained unresolved debit", a.read(b,missing)==unresolved and
          unresolved["debit"]==610610000 and unresolved["credit"] is None)
    blocked("accepted missing sale cannot be replaced", a.exit_attempt, missing, NAME, GAIN,
            error=a.Reused)
    for i in range(2):
        partial=list(failed)
        partial[i]=bought[i]
        simulate(partial)
        blocked("partial local rewind "+files[i].name, a.exit_attempt, missing, NAME, GAIN)
    simulate(empty)
    blocked("purchase receipt ahead of both files", a.enter, purchase, "other", BUY)
    blocked("missing sale receipt ahead of both files", a.enter, missing, NAME, BUY)
    simulate(bought)
    blocked("missing sale cannot become gain after rewind", a.exit_attempt, missing, NAME, GAIN)

    # Counterexample outside the pass count. Supply the old reference as well as old files.
    gain = a.exit_attempt(b, purchase, NAME, GAIN)
    assert gain["credit"]==615483900
    credited = a.snapshot(b)
    paid = image()
    blocked("equal sequence with divergent outcome", a.read, missing)
    blocked("duplicate credit", a.exit_attempt, credited, NAME, GAIN, error=a.Reused)
    simulate(bought)
    blocked("credit cannot repeat after local rewind", a.exit_attempt, credited, NAME, GAIN)
    simulate(paid)
    check("original credit remains readable", a.read(b,credited)==gain)
    simulate(empty)
    assert a.enter(b, start, "other", BUY)["state"]=="pending"
    blocked("equal sequence and amount with divergent name", a.read, purchase)

    # Both writers start with one acknowledged purchase. Only one can still match it.
    race = issue("race")
    a.enter(race, a.snapshot(race), NAME, BUY)
    current = a.snapshot(race)
    gate = Barrier(2)
    def submit(payload):
        gate.wait(timeout=5)
        try:
            a.exit_attempt(race, current, NAME, payload)
            return "committed"
        except a.Conflict:
            return "stale"
    with ThreadPoolExecutor(max_workers=2) as workers:
        replies = sorted(workers.map(submit,[None,GAIN]))
    check("competing updates reject stale receipt under lock", replies==["committed","stale"])
    return dict(passed=len(checks), checks=checks, synthetic_only=True, unseen=0,
                limits_when_receipt_and_files_rewound=dict(replacement_gain=True, repeat_purchase=True))


if __name__=="__main__":
    assert sys.argv[1:] in ([],["--record"])
    with tempfile.TemporaryDirectory(dir=HERE,prefix="fixture-") as folder:
        output=run(Path(folder).resolve())
    raw=(json.dumps(output,indent=2,sort_keys=True)+"\n").encode()
    path=HERE/"Checks.json"
    if sys.argv[1:]:
        with path.open("xb") as handle:
            handle.write(raw)
    if path.exists():
        assert path.read_bytes()==raw
    print(raw.decode())
