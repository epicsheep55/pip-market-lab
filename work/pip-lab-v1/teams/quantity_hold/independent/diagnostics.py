"""Postprocessing fixed before prices. Uses only the completed independent books."""
from datetime import datetime, UTC
from decimal import Decimal as D, getcontext
from hashlib import sha256
from pathlib import Path
import argparse
import json
import sys


HERE = Path(__file__).resolve().parent
REFERENCE = HERE.parents[1] / "spot_fit_213" / "kucoin_usdt.json"
MANIFEST = HERE / "DiagnosticsSeal.json"
getcontext().prec = 100


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def save(path, result):
    with path.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(dict(at=datetime.now(UTC).isoformat(), **result), out,
                  indent=2, sort_keys=True, default=str)
        out.write("\n")


def snapshot():
    src = json.loads(REFERENCE.read_bytes())
    require(src["currency"] == "USDT" and src["status"] == 200, "public reference")
    active = {r["chainId"]: r for r in src["items"] if r["isWithdrawEnabled"]}
    fixed_rows = {s: D(r["withdrawMinFee"]) for s, r in active.items() if D(r["withdrawFeeRate"]) == 0}
    floor = min(fixed_rows.values())
    require(floor == D(".5") and fixed_rows["sol"] == D("1.5"), "conditional withdrawal fees")
    names = sorted(k for k, value in fixed_rows.items() if value == floor)
    return dict(example=floor, enabled_at_example=names, sol_reference=fixed_rows["sol"],
                explanation="Illustrative reduction to terminal balances only. No proof of access or a fee quote.")


def inspect(record, fee):
    if record["cash"] is None:
        return None
    value = D(record["cash"])
    realized = value - D(8)
    by_month = {}
    by_symbol = {}
    for row in record["sales"]:
        month = datetime.fromtimestamp(row[3], UTC).strftime("%Y-%m")
        for book, key in [(by_month, month), (by_symbol, row[1])]:
            item = book.setdefault(key, dict(count=0, net=D(0), debits=D(0), credits=D(0)))
            item["count"] += 1
            item["debits"] += D(row[8])
            item["credits"] += D(row[9])
            item["net"] += D(row[10])
    for group in [by_month, by_symbol]:
        require(abs(sum((g["net"] for g in group.values()), D(0)) - realized) < D("1e-10"),
                "calendar or symbol attribution")
    return dict(transfer_room=max(D(0), realized),
                terminal_less_one_fee=value - fee, gain_less_one_fee=realized - fee,
                by_sale_month=by_month, by_coin=by_symbol)


def main():
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "use Python 3.12 -B")
    cli = argparse.ArgumentParser()
    cli.add_argument("mode", choices=["seal", "report"])
    cli.add_argument("--original", default="original")
    args = cli.parse_args()
    require(args.original.isidentifier(), "unknown run name")
    paths = [Path(__file__), HERE / "compare.py", HERE / "Seal.json", REFERENCE]
    known = {s.name: digest(s) for s in paths}
    rates = snapshot()
    if args.mode == "seal":
        save(MANIFEST, dict(files=known, conditions=rates))
        print("Sealed", digest(MANIFEST))
        return
    require(json.loads(MANIFEST.read_bytes())["files"] == known, "supplement changed")
    directory = HERE / args.original
    source = directory / "Replica.json"
    receipt = json.loads((directory / "Receipt.json").read_bytes())
    require(digest(source) == receipt["outputs"][source.name], "source changed")
    records = json.loads(source.read_bytes())
    accounts = {key: inspect(account, rates["example"]) for key, account in records.items()}
    save(directory / "Diagnostics.json", dict(seal=digest(MANIFEST), results=digest(source),
                                             conditions=rates, accounts=accounts))


if __name__ == "__main__":
    main()
