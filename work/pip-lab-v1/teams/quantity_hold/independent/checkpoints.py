"""Report anniversary cash using only recorded transactions before each cutoff."""
from decimal import Decimal as D, getcontext
from datetime import datetime, UTC
from pathlib import Path
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parent
getcontext().prec = 100


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def check(ok):
    if not ok:
        raise ValueError("unverified checkpoint accounting")


def read(path):
    return json.loads(path.read_bytes())


def as_of(account, stamp):
    check(account["unresolved"] is None)
    when = int(datetime.fromisoformat(stamp).replace(tzinfo=UTC).timestamp())
    entries = [r for r in account["sales"] if r[2] < when]
    sales = [r for r in entries if r[3] < when]
    carry = [r for r in entries if r[3] >= when]
    check(len(carry) <= 1)
    booked = sum((D(r[10]) for r in sales), D(0))
    debit = sum((D(r[8]) for r in entries), D(0))
    credit = sum((D(r[9]) for r in sales), D(0))
    idle = D(8) + credit - debit
    held_cost = D(carry[0][8]) if carry else D(0)
    check(abs(D(8) + booked - idle - held_cost) < D("1e-10"))
    check(abs((D(sales[-1][11]) if sales else D(8)) - D(8) - booked) < D("1e-10"))
    return dict(purchases=len(entries), sales=len(sales), closed_gain=booked, start_plus_closed_net=D(8) + booked,
                all_debits=debit, closed_credits=credit, available_cash=idle, outstanding_debit=held_cost,
                open_coin=carry[0][1] if carry else None, open_units=carry[0][5] if carry else None)


if __name__ == "__main__":
    check(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode)
    name = sys.argv[1] if len(sys.argv) > 1 else "original"
    check(name.isidentifier())
    directory = ROOT / name
    raw = directory / "Replica.json"
    check(digest(raw) == read(directory / "Receipt.json")["outputs"][raw.name])
    cases = read(raw)
    cutoffs = ("2026-08-01", "2026-12-01")
    report = {stamp: {k: as_of(v, stamp) for k, v in cases.items() if k.startswith(("prior/", "all/"))}
              for stamp in cutoffs}
    for k, record in report[cutoffs[0]].items():
        if k.startswith("prior/"):
            check(record == report[cutoffs[0]]["all/" + k[6:]])
            check(abs(report[cutoffs[1]][k]["available_cash"] - D(cases[k]["cash"])) < D("1e-10"))
    with (directory / "Checkpoints.json").open("x", encoding="utf-8", newline="\n") as out:
        json.dump(dict(at=datetime.now(UTC).isoformat(), stamps_exclusive_utc=report,
                       code=digest(Path(__file__)), source=digest(raw), plan=digest(ROOT / "ReleaseInstruction.json")),
                  out, default=str, sort_keys=True, indent=2)
        out.write("\n")
    for stamp in cutoffs:
        for key in ("prior/10/lot", "prior/10/frac", "prior/10/sol", "all/10/lot"):
            print(stamp, key, report[stamp][key])
