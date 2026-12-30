"""Independent hostile-input checks for the isolated native synthetic pair."""
from copy import deepcopy
from decimal import localcontext
from hashlib import sha256
from pathlib import Path
import json
from runpy import run_path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
EXPECTED = dict(status="priced_fixture", reason="after_cost_veto", authority=False, synthetic=True,
                entry_input=400000, entry_nominal=400000, entry_minimum=397000, reverse_input=397000,
                reverse_nominal=397000, reverse_minimum=394023, assumed_fees_micro_usd=40000,
                net_before_rent_micro_usd=354023, required_net_micro_usd=380000)


def require(good, label):
    if not good:
        raise AssertionError(label)


class Alias(str):
    """A non-JSON in-process key that compares equal to the original field."""
    def __hash__(self):
        return hash("cycle")

    def __eq__(self, other):
        return other == "cycle"


def renamed(row):
    forged = dict(row)
    forged[Alias("other")] = forged.pop("cycle")
    return forged


def prior_failures():
    # Replay the two archived definitions with the original relative paths.
    first = ROOT / "first"
    sources = {"adapter.py": "9fbfb0fdb07d6266887a666ea7d388a1a8f59e788df65a5419ec5f92b85569bf",
               "offline.py": "0e3fc57a732b6e5657a888ad85459a760cb00d859ce76643ab0352cd13dcfb34"}
    for name, pin in sources.items():
        require(sha256((first / name).read_bytes()).hexdigest() == pin, "altered archived source")
    env = dict(__file__=str(ROOT / "offline.py"), __name__="__main__")
    exec(compile((first / "offline.py").read_bytes(), str(first / "offline.py"), "exec"), env)
    env["run_path"] = lambda path: run_path(str(first / "adapter.py")
                                           if Path(path) == ROOT / "adapter.py" else path)
    old, row = env["load_fixture"]()
    require(old(**row) == EXPECTED and old(**renamed(row)) == EXPECTED, "original key alias")
    with localcontext() as ctx:
        ctx.prec = 1
        require(old(**row)["status"] == "hold", "original precision dependence")
    return 2


