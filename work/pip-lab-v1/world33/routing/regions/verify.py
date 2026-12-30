"""Reproduce the extended inventory without executing another team's code."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
TEAM = HERE.parent
EXTRA = TEAM.parent / "opportunity/regions"
PINS = {
    "first/source.json": "c9e6a221b8eec80f081cec7e671611f8b59c6cd984247635f44b955bba270704",
    "first/rows.jsonl": "4a89a8f7d0b6c9a0cbc11793efefc0fd5f2835da6b9ea4b02da99e2cb4f3f027",
    "Plan.md": "287a79a86274e2b07e9abde77355bbdc67c3a7f27546141985f3228edff1cbfc",
    "Freshness.md": "1ad72233cf79f25018b7f33aed59c948ad8b19028e6ad128ad759cc02826a067",
}


def local(name):
    return run_path(str(TEAM / name))


def inventory():
    audit = local("verify.py")
    records = [row for team in audit["PINS"] for row in audit["expand"](team)[0]]
    files = {}
    for name, pin in PINS.items():
        data = (EXTRA / name).read_bytes()
        if sha256(data).hexdigest() != pin:
            raise ValueError(f"Changed regional evidence in {name}")
        files[name] = data
    additions = [json.loads(line) for line in files["first/rows.jsonl"].splitlines()]
    assert len(additions) == json.loads(files["first/source.json"])["rows"] == 829
    return records, additions


def observed(resolve):
    original, extra = inventory()
    rows = original + extra
    output = resolve(rows)
    assert len(output) == len(rows) == 11624
    assert output[::-1] == resolve(reversed(rows))
    prior = local("identity.py")["resolve"](original)
    for a, b in zip(prior, output[:len(original)], strict=True):
        for key in ("listing_id", "issuer_id", "security_id", "price_usable", "prior_usable",
                    "dual_listed", "duplicate", "price_conflict", "identity_conflict"):
            assert a[key] == b[key], key
    assert len({o["listing_id"] for o in output if o["listing_id"]}) == len(rows)
    flags = {k: sum(o[k] for o in output) for k in
             ("identity_conflict", "price_conflict", "duplicate", "dual_listed",
              "shareclass_linked", "freshness_conflict", "name_collision",
              "symbol_collision", "price_usable", "prior_usable")}
    assert flags == dict(identity_conflict=0, price_conflict=0, duplicate=0, dual_listed=0,
                         shareclass_linked=17, freshness_conflict=2, name_collision=1038,
                         symbol_collision=472, price_usable=1368, prior_usable=0)
    counts = {}
    for key in ("symbol", "name"):
        groups = Counter(r[key] for r in rows)
        counts[key] = sum(n > 1 for n in groups.values())
        assert all(o[key + "_collision"] == (groups[r[key]] > 1) for r, o in zip(rows, output))
    assert counts == {"symbol": 233, "name": 323}
    classes, stale, by_code = defaultdict(set), set(), {}
    for r, o in zip(rows, output):
        if r.get("figi") is None:
            assert o["shareclass_id"] is None and not o["shareclass_linked"]
            continue
        assert o["scope"] == "openfigi" and o["issuer_id"] is None
        assert o["shareclass_id"] == "figi:" + r["shareclass_figi"]
        assert not o["price_usable"] and not o["prior_usable"]
        label = r["venue"] + "/" + r["symbol"]
        by_code[label] = o
        if o["freshness_conflict"]:
            stale.add(label)
        classes[r["shareclass_figi"]].add(label)
    assert len(classes) == 1357 and len(by_code) == 1366
    assert stale == {"XTAE/RADA", "XTSE/AXU"}
    linked = sorted(sorted(labels) for labels in classes.values() if len(labels)>1)
    assert len(linked) == 8
    assert sorted(map(len, linked)) == [2]*7 + [3]
    assert all(by_code[s]["shareclass_linked"] for group in linked for s in group)
    assert by_code["XLON/TRI"]["shareclass_id"] != by_code["XPAR/TRI"]["shareclass_id"]
    assert by_code["XPAR/EL"]["shareclass_id"] == by_code["XETR/ESL"]["shareclass_id"]
    return dict(rows=len(rows), distinct_keys=len(rows), original=len(original), additional=len(extra),
                markets=len({r["country"] for r in rows}), by_country=dict(Counter(r["country"] for r in rows)),
                common=sum(r["kind"] == "common" for r in rows), missing_prices=len(rows)-flags["price_usable"],
                flags=flags, literal_labels_repeated=counts, legacy=sorted(stale), classes=len(classes),
                linked_groups=linked)


def check():
    ns = local("regions/identity.py")
    return dict(observed=observed(ns["resolve"]), independent_venue=local("barriers/regions.py")["check"](),
                independent_class=local("critic/regions.py")["check"](),
                resolvers={name: sha256((TEAM/name).read_bytes()).hexdigest()
                           for name in ("identity.py", "regions/identity.py")})


if __name__ == "__main__":
    actual = check()
    stored = json.loads((HERE/"Result.json").read_text(encoding="utf-8"))
    if json.loads(json.dumps(actual)) != stored:
        raise ValueError("Changed regional audit result")
    print(json.dumps(actual["observed"], sort_keys=True))
