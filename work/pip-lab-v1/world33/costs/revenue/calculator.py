"""Read the packaged example or pass - for UTF-8 JSON on standard input."""
from fractions import Fraction
import json
from pathlib import Path
from runpy import run_path
import sys

ROOT = Path(__file__).resolve().parent


def _distinct(items):
    if len(dict(items)) != len(items):
        raise ValueError("duplicate input key")
    return dict(items)


def exact(value):
    """Render terminating fractions as exact decimals and repeating values as ratios."""
    if type(value) is not Fraction:
        raise TypeError(type(value).__name__)
    denominator = value.denominator
    twos = fives = 0
    while denominator % 2 == 0:
        twos += 1
        denominator //= 2
    while denominator % 5 == 0:
        fives += 1
        denominator //= 5
    places = max(twos, fives)
    if denominator != 1 or not places:
        return str(value)
    digits = str(abs(value.numerator) * 10**places // value.denominator).zfill(places + 1)
    return ("-" if value < 0 else "") + digits[:-places] + "." + digits[-places:]


def calculate(text):
    spec = json.loads(text, object_pairs_hook=_distinct)
    if type(spec) is not dict or set(spec) != {"terms", "rows", "as_of"}:
        raise ValueError("expected terms, rows and as_of")
    result = run_path(str(ROOT / "model.py"))["scenario"](**spec)
    return json.dumps(result, default=exact, indent=2)


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["-"]):
        raise SystemExit("Use no arguments for the example, or - for a JSON scenario on stdin.")
    data = sys.stdin.buffer.read(262145) if sys.argv[1:] else (ROOT / "Example.json").read_bytes()
    if len(data) > 262144:
        raise SystemExit("Input exceeds 256 KiB")
    try:
        print(calculate(data.decode("utf-8")))
    except (ValueError, RecursionError) as exc:
        raise SystemExit("Unsupported scenario. " + str(exc))
