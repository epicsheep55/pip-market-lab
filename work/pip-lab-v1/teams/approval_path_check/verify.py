"""Read only fixed research files and explicitly named aggregate releases."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1] / "approval_path"
sys.path.insert(0, str(HERE))
from counts import InvalidAggregate, check, combine, exact, integer, validate

PIN = "ab0b3dc19e5f0d4d8c79e4594c0b0a89d511cd342238e2df1365c7cf9c29eaf8"
PARENT = "42977f943f97585b44521957d9d50aa62199b4094cf00d66991483e0151ba828"
CLOCK = [[1798417800+10800*i, 1798428600+10800*i] for i in range(7)]
STATIC = {"Plan.md", "path.py", "run.py", "test.py"}
RELEASE = re.compile(r"(?:Block-[0-6]|Summary-[36])\.json")


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False,
                      ensure_ascii=True).encode("ascii") + b"\n"


def read_file(path):
    check(path.resolve() == path and not path.is_symlink(), "unexpected file location")
    if not path.exists():
        return None
    check(path.is_file() and 0 < path.stat().st_size <= 2_000_000, "file size")
    return path.read_bytes()


def load(name):
    check(name in STATIC | {"Design.json"} or RELEASE.fullmatch(name), "unknown file")
    return read_file(ROOT / name)


def digest(data):
    check(type(data) is bytes, "missing required file")
    return sha256(data).hexdigest()


def document(data, expected):
    check(type(expected) is str and digest(data) == expected, "digest mismatch")
    content = json.loads(data)
    # A duplicate field, noncanonical number or trailing content fails byte equality.
    check(encode(content) == data and type(content) is dict, "noncanonical document")
    return content


def verify_design():
    sealed = document(load("Design.json"), PIN)
    exact(sealed, ("at", "design"))
    check(integer(sealed["at"]) and 0 < sealed["at"] < CLOCK[1][0], "freeze timing")
    expected = dict(clock=CLOCK, input=PARENT, extra_seconds=3600,
                    files={name: digest(load(name)) for name in STATIC})
    check(encode(sealed["design"]) == encode(expected), "method mismatch")
    check(digest(read_file(ROOT.parent/"screen_size"/"Design.json")) == PARENT, "size study changed")


def verify_block(source, i, expected):
    name = f"Block-{i}.json"
    body = document(source(name), expected)
    exact(body, ("pin", "index", "start", "end", "through", "result"))
    start, end = CLOCK[i]
    meta = {k: v for k, v in body.items() if k != "result"}
    check(encode(meta) == encode(dict(pin=PIN, index=i, start=start, end=end, through=end+3600)),
          "period mismatch")
    validate(body["result"])
    return body["result"]


def verify_release(name, expected, source, now):
    check(type(name) is str and RELEASE.fullmatch(name), "unknown release")
    i = int(name.split("-")[1].split(".")[0])
    check(now >= CLOCK[i][1] + 3630, "release too early")
    if name.startswith("Block-"):
        verify_block(source, i, expected)
        parts, missing = [expected], []
    else:
        body = document(source(name), expected)
        exact(body, ("pin", "count", "parts", "missing", "total"))
        parts = body["parts"]
        check(body["pin"] == PIN and integer(body["count"]) and body["count"] == i
              and type(parts) is list and len(parts) == i, "summary header")
        missing = [j for j, pin in enumerate(parts, 1) if pin is None]
        check(encode(body["missing"]) == encode(missing), "missing periods")
        blocks = []
        for j, pin in enumerate(parts, 1):
            if pin is None:
                check(source(f"Block-{j}.json") is None, "present block marked missing")
            else:
                blocks.append(verify_block(source, j, pin))
        merged = combine(blocks)
        if merged is not None:
            validate(merged)
        check(encode(body["total"]) == encode(merged), "summary mismatch")
    return dict(verified=True, design=PIN, release=name, sha256=expected, parts=parts, missing=missing)


def run(args):
    check(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
          and sys.dont_write_bytecode, "requires Python 3.12 -I -B -S")
    verify_design()
    if not args:
        print("Verified design", PIN)
        return
    check(len(args) == 2 or len(args) == 3 and args[-1] == "--save", "expected filename and digest")
    receipt = verify_release(args[0], args[1], load, time.time())
    receipt["checks"] = {name: digest(read_file(HERE / name)) for name in ("counts.py", "verify.py")}
    data = encode(receipt)
    if len(args) == 3:
        target = HERE / ("Checked-" + args[0])
        if read_file(target) is None:
            with target.open("xb") as fh:
                fh.write(data)
        check(read_file(target) == data, "conflicting receipt")
    print(data.decode("ascii").strip())


if __name__ == "__main__":
    try:
        run(sys.argv[1:])
    except InvalidAggregate as problem:
        sys.exit("Verification failed on " + str(problem))
    except (ValueError, TypeError, OSError, KeyError, OverflowError, RecursionError):
        sys.exit("Verification failed on invalid file or field")
