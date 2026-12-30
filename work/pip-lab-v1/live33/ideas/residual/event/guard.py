"""Check archived account identity once and test the event interface on in-memory ledgers."""
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
TEST = run_path(str(HERE/"fixtures.py"))
API = TEST["API"]
OLD, MAIN = API["OLD"], API["MAIN"]
FEEDS = ("kucoin","binance")
STARTS = ("full","restart")
FEES = ("0","200")
ORIGINAL = set(product(STARTS,FEEDS,FEES))
CURRENT = set(product(STARTS,FEEDS,FEEDS,FEES))


def guard(rows, columns, expected):
    found = set()
    for row in rows:
        key = tuple(row[c] for c in columns)
        if key in found:
            raise ValueError(f"Duplicate account {key}")
        if key not in expected:
            raise ValueError(f"Unexpected account {key}")
        found.add(key)
    if found != expected:
        raise ValueError(f"Missing accounts {sorted(expected-found)}")
    return rows


def guarded_rows(root, pins, name):
    """Use the archived result reader and require one row per expected account key."""
    if name=="Accounts.csv" and root!=OLD or name=="Results.csv" and root!=MAIN:
        raise ValueError("Account source and path disagree")
    rows = list(API["rows"](root,pins,name))
    if name=="Accounts.csv":
        return guard(rows,("window","feed","micro"),ORIGINAL)
    if name=="Results.csv":
        return guard(rows,("window","signal","execution","micro"),CURRENT)
    return rows


def audit():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    first = json.loads((HERE/"InitialFixture.json").read_bytes())
    assert first==TEST["probe"]()
    assert first["accepted_mutations"]==["missing_original","duplicate_original"]
    hardened = TEST["probe"](guarded_rows)
    assert not hardened["accepted_mutations"]
    assert set(hardened["rejected"])==set(TEST["NEGATIVE"])
    assert TEST["evaluate"]()==TEST["evaluate"](guard=guarded_rows)
    sample = [dict(zip(("window","feed","micro"),k,strict=True)) for k in sorted(ORIGINAL)]
    for changed in (sample[:-1]+[sample[0]],sample[:-1]+[dict(sample[-1],micro="999")]):
        try:
            guard(changed,("window","feed","micro"),ORIGINAL)
        except ValueError:
            continue
        raise AssertionError("A wrong original key escaped at unchanged row count")
    # The only actual data check is membership in the signed original account table.
    release = json.loads(API["read"](OLD/"Result.json",API["RELEASE"]))
    accounts = guarded_rows(OLD,release["files"],"Accounts.csv")
    return dict(original=dict(receipt=API["RELEASE"],accounts=release["files"]["Accounts.csv"],
                              expected=len(ORIGINAL),distinct=len(accounts),missing=0,duplicates=0),
                synthetic=hardened,same_count_mutations_rejected=2,
                valid_output_unchanged=True,real_event_accounts_recalculated=0,
                local={name:sha256((HERE/name).read_bytes()).hexdigest()
                       for name in ("verify.py","fixtures.py","InitialFixture.json")})


def verify():
    if audit()!=json.loads((HERE/"Guard.json").read_bytes()):
        raise ValueError("Source guard evidence mismatch")
    print("Eight unique original accounts. Ten invalid inputs rejected. Exact sign cases passed.")


if __name__=="__main__":
    verify()