def check(assess=None, kwargs=None):
    before = prior_failures()
    load = run_path(str(ROOT / "offline.py"))["load_fixture"]
    if assess is None and kwargs is None:
        assess, kwargs = load()
    require(callable(assess) and type(kwargs) is dict, "fixture interface")
    keep = deepcopy(kwargs)
    require(keep["cycle"] == 17 and keep["plan"].amount == .40, "unexpected study")
    expected_keys = {"profile", "candidate", "cycle", "proof", "plan", "point", "entry", "reverse", "clocks"}
    require(set(keep) == expected_keys, "input schema")
    holds = {}
    accepted = 0

    def valid(row):
        nonlocal accepted
        result = assess(**row)
        require(result == EXPECTED and all(type(result[key]) is type(value)
                for key, value in EXPECTED.items()), "result changed")
        accepted += 1
        return result

    def hold(group, label, row, expected_reason=None):
        out = assess(**row)
        require(type(out) is dict and set(out) == {"status", "reason", "synthetic", "authority"}
                and out["status"] == "hold" and out["synthetic"] is True and out["authority"] is False
                and out["reason"] in expected_keys | {"envelope", "evidence", "review"}
                and (expected_reason is None or out["reason"] == expected_reason),
                (group, label, "unheld, leaked or misclassified"))
        holds[group] = holds.get(group, 0) + 1

    valid(kwargs)
    valid(deepcopy(keep))
    hold("envelope", "non-string alias", renamed(keep), "envelope")
    for key in expected_keys:
        hold("envelope", "missing " + key, {k: v for k, v in keep.items() if k != key}, "envelope")
    for key in ("authority", "approved", "quote_full", "claim", "reader", "request"):
        hold("envelope", key, keep | {key: True}, "envelope")
    for precision in (1, 2, 6, 28):
        with localcontext() as ctx:
            ctx.prec = precision
            valid(keep)
            fresh_assess, fresh_row = load()
            require(fresh_assess(**fresh_row) == EXPECTED, "loader depends on ambient precision")
    probes = run_path(str(HERE / "probes.py"))
    for group in ("profiles", "bindings", "bodies", "clocks"):
        for label, changes in probes[group](keep):
            hold(group, label, keep | changes)

    for side in ("entry", "reverse"):
        text = json.dumps(keep[side], separators=(",", ":"))
        valid(keep | {side: text})
        valid(keep | {side: json.dumps(keep[side], sort_keys=True, indent=2)})
        marker = '"inAmount":'
        require(text.count(marker) >= 2, "missing public route amounts")
        for i in (text.index(marker), text.rindex(marker)):
            forged = text[:i] + '"\\u0069nAmount":"399999",' + text[i:]
            require(json.loads(forged) == keep[side], "lossy JSON control")
            hold("json", side + "_duplicate", keep | {side: forged}, side)
        for label, body in (("bad_root", "[]"), ("truncated", text[:-1]), ("trailing", text+" {}"),
                            ("oversize", " "*196609+text), ("constant", '{"bad":NaN}'),
                            ("wrong_type", text.encode()), ("too_deep", {"x": [[[[[[]]]]]]})):
            if label == "too_deep":
                for _ in range(20):
                    body = {"x": body}
            hold("json", side + "_" + label, keep | {side: body}, side)
    valid(keep | {side: json.dumps(keep[side]) for side in ("entry", "reverse")})

    fixture = run_path(str(ROOT / "barriers/build.py"))
    tools, api = fixture["_components"]()
    make = tools["direct"].direct_build
    c, point = keep["candidate"], keep["point"]
    # Verify a second complete body against the actual decoder before
    # presenting it to the sealed assessor with the same reverse lot.
    other = make(False, 400000, 399999, point, c.token_program, c.pair)
    api["_route"](c, other, c.quote_mint, c.mint, 400000, 399999)
    require(api["measure"](other, point, c, c.quote_mint, c.mint, 400000, usdc=1.)[0] == 397000
            and other["otherAmountThreshold"] == keep["entry"]["otherAmountThreshold"]
            and other != keep["entry"], "alternate nominal did not decode")
    hold("cross_binding", "distinct equivalent lot", keep | {"entry": other}, "entry")
    hold("cross_binding", "equivalent lot as text", keep | {"entry": json.dumps(other)}, "entry")
    for raw in (396999, 397001, 400000):
        alternative = make(True, raw, raw, point, c.token_program, c.pair)
        require(api["measure"](alternative, point, c, c.mint, c.quote_mint, raw, usdc=1.)[0]
                == (raw * 397 + 399)//400, "alternate reverse did not decode")
        hold("cross_binding", "other valid reverse", keep | {"reverse": alternative}, "reverse")
    other_point = tools["owners"]["B"]
    alternate_pair = dict(entry=make(False, 400000, 400000, other_point, c.token_program, c.pair),
                          reverse=make(True, 397000, 397000, other_point, c.token_program, c.pair))
    hold("cross_binding", "both bodies moved", keep | alternate_pair, "entry")
    hold("cross_binding", "both bodies and point", keep | alternate_pair | dict(point=other_point), "point")

    # A prior response cannot replace either input or become a fresh approval.
    released = valid(keep)
    hold("handoff", "prior output as input", released, "envelope")
    released.update(authority=True, status="verified")
    valid(keep)
    hold("handoff", "mutated approval", keep | released, "envelope")
    mutable = deepcopy(keep)
    valid(mutable)
    mutable["entry"]["routePlan"][0]["swapInfo"]["outAmount"] = "399999"
    hold("handoff", "changed entry after review", mutable, "entry")
    mutable["reverse"] = {}
    hold("handoff", "earliest refusal", mutable, "entry")
    mutable["profile"]["connected"] = True
    hold("handoff", "changed profile first", mutable, "profile")
    valid(keep)
    require(kwargs == keep, "caller inputs changed")
    return dict(original_failures=before, holds=holds, total_holds=sum(holds.values()),
                accepted_controls=accepted, equivalent_lot_separately_decodes=True,
                fee_shortfall_micro_usd=380000-354023, external_calls=0, authority=False)


if __name__ == "__main__":
    print(check())
