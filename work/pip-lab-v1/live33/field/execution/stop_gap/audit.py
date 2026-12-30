"""Exact clock checks on the sanitized cycle only. Never import the collector."""
import ast
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path

OP = Path(__file__).resolve().parents[3] / "operator"
PINS = {
    "Protocol.md": "61eb388cdeaec367de75960377f157871f7130e99923db1ffab619eb96a9a6eb",
    "First.json": "ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517",
    "observe.py": "acdcd85f273ebdaa0564c100736c4eb4d831011ae4a65ab0c88d89d45b9ce14d",
}


def pinned(name):
    data = (OP / name).read_bytes()
    assert sha256(data).hexdigest() == PINS[name], name
    return data


def floor_ms(t):
    return Fraction(t) * 1000 // 1


def ceil_ms(t):
    return -floor_ms(-Fraction(t))


def earliest_leg(legs, when):
    if not legs:
        return 0, None
    buy, sale = map(Fraction, legs)
    if not 0 < buy <= sale <= Fraction(when) or sale - buy > 12:
        raise ValueError("inconsistent pair")
    return floor_ms(min(buy, sale) + 60), (Fraction(when) - min(buy, sale)) * 1000


def formulas():
    tree = ast.parse(pinned("observe.py"))
    fn, = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "collect"]
    keys = {n.arg: n.value for n in ast.walk(fn) if isinstance(n, ast.keyword)}
    assert ast.unparse(keys["now_ms"]) == "math.ceil(t * 1000)"
    assert ast.unparse(keys["fresh_until_ms"]) == "math.floor(m['fresh_until'] * 1000)"
    assert "published" not in keys and ast.unparse(keys["at"]) == "s['at']"
    raw, = [n.test for n in ast.walk(fn) if isinstance(n, ast.If)
            and ast.unparse(n.test).startswith("c['quote_at'] <=")]
    assert ast.unparse(raw) == "c['quote_at'] <= c['exit_quote_at'] <= t <= c['quote_at'] + 60"
    terms = [compile(ast.Expression(x), "<clock only>", "eval")
             for x in (raw, keys["now_ms"], keys["fresh_until_ms"])]

    def actual(buy, sale, t):
        env = dict(__builtins__={}, math=math, c=dict(quote_at=buy, exit_quote_at=sale),
                   t=t, m=dict(fresh_until=buy + 60))
        return tuple(eval(expr, env) for expr in terms)

    return actual


def check():
    assert b"earlier of the two leg clocks" in pinned("Protocol.md")
    first = json.loads(pinned("First.json"), parse_float=Decimal)
    c = first["counts"]
    assert first["cycle"] == 17738 and first["skipped"] == c["candidates"] == 3
    assert c["requested"] == c["complete"] == first["failed"] == 0
    assert not ({"quote_at", "exit_quote_at"} & (set(c) | set(first)))
    deadline, age = earliest_leg((), None)
    assert c["fresh_until_ms"] == deadline == 0 and age is None
    # Printed fields only. Their difference is neither a quote age nor a measured transfer time.
    delta = (Fraction(first["at"]) - Fraction(first["published"])) * 10**9
    assert delta == 113391900 and ceil_ms(first["at"]) == c["now_ms"]
    actual = formulas()
    buy = 1_700_000_000
    assert earliest_leg((buy, buy + 12), buy + 60) == ((buy + 60)*1000, 60000)
    assert actual(buy, buy + 12, buy + 60)[0]
    for legs, review in (((buy, buy - 1), buy + 20), ((buy, buy + 13), buy + 20),
                         ((buy, buy + 2), buy + 1)):
        try:
            earliest_leg(legs, review)
        except ValueError:
            continue
        raise AssertionError("invalid sequence accepted")
    frac = buy + .1255
    raw, now, until = actual(frac, frac + 3, frac + 60)
    assert raw and now == until + 1
    expires = 1_700_000_000.074
    later = math.nextafter(expires, math.inf)
    raw, now, until = actual(expires - 60, expires - 58, later)
    assert not raw and now == until == 1_700_000_000_074
    assert floor_ms(expires) < until < ceil_ms(later)
    return dict(cycle=first["cycle"], skipped=first["skipped"], complete=c["complete"],
                fresh_until_ms=deadline, quote_age_at_review_ms=age, status="no_pair",
                original_leg_times_available=False, printed_at_minus_published_ns=int(delta),
                synthetic_clock_cases=6, raw_expired_integer_tie=True, raw_fresh_integer_gap=True)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
