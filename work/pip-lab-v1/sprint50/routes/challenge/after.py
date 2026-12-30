"""Check the same nine invented histories and all nine before-scan order combinations."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

H = Path(__file__).resolve().parent
PINS = {
    H / "clocks.py": "5b857b06033638cb48f8efea85796038feeeecf1cfb151d0b920af2efbd1d900",
    H.parent / "review.py": "edea247b6d86d0e3037d2b48f1132261c15be2f8756dd8c9d4c2350c904cda53",
    H.parent / "Publication.md": "e5c3759c48e886bef80b4b9d7fd77c6c2cd2520ee1da0423cadd41d9c5aef2f1",
}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def compare():
    for path, digest in PINS.items():
        need(sha256(path.read_bytes()).hexdigest() == digest, path.name)
    c = runpy.run_path(str(H / "clocks.py"))
    before = json.loads((H / "Clocks.json").read_bytes())
    need(c["run"]() == before, "earlier results")
    subject = H.parent / "review.py"
    after = c["run"](subject)
    matched = {}
    for name, original in before["rows"].items():
        now = after["rows"][name]
        elapsed = original["elapsed_microseconds"]
        need(now["elapsed_microseconds"] == elapsed, "changed history")
        expected = ("fixed_cycle" if elapsed["cycle_publication"] >= 30000000 else
                    "source_age" if elapsed["source_as_consecutive"] > 90000000 else
                    "fixed_finish" if elapsed["pair"] > 12000000 else "synthetic_match")
        need(now["result"] == expected, name)
        matched[name] = [original["result"], now["result"]]
    need(sum(a != b for a, b in matched.values()) == 4, "unexpected changes")
    r = runpy.run_path(str(subject))
    orders = []
    for wall in (-1, 0, 1):
        for mono in (-1, 0, 1):
            p = r["example"]()
            p["migration_us"] = p["market_us"] + wall
            marks = {name: t for name, t in p["monotonic_us"]}
            for tick in p["monotonic_us"]:
                if tick[0] == "migration":
                    tick[1] = marks["market"] + mono
            expected = "clock_order" if wall * mono < 0 else "synthetic_match"
            row = r["review"](p, r["fingerprint"](p))
            need(row["result"] == expected and not any(v for k, v in row.items() if k != "result"), "source order")
            orders.append(dict(wall_difference=wall, monotonic_difference=mono, result=expected))
    return dict(inputs={path.name: value for path, value in PINS.items()}, original_and_revised=matched,
                order_cases_microseconds=orders, script_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                synthetic=True, observations=0, official_credit=0, authority=False)


if __name__ == "__main__":
    output = (json.dumps(compare(), indent=2, sort_keys=True) + "\n").encode("ascii")
    if sys.argv[1:] == ["check"]:
        need(output == (H / "After.json").read_bytes(), "receipt")
        print("4 earlier false matches held, 5 outcomes preserved, 9 source orders checked.")
    elif not sys.argv[1:]:
        sys.stdout.buffer.write(output)
    else:
        raise SystemExit("Use no arguments or check")
