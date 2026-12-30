"""Copy only published reference-only data into a small anonymous offline extract."""
import csv
from datetime import datetime
import gzip
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
PUBLIC = HERE.parents[3] / "outputs"
PLAN = "8217300ead10ab86713e6e13d8765f1418e2465668c244d5566a126b656d4f88"
PINS = {
    "Pip-Strategy-Trials/Price-coverage.csv": "8fae15c9603e4ba7b6d9227e533566909aa0516695e1ae4dcd3c0a9b74ed7f62",
    "Pip-Strategy-Trials/Market-summary.csv": "939c32c115acd322ce7a1b772febcc4f6bd62a556e752f15a31211325473c05c",
    "Pip-Strategy-Trials/Protocol.md": "0bb03cad3f0fffb1d29a3bcbbb7e8e041f8bf4f73115161771742dfc6ba69a18",
    "Pip-Strategy-Trials/Collection.md": "8aab53451671e42acd085685c676788beda2da670d5840137fcc903e51dad3f4",
    "Pip-Forward-Check/Study.zip": "7ebd3c9ba469cc5a1bf51f18c1c536582f6cc20da323e7eaa78644e07a7ba91c",
    "Pip-Leap/Routes/Both/Summary.csv": "a818ba252bf643fa2da1dba5abdf6bf1282f6c44fc9b10c2702a4cdd38e98089",
    "Pip-Leap/Readiness/Both/a.json": "eef71d5b7e62639c0942e95ce9d6455b55229698ff60370bfbf3ff1a2cbebc4f",
    "Pip-Leap/Readiness/Both/b.json": "8632dc83501c07142c0769595c647586a3434324961b2d7f95147d43e3cf9de4",
}
BUNDLE = HERE / "evidence.json.gz"


def need(test, message):
    if not test:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encoded(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def source(name):
    path = PUBLIC / name
    need(path.resolve() == path and path.is_file() and path.stat().st_size < 4_000_000, name)
    raw = path.read_bytes()
    need(digest(raw) == PINS[name], name)
    return raw


def table(name):
    return csv.DictReader(io.StringIO(source(name).decode("utf-8-sig")))


def clock(iso):
    t = datetime.fromisoformat(iso)
    need(t.utcoffset() is not None and t.utcoffset().total_seconds() == 0 and not t.microsecond, "UTC")
    return int(t.timestamp())


def yn(value):
    need(value in {"yes", "no"}, "flag")
    return value == "yes"


def project(rows):
    # The only row-level source is a public market CSV. Assign one local integer
    # per mint and per exact market identity. No address is retained.
    selected = [r for r in rows if r["study"] == "Later" and r["reference_only"] == "yes"]
    selected.sort(key=lambda r: (clock(r["utc"]), int(r["cycle"])))
    coins, pools, cases = {}, {}, []
    for r in selected:
        key = tuple(r[k] for k in ("mint", "pair", "quote", "dex"))
        need(all(key), "unidentified public market")
        coin = coins.setdefault(key[0], len(coins) + 1)
        market = pools.setdefault(key, len(pools) + 1)
        need(r["original_size"] == "", "unexpected reference sizing")
        need(r["state"] in {"priced", "not revisited"}, "state")
        detail = (r["later_price_utc"], r["follow"], r["elapsed"], r["close"], r["move"])
        if r["state"] == "priced":
            need(all(detail), "missing fields")
            end = [clock(detail[0]), int(detail[1]), *detail[2:]]
        else:
            need(not any(detail), "latent observation")
            end = None
        cases.append([r["group"], int(r["minutes"]), coin, market, clock(r["utc"]), int(r["cycle"]),
                      clock(r["price_utc"]), r["open_price"], int(r["retained"]), yn(r["route"]),
                      yn(r["both_risks"]), yn(r["original_approval"]), end])
    return cases


def build():
    need(digest((HERE / "Plan.md").read_bytes()) == PLAN, "study design")
    for file in ("Protocol.md", "Collection.md"):
        source("Pip-Strategy-Trials/" + file)
    anchors = project(table("Pip-Strategy-Trials/Price-coverage.csv"))
    summary = [r for r in table("Pip-Strategy-Trials/Market-summary.csv") if r["study"] == "Later"]
    routes = list(table("Pip-Leap/Routes/Both/Summary.csv"))
    windows = [json.loads(source(f"Pip-Leap/Readiness/Both/{suffix}.json")) for suffix in ("a", "b")]
    with ZipFile(io.BytesIO(source("Pip-Forward-Check/Study.zip"))) as z:
        paired = [json.loads(z.read(f"paired-{suffix}.json")) for suffix in ("a", "b")]
    return dict(anchors=anchors, summary=summary, routes=routes, windows=windows, paired=paired,
                sources=PINS, design=PLAN)


if __name__ == "__main__":
    data = encoded(build())
    if BUNDLE.exists():
        need(gzip.decompress(BUNDLE.read_bytes()) == data, "different saved evidence")
    else:
        with BUNDLE.open("xb") as out:
            out.write(gzip.compress(data, compresslevel=9, mtime=0))
    print("Anonymous data SHA-256", digest(data))
