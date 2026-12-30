"""Minimal last-line behavior using made-up markers on actual temporary files."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile

HERE = Path(__file__).resolve().parent
COPY = HERE.parents[2] / "pool_proof/review/scratch"
PINS = {
    "live/orders.py": "ebc9913aafb596002dd503f3ac0d75b8d39a1e9d609cc529cd43502b25be1dee",
    "core/storage.py": "05aa5782f3628dc4530c3799d7a5dad59d0d677362c491d23f39671079b49948",
    "live/ledger.py": "183d12ddc129b1422b522b0f6968a01b484d8d4f9e16204ebb508ae1d695495e",
    "live/book.py": "0d35292618d5a30d3de7cd9fa10b7f8e83935c589ce457b6f190cefecbab5d6b",
}


def digest(b):
    return sha256(b).hexdigest()


def verify_plan():
    pin = "d1b06633f10246c29907f1d177b4895bb0af0509715db72c0bc2bae28c71720a"
    if digest((HERE / "Plan.md").read_bytes()) != pin:
        raise ValueError("plan changed")
    for key, source in PINS.items():
        p = COPY / key
        if p.resolve() != p or digest(p.read_bytes()) != source:
            raise ValueError("source changed")
    return pin


def encoded(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def save_once(name, obj):
    data = json.dumps(obj, sort_keys=True, indent=2, allow_nan=False).encode("ascii") + b"\n"
    p = HERE / name
    if p.resolve() != p or p.parent != HERE:
        raise ValueError("unexpected path")
    if not p.exists():
        with p.open("xb") as target:
            target.write(data)
    if p.read_bytes() != data:
        raise ValueError("preserve the prior result")
    print(name, digest(data))


def simulate(p, event, newline):
    before = p.read_bytes()
    try:
        lines = before[-4096:].splitlines()
        tail = json.loads(lines[-1]) if lines else {}
        if tail.get("number") != event["number"]:
            with p.open("a", encoding="utf-8", newline=newline) as f:
                f.write(encoded(event).decode("ascii") + "\n")
            return "appended"
        return "same" if tail.get("kind") == event["kind"] else "conflict"
    except (ValueError, UnicodeError, AttributeError):
        return "unreadable"


def experiment():
    pin = verify_plan()
    rows = [dict(number=i+1, kind="entry" if i == 0 else "exit", units=n)
            for i,n in enumerate((10,5,5))]
    a,b,c = map(encoded, rows)
    patterns = dict(missing=a, cr=a+b"\r", lf=a+b"\n", crlf=a+b"\r\n",
                    trailing_space=a+b" ", damaged_earlier=b"bad\n"+a+b"\n",
                    hidden=b"bad\n"+(a+b"\n")*120, joined=a+b,
                    changed=encoded(dict(rows[0], units=9)), repeated=a+b"\n"+a+b"\n",
                    invalid_utf8=a+b"\xff", blank=a+b"\n\n",
                    shadowed=a[:-1]+b',"units":9}')
    outcomes = {}
    with tempfile.TemporaryDirectory(dir=HERE) as d:
        for label, nl in (("lf","\n"), ("crlf","\r\n")):
            def run(name, initial):
                p = Path(d) / (label + "-" + name + ".bin")
                with p.open("xb") as f:
                    f.write(initial)
                step = []
                prior = initial
                for row in rows:
                    state = simulate(p, row, nl)
                    after = p.read_bytes()
                    if not after.startswith(prior):
                        raise AssertionError("changed prior bytes")
                    step.append([state, digest(after)])
                    prior = after
                    if state in {"unreadable", "conflict"}:
                        break
                return dict(start=digest(initial), steps=step)

            specialized = {key:run(key, initial) for key,initial in patterns.items()}
            line = a + nl.encode("ascii")
            result = [run(str(i), line[:i]) for i in range(len(line)+1)]
            blocked = [i for i,q in enumerate(result) if q["steps"][0][0]=="unreadable"]
            delayed = [i for i,q in enumerate(result)
                       if [s[0] for s in q["steps"]] == ["same","appended","unreadable"]]
            if blocked != list(range(1,len(a))) or delayed != [len(a)]:
                raise AssertionError("unexpected last-line behavior")
            outcomes[label] = dict(length=len(line), cases=specialized, prefixes=len(result),
                                   prefix_table=digest(encoded(result)), failures=len(blocked), delayed=delayed)
    return dict(source=PINS, plan=pin, code=digest(Path(__file__).read_bytes()),
                examples=rows, endings=outcomes)


if __name__ == "__main__":
    value = experiment()
    for ending, q in value["endings"].items():
        print(ending, q["length"], q["prefixes"], q["failures"], q["delayed"])
        print({k:[r[0] for r in v["steps"]] for k,v in q["cases"].items()})
    save_once("Legacy.json", value)
