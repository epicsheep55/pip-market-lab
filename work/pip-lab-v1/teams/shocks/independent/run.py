"""Use Python 3.12 -I -S -B. Read only the agreed protocol and stored historical sources."""
from datetime import UTC, datetime
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from source import ROOT, bounded, digest, need, source_data
from challenge import tests
from independent import replay

PROTOCOL = "992751c92a1a3d3a8d089e8243862593c1f91ffa44bd052f4c325c5409dc1d9f"
FILES = ["Design.md", "source.py", "adaptive.py", "preflight.py", "independent.py",
         "challenge.py", "run.py"]


def utc():
    return datetime.now(UTC).isoformat()


def serialized(obj, pretty=False):
    return (json.dumps(obj, ensure_ascii=True, sort_keys=True, indent=2 if pretty else None,
                       allow_nan=False, separators=(",", ": ")) + "\n").encode("ascii")


def commit(path, obj, write, pretty=False):
    payload = serialized(obj, pretty)
    p = ROOT / path
    need(p.resolve() == p and p.parent == ROOT, "destination boundary")
    if write:
        with p.open("xb") as f:
            f.write(payload)
    need(bounded(p, 15_000_000) == payload, "output differs " + path)
    return digest(payload)


def preflight():
    protocol = bounded(ROOT.parent / "Protocol.json", 5000)
    need(digest(protocol) == PROTOCOL, "different agreement")
    for k, v in json.loads(protocol)["sha256"].items():
        p = (ROOT.parent / k).resolve()
        need(p.is_relative_to(ROOT.parents[2]) and digest(bounded(p, 8_000_000)) == v,
             "referenced protocol hash " + k)
    return dict(method={s: digest(bounded(ROOT / s, 100000)) for s in FILES},
                protocol=PROTOCOL, manufactured=tests(), runtime=sys.version.split()[0])


def run():
    need(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site and
         sys.dont_write_bytecode, "Python 3.12 -I -S -B required")
    spec = preflight()
    if sys.argv[1:] == ["seal"]:
        print("method", commit("Before.json", dict(utc=utc(), **spec), True, True))
        return
    need(len(sys.argv) == 3 and sys.argv[1] in ("replay", "check"), "usage")
    frozen = bounded(ROOT / "Before.json", 30000)
    need(digest(frozen) == sys.argv[2], "method digest")
    seal = json.loads(frozen)
    started = utc()
    need(seal.pop("utc") < started and seal == spec, "method changed")
    write = sys.argv[1] == "replay"
    prices, sources = source_data()
    core, audit, differences = replay(prices)
    hashes = {file: commit(file, data, write) for file, data in
              [("Inputs.json", sources), ("Core.json", core), ("Diagnostics.json", audit),
               ("Precision.json", differences)]}
    summary = dict(method=digest(frozen), outputs=hashes, archives=len(sources["archives"]),
                   hours=sources["hours"], missing=sources["missing"], cases=len(core),
                   reviews=sum(len(x["decisions"]) for x in core.values()),
                   sales=sum(len(x["sales"]) for x in core.values()),
                   peers=sum(len(x["peers"]) for x in core.values()),
                   months=sum(len(x["months"]) for x in core.values()),
                   exact_nomination_differences=len(differences))
    if write:
        summary = dict(started=started, finished=utc(), **summary)
    else:
        receipt = json.loads(bounded(ROOT / "Receipt.json", 6000))
        summary = dict(started=receipt["started"], finished=receipt["finished"], **summary)
    print("receipt", commit("Receipt.json", summary, write, True))
    print(serialized(summary, True).decode("ascii"))


if __name__ == "__main__":
    try:
        run()
    except Exception as exc:
        filename = "Failure-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f") + ".json"
        commit(filename, {"time": utc(), "type": type(exc).__name__, "reason": str(exc)[:200]}, True, True)
        raise
