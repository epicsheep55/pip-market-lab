"""PIP-363. Only isolated synthetic arithmetic from the two frozen copies."""
from collections import Counter
from decimal import Context, Decimal as D, Inexact, localcontext
from fractions import Fraction as F
from pathlib import Path
from runpy import run_path
from hashlib import sha256
import json
import sys

assert __debug__
base = Path(__file__).resolve().parents[2]
kit = run_path(str(base / "round37/check.py"))
seed = run_path(str(base / "round37/seed.py"))["seed"]
screen = base.parent / "steps/screen"
revision = "f1bdb81862225efe89a50f3e8d7acf801eb47e5602f3ec109d6ef34c729b6035"
archive = "056a3fb5c5ac385ead007762fbb45fff68d447e4eb01956ab74e9adf27e2a07a"
here = Path(__file__).resolve().parent
source = screen / "revision/data/entry_quotes.py"
old = kit["isolate"](screen / "before/data/entry_quotes.py", kit["ORIGINAL"])
saved = kit["isolate"](here / "reviewed_functions.txt", archive)
new = kit["isolate"](source, revision) if source.is_file() and sha256(source.read_bytes()).hexdigest() == revision else saved
compare = None
if len(sys.argv) == 3 and sys.argv[1] == "--compare":
    # Only the independently reviewed revision at this fixed location.
    compare = kit["isolate"](source, sys.argv[2])
elif sys.argv[1:] not in ([], ["--save"]):
    raise ValueError("expected --save or --compare <reviewed revision digest>")
prior = json.loads(kit["pinned"](base / "round37/Corpus.json", kit["CORPUS"]),
                   object_pairs_hook=kit["unique"])["cases"]
assert len(prior) == 680
seen = {(side, str(q.get("priceImpact")), q["priceImpactPct"])
        for r in prior for side in ("buy", "sale") if (q := r[side])
        and type(q.get("priceImpactPct")) is str}


def vectors():
    for s, opposite in (("", "-"), ("-", "")):
        for points, ratio in (
            ("1e-124", opposite + "1e-126"), ("1e-6", opposite + "1e-252"),
            ("1e-1024", opposite + "1e-999"), ("1e-6", s + "1e-999"),
            ("1e-6", s + "1e+95"), ("0e-1024", opposite + "10e-009"),
            ("0." + "9" * 64, s + "0.0100000000000000000000000000000001"),
            ("1." + "0" * 62 + "1", s + "0.0100000000000000000000000000000001"),
            ("1." + "0" * 63, s + "0.0099999900000000000000000000000001"),
            ("0.345678" + "9" * 58, s + "0.00345678"),
            ("0.345679" + "0" * 57 + "1", s + "0.00345678"),
            ("0.345679" + "0" * 58, s + "0.00345678"),
            ("1e-1025", s + "2e-998"), ("0.345678" + "0" * 59, s + "0.00345678"),
        ):
            a, b = D(s + points), F(ratio) * 100
            x = F(a)
            bounded = len(a.as_tuple().digits) <= 64 and abs(a.as_tuple().exponent) <= 1024
            ok = bounded and max(abs(x), abs(b)) <= 1 and x * b >= 0 and abs(x-b) <= F(1, 10**6)
            yield a, ratio, ok
    for bad in ("1e-0008", "1e-0_8", "1e--8", "1e-8\n", "1e\u22128", "1e-8.0", "1E+", "1.e-8"):
        yield D("0.000000971"), bad, False


def status(api, row, ctx):
    with localcontext(ctx):
        try:
            return kit["verdict"](api, row)
        except ArithmeticError as exc:
            return "error", type(exc).__name__


totals = Counter()
rows = []
contexts = {"ordinary": Context(), "prec3": Context(prec=3),
            "small": Context(prec=7, Emin=-95, Emax=96),
            "trap": Context(prec=28, traps=[Inexact])}
later = []
for a, text, ok in vectors():
    for leg in ("buy", "sale"):
        assert (leg, str(a), text) not in seen
        seen.add((leg, str(a), text))
        row = seed("impact_" + str(len(rows)), "keep" if ok else "hold", "boundary", "synthetic")
        row[leg].update(priceImpact=a, priceImpactPct=text)
        base_result = ("keep", "both") if a.copy_abs() <= 1 else ("hold", leg)
        wanted = ("keep", "both") if ok else ("hold", leg)
        totals["ordinary_" + wanted[0]] += 1
        item = dict(id=row["id"], leg=leg, priceImpact=str(a), priceImpactPct=text,
                    before_all=base_result, expected=wanted)
        for name, ctx in contexts.items():
            assert status(old, row, ctx) == base_result
            got = status(new, row, ctx)
            assert status(saved, row, ctx) == got
            item[name] = got
            if got != wanted:
                totals[name + "_" + (got[1] if got[0] == "error" else "false_" + got[0])] += 1
            if compare is not None:
                actual = status(compare, row, ctx)
                if actual != wanted:
                    later.append((row["id"], name, wanted, actual))
        rows.append(item)
assert totals == dict(ordinary_hold=52, ordinary_keep=20, small_false_keep=12,
                      small_Overflow=4, trap_Inexact=4)
receipt = dict(before_sha256=kit["ORIGINAL"], revision_sha256=revision,
               isolated_sha256=archive, contexts={k:str(v) for k,v in contexts.items()},
               totals=totals, synthetic=True, cases=rows)
raw = (json.dumps(receipt, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
if sys.argv[1:] == ["--save"]:
    with (here / "Results.json").open("xb") as out:
        out.write(raw)
assert (here / "Results.json").read_bytes() == raw
print(len(rows), "new synthetic leg fixtures", dict(totals))
if compare is not None:
    print("reviewed comparison", sys.argv[2], len(rows) * len(contexts), "checks", len(later), "mismatches", later)
    assert not later
