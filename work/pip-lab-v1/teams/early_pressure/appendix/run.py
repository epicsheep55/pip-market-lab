"""Seal the descriptive add-on separately. Never rewrite the primary report."""
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
import json
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cases
import replay


def save(name, result, record):
    path = HERE / name
    content = replay.packed(result)
    if record:
        with path.open("xb") as out:
            out.write(content)
    assert path.read_bytes() == content


def seal(record=False):
    assert replay.seal() == cases.FROZEN
    for sample in cases.CASES:
        cases.original(sample)
    assert cases.stop(700_000, 5000) == dict(opening_debit=700_000, required_gross=600_001,
                                             maximum_gross=601_400, possible=True)
    assert not cases.stop(702_000, 5000)["possible"]
    for status in ("sold", "no_entry", "unresolved_check", "unresolved_sale"):
        opened = status != "no_entry"
        closed = status == "sold"
        unknown = status.startswith("unresolved")
        paid = 625_000 * opened
        ending = 8_000_000 - paid + 630_000 * closed
        row = dict(rank=1, status=status, paid=paid, recovered=630_000 if closed else None,
                   signal=1, due=3, change=5000 if closed else None)
        ledger = dict(entries=int(opened), closed=int(closed), unresolved=int(unknown), paid=paid,
                      cash=ending, terminal=None if unknown else ending, passive_sol=0)
        outcome = cases.single(dict(clock=dict(rows=[row], ledger=ledger)), "reuse", "strict", "clock")
        assert (outcome["terminal"] is None) == unknown
    files = ("Scope.md", "cases.py", "run.py", "../opening.json", "../late.json", "../overlap.json")
    manifest = dict(primary=cases.FROZEN, sources={name: replay.sha(HERE / name) for name in files},
                    selected=cases.CASES, python=sys.version.split()[0])
    path = HERE / "Seal.json"
    if record:
        save("Seal.json", dict(stamp_utc=datetime.now(UTC).isoformat(), manifest=manifest), True)
    assert json.loads(path.read_bytes())["manifest"] == json.loads(replay.packed(manifest))
    return sha256(path.read_bytes()).hexdigest()


def main(mode):
    digest = seal(mode == "freeze")
    print("Matched appendix seal", digest, flush=True)
    if mode in ("freeze", "check"):
        return
    for sample in ("late", "opening"):
        result = subprocess.run([sys.executable, "-B", "-I", "-S", str(HERE / "cases.py"), sample],
                                capture_output=True)
        if result.returncode:
            raise SystemExit(result.stderr.decode(encoding="utf-8", errors="replace")[:600])
        record = json.loads(result.stdout)
        assert seal() == digest
        save(sample + ".json", dict(seal=digest, **record), mode == "record")
        print("Matched appendix", sample, flush=True)


if __name__ == "__main__":
    if (not __debug__ or not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode
            or sys.version_info[:2] != (3, 12) or len(sys.argv) != 2
            or sys.argv[1] not in ("freeze", "check", "record", "verify")):
        raise SystemExit("Use Python 3.12 -I -S -B and verify")
    main(sys.argv[1])
