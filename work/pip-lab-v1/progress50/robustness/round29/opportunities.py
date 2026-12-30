"""Index prior decisions. Compute only missing appointments under the original terms."""
from collections import Counter
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import sys

HOME = Path(__file__).resolve().parent
ROOT = HOME.parents[1]
SOURCE = ROOT / "source"
OLD = ROOT / "ideas/round25"
PRIOR = ROOT / "ideas/round27"
PINS = {
    "source/Agreement.json": "a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3",
    "source/Cost-inputs.json": "5f88e41b15d5321b4c6a43a018d9d8ce05b6acef86850dfb3ab9340afa9ecf01",
    "source/Choices.json": "ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c",
    "ideas/round25/Agreement.json": "06ca4157ecc44a62128aa8cf62d98a08e1d184b574912ffc4508d822916261f9",
    "ideas/round27/Agreement.json": "c8e21b3714da34eccfcc7e5788d2e81622e9d60bfa4c807c17596834bdff6dba",
    "ideas/round27/retest/daycache.py": "c117f6fa76b022b6aa96272b1a9bd712607e6fe06b209935796517608de16cb5",
}


def verify(path, digest):
    assert path == path.resolve() and path.is_relative_to(ROOT)
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == digest, path.name
    return raw


def guard():
    assert __debug__ and sys.version_info[:2] == (3, 12)
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode


def prepare():
    guard()
    for name, digest in PINS.items():
        verify(ROOT / name, digest)
    for name, digest in json.loads((SOURCE / "Cost-inputs.json").read_bytes()).items():
        verify(ROOT / name, digest)
    for folder in (SOURCE, OLD, PRIOR):
        proof = json.loads((folder / "Agreement.json").read_bytes())
        manifest = json.loads(verify(folder / "Receipt.json", proof["primary"])) if folder == SOURCE else proof
        for name in ("Accounts.csv", "Reviews.csv", "Sales.csv"):
            verify(folder / name, manifest["files"][name])
    decisions = json.loads((SOURCE / "Choices.json").read_bytes())
    verify(SOURCE / "Picks.csv", decisions["files"]["Picks.csv"])
    sys.path[:0] = [str(SOURCE), str(PRIOR / "retest")]
    import costs as c
    from daycache import Days
    assert c.audit() == c.data(SOURCE / "Cost-inputs.json")
    picks = list(c.rows(SOURCE / "Picks.csv"))
    assert [c.v.epoch(p["decision"]) for p in picks] == list(range(c.L, c.U, 6*c.H))
    ku, rules, _, _ = c.module["inputs"]()
    days = Days(c, rules)
    days.ledger(SOURCE, "source")
    days.ledger(OLD, "round25")
    days.older()
    earlier = c.data(PRIOR / "Agreement.json")
    prior_receipt = json.loads(verify(PRIOR / "retest/Receipt.json", earlier["primary"]))
    verify(PRIOR / "retest/New.csv", prior_receipt["new_hash"])
    added = list(c.rows(PRIOR / "retest/New.csv"))
    assert len(added) == earlier["newly_priced"] == 2
    for row in added:
        k = row["feed"], int(row["micro"]), row["decision"], row["symbol"]
        assert k not in days.cache and D(row["cap"]) == c.TICKET and row["status"] == "close"
        days.cache[k] = (row["status"], None, "round27")
    out = []
    for feed in ("kucoin", "binance"):
        if feed == "kucoin":
            market = ku
            del ku
        else:
            market = c.alternative()
        assert all(all(t in market[s] for t in range(c.L-168*c.H, c.U, c.H)) for s in c.v.TICKERS)
        for micro in (0, 200):
            for p in picks:
                if not p[feed] or c.v.epoch(p["decision"]) + 25*c.H >= c.U:
                    continue
                info = dict(feed=feed, micro=micro, decision=p["decision"], symbol=p[feed])
                status, rec, used = days.lookup(info, D(8), market)
                terms = dict(zip(c.SOLD, rec, strict=True)) if rec else dict.fromkeys(c.SOLD, "")
                out.append(dict(**info, status=status, **terms,
                                origin="new" if used == "computed" else used))
        del market
    assert len(out) == len({(r["feed"], r["micro"], r["decision"]) for r in out})
    assert len(days.new) == sum(r["origin"] == "new" for r in out)
    content = c.table(out)
    manifest = dict(inputs=PINS, scope=c.hashed(HOME / "Scope.md"),
                    program=c.hashed(HOME / "opportunities.py"), table=sha256(content).hexdigest(),
                    size=len(out), origin=Counter(r["origin"] for r in out),
                    statuses=Counter(r["status"] for r in out), cap=str(c.TICKET),
                    unresolved=0, missing=0)
    return content, c.pack(manifest)


def execute(record=False):
    content, receipt = prepare()
    assets = {"Opportunities.csv": content, "Prices.json": receipt}
    if record:
        assert not any((HOME / name).exists() for name in assets)
    for name, raw in assets.items():
        if record:
            with (HOME / name).open("xb") as f:
                f.write(raw)
        digest = sha256(raw).hexdigest()
        verify(HOME / name, digest)
        print(name, digest)
    print(receipt.decode())


if __name__ == "__main__":
    guard()
    assert sys.argv[1:] in (["record"], ["verify"])
    execute(sys.argv[1] == "record")
