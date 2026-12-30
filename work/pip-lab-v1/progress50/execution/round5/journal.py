"""Single invented spot attempt. All amounts are integers. No external interfaces."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parent
SLOT = "weekly-001"
IDENTITY = {"slot": SLOT, "source": "fixture-spot-USDT", "pair": "SOL-USDT",
            "prior": "synthetic-week-168-v1"}
ENTRY, DUE, H = 608400, 694800, 3600
# Prices in cents, size in hundredths of a synthetic unit. Money in billionths of USDT.
CAP, FLOOR, MINIMUM = 620_000_000, 420_000_000, 100_000_000
APP = 0x53494D35


class Reused(ValueError):
    """Wrong stage, including a repeated or replacement attempt."""


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(items):
    out = {}
    for name, value in items:
        need(name not in out, "duplicate field")
        out[name] = value
    return out


def invalid_number(_):
    raise ValueError("noninteger")


def parse(raw, sale):
    need(type(raw) is bytes and 0 < len(raw) <= 8192, "missing or oversized")
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                     parse_float=invalid_number, parse_constant=invalid_number)
    fields = set(IDENTITY) | {"quote"} | ({"lows"} if sale else set())
    need(type(obj) is dict and obj.keys() == fields, "envelope")
    need(all(obj[k] == x for k,x in IDENTITY.items()), "identity")
    return obj


def quote(obj, sale, units):
    q = obj["quote"]
    numbers = "stamp received cents lots depth fee".split()
    need(type(q) is dict and set(q) == set(numbers + ["side","complete"]), "quote fields")
    need(all(type(q[k]) is int and 0 < q[k] <= 10**12 for k in numbers), "numeric field")
    due = DUE if sale else ENTRY
    need(q["stamp"] == due <= q["received"] <= due+2, "time")
    need(q["side"] == ("bid" if sale else "ask") and q["complete"] is True, "side or partial")
    lots = q["lots"]
    need(lots <= q["depth"] and lots <= 10000, "depth or size")
    # Round the 10 bp adverse move up on purchase, down on sale.
    px = q["cents"] * 999 // 1000 if sale else (q["cents"] * 1001 + 999) // 1000
    gross = px * lots * 100_000
    fee = gross // 1000
    need(MINIMUM <= gross <= 100_000_000_000 and q["fee"] == fee, "value or fee")
    if sale:
        need(lots == units, "changed quantity")
        return px, lots, gross-fee
    need(gross >= FLOOR and lots == CAP // (px*100_100), "purchase cap or rounding")
    stress = px * 85 * 999 // 100000
    need(stress*lots*100_000 >= MINIMUM, "stressed sale minimum")
    return px, lots, gross+fee


def no_breach(lows, buy):
    need(type(lows) is list and len(lows) == 24, "holding coverage")
    for i, item in enumerate(lows):
        need(type(item) is list and len(item) == 2 and all(type(x) is int for x in item), "low")
        t, low = item
        need(t == ENTRY + i*H and 0 < low <= 10**12, "holding hour")
        need(low*100 > 85*buy, "stop at hour " + str(i))


def target(path):
    p = Path(path).absolute()
    need(p == p.resolve() and p.is_relative_to(ROOT) and p.parent != ROOT and
         p.suffix == ".sqlite" and p.parent.is_dir(), "local fixture directory required")
    return p


def connect(p, write):
    mode = "rw" if write else "ro"  # Opening an existing journal must never recreate it.
    return sqlite3.connect(p.as_uri()+"?mode="+mode, uri=True, isolation_level=None, timeout=.15)


def create(path):
    p = target(path)
    with p.open("xb"):
        pass
    with closing(connect(p, True)) as db:
        db.execute("PRAGMA synchronous=FULL")
        db.executescript(f"""
            BEGIN IMMEDIATE;
            PRAGMA application_id={APP};
            CREATE TABLE events(
              seq INTEGER PRIMARY KEY CHECK(seq IN (1,2)),
              state TEXT NOT NULL, reason TEXT NOT NULL, digest TEXT NOT NULL,
              price INTEGER, lots INTEGER, amount INTEGER
            ) STRICT;
            CREATE TRIGGER fixed BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT,'immutable'); END;
            CREATE TRIGGER retained BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT,'immutable'); END;
            COMMIT;
        """)


def rows(db):
    need(db.execute("PRAGMA application_id").fetchone() == (APP,), "wrong register")
    return db.execute("SELECT seq,state,reason,price,lots,amount FROM events ORDER BY seq").fetchall()


def receipt(events):
    return dict(state=events[-1][1] if events else "ready", reason=events[-1][2] if events else "",
                debit=events[0][5] if events else None, credit=events[1][5] if len(events)==2 else None,
                events=len(events), unseen=0)


def read(path):
    with closing(connect(target(path), False)) as db:
        return receipt(rows(db))


def append(path, raw, sale):
    with closing(connect(target(path), True)) as db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        previous = rows(db)
        if (not sale and previous) or (sale and (len(previous)!=1 or previous[0][1]!="pending")):
            raise Reused("slot unavailable")
        digest = sha256(raw).hexdigest() if type(raw) is bytes else "absent"
        try:
            obj = parse(raw, sale)
            if sale:
                no_breach(obj["lows"], previous[0][3])
            price, lots, amount = quote(obj, sale, previous[0][4] if sale else None)
            state, why = ("fixture only" if sale else "pending"), ""
        except (UnicodeError, json.JSONDecodeError, RecursionError):
            state, why = ("unresolved" if sale else "rejected"), "invalid encoding or JSON"
            price = lots = amount = None
        except ValueError as exc:
            state, why = ("unresolved" if sale else "rejected"), str(exc)[:64]
            price = lots = amount = None
        db.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?)",
                   (len(previous)+1, state, why, digest, price, lots, amount))
        result = receipt(rows(db))
        db.execute("COMMIT")
        return result


def enter(path, raw):
    return append(path, raw, False)


def exit_attempt(path, raw):
    return append(path, raw, True)
