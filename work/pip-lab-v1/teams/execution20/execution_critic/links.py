"""Independent binding challenge, using only the public envelope and results."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from cases import edit, known, scored_cash
from review import digests
from binding import evaluate_bound
from reconcile import evaluate


def pins():
    return digests() | {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in [HERE / "Binding.md", HERE / "links.py", HERE.parent / "binding.py"]}


def pack(case, remaining, route="R1"):
    origin = dict(lot="LOT-A", cycle="C-1", quote_id="Q-1", asset="A", route=route,
                  decimals=6, settlement="USDC")
    entry = dict(origin=origin.copy(), id=case["entry"]["id"], transaction="tx1")
    exits = [dict(origin=origin.copy(), id=leg["id"],
                  transaction=f"tx{i}" if leg["kind"] == "fill" else None)
             for i, leg in enumerate(case["exits"], start=2)]
    return dict(case=case, reference=origin.copy(), observation=origin.copy(), check=origin.copy(),
                entry_link=entry, exit_links=exits, ending_units=remaining)


def value_at(record, path):
    for key in path:
        record = record[key]
    return record


def omit(record, path):
    record = copy.deepcopy(record)
    del value_at(record, path[:-1])[path[-1]]
    return record


def adversaries(bundle, partial):
    changes = {"lot": "LOT-B", "cycle": "C-2", "quote_id": "Q-2", "asset": "B",
               "route": "R2", "decimals": 7, "settlement": "USD"}
    for path in (("reference",), ("observation",), ("check",), ("entry_link", "origin"),
                 ("exit_links", 0, "origin"), ("exit_links", 1, "origin")):
        stem = ".".join(map(str, path))
        for key, value in changes.items():
            yield f"{stem}.{key}.other", edit(bundle, path + (key,), value)
            yield f"{stem}.{key}.missing", omit(bundle, path + (key,))
        yield stem + ".float", edit(bundle, path + ("decimals",), 6.0)
        yield stem + ".none", edit(bundle, path, None)
    for path in (("entry_link",), ("exit_links", 0), ("exit_links", 1)):
        stem = ".".join(map(str, path))
        yield stem + ".unlinked", edit(bundle, path + ("id",), "other1")
        yield stem + ".missing", omit(bundle, path)
        yield stem + ".missing_id", omit(bundle, path + ("id",))
        yield stem + ".missing_transaction", omit(bundle, path + ("transaction",))
        yield stem + ".no_transaction", edit(bundle, path + ("transaction",), None)
        yield stem + ".empty_transaction", edit(bundle, path + ("transaction",), "")
    yield "reversed_links", edit(bundle, ("exit_links",), list(reversed(bundle["exit_links"])))
    yield "extra_links", edit(bundle, ("exit_links",), bundle["exit_links"] + [bundle["exit_links"][1]])
    yield "repeat_transaction", edit(bundle, ("exit_links", 1, "transaction"), "tx2")
    yield "shared_entry", edit(bundle, ("exit_links", 1, "transaction"), "tx1")
    yield "closing_quantity_one", edit(bundle, ("ending_units",), 1)
    yield "closing_quantity_bool", edit(bundle, ("ending_units",), False)
    yield "closing_quantity_float", edit(bundle, ("ending_units",), 0.0)
    yield "closing_quantity_none", edit(bundle, ("ending_units",), None)
    yield "closing_quantity_missing", omit(bundle, ("ending_units",))
    yield "omitted_final_sale", edit(partial, ("ending_units",), 0)


def run():
    initial = pins()
    results = {}
    failures = {}
    lookup = {}
    def probe(name, record, expected):
        if name in results:
            raise ValueError("duplicate probe ID")
        try:
            actual = evaluate_bound(copy.deepcopy(record))
            observed = {key: actual.get(key, "[absent]") for key in expected}
            results[name] = observed
            if any(observed[key] != value or type(observed[key]) is not type(value)
                   for key, value in expected.items()):
                failures[name] = dict(observed=observed, expected=expected, reason=actual.get("reason"))
        except Exception as exc:
            results[name] = failures[name] = dict(error=type(exc).__name__)
    for name, case, state in known():
        bundle = pack(case, state["remaining"])
        lookup[name] = bundle
        probe(name, bundle, scored_cash(case, state))
    original = lookup["second.win"]["case"]
    probe("uniform_route_change", pack(original, 0, route="R2"),
          dict(status="win", cash=8_017_650_000, remaining=0, realized=17_650_000))
    supported = len(results)
    basic = evaluate(copy.deepcopy(lookup["second.partial"]["case"]))
    if (basic["remaining"], basic["cash"]) != (600, 7_584_331_500):
        raise RuntimeError("partial case does not produce the frozen control")
    for name, record in adversaries(lookup["second.split"], lookup["second.partial"]):
        probe(name, record, dict(status="unknown", cash=None, realized=None, remaining=None))
    if initial != pins():
        raise RuntimeError("Sources changed during review")
    return dict(synthetic=True, python=sys.version.split()[0], inputs=initial,
                tests=len(results), passed=len(results)-len(failures),
                consistent=supported, altered=len(results)-supported, failures=failures,
                observations={key: results[key] for key in ("second.partial", "second.split",
                              "uniform_route_change", "repeat_transaction", "omitted_final_sale")},
                outcomes=hashlib.sha256(json.dumps(results, sort_keys=True).encode()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", type=int)
    parser.add_argument("--verify", type=int)
    args = parser.parse_args()
    result = run()
    rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.record is not None:
        with (HERE / f"Links-{args.record}.json").open("x", encoding="utf-8", newline="\n") as f:
            f.write(rendered)
    if args.verify is not None:
        if (HERE / f"Links-{args.verify}.json").read_text(encoding="utf-8") != rendered:
            raise SystemExit("Receipt changed")
    print(result["passed"], "of", result["tests"], "passed")
    for label, detail in list(result["failures"].items())[:20]:
        print(label, detail)
    sys.exit(int(bool(result["failures"])))
