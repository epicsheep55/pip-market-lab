"""Additional diagnostic only. No substitutions or changes to the admission rules.

Every distinct OHLC value needs an observation. For a nonflat bar that
returns to its opening price, there must also be a second occurrence of
that price, after the excursion. A split across both initiator sides
requires at least two trades.
"""
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import verify as v


def floor(tokens):
    o, h, l, c, total, bought = [v.fixed(tokens[i]) for i in (1, 2, 3, 4, 5, 9)]
    by_price = len({o, h, l, c}) + int(o == c and h > l)
    by_direction = 1 + int(0 < bought < total)
    return max(by_price, by_direction)


def selftest():
    # No reads of files outside this folder. Fields mirror the corrected
    # synthetic example except where explicitly varied.
    t = v.clock("2026-08")
    first = f"{t},2,3,1.1,2.2,80,{t+v.US_HOUR-1},170,3,70,150,0".encode().split(b",")
    v.check_row(first, t)
    v.need(floor(first) == 4 and int(first[8]) == 3, "counterexample")
    seq = [(10, 20), (6, 30), (8, 11), (56, 22)]  # base and price in tenths
    v.need(sum(x for x, _ in seq) == 80 and sum(x * y for x, y in seq) == 1700 and
           sum(x for x, _ in seq[1:]) == 70 and sum(x * y for x, y in seq[1:]) == 1500,
           "four-trade witness")
    cases = (("2,3,1.1,2.2", "70", 4), ("2,3,1.1,2", "70", 4), ("2,3,2,2", "70", 3),
             ("3,3,2,2", "70", 2), ("2,2,2,2", "70", 2), ("2.0,2,2,2", "80", 1),
             ("2,2,2.000,2", "0", 1), ("3,3,2,3", "80", 3), ("3,3,2,2.5", "0", 3))
    for prices, bought, want in cases:
        cur = first.copy()
        cur[1:5] = prices.encode().split(b",")
        cur[9] = bought.encode()
        v.need(floor(cur) == want, "minimum observations")
    # Exhaust every nonempty sequence of up to five trades with three price levels
    # and both possible initiator sides. For each summary, find its exact minimum.
    from itertools import product
    observed = {}
    for n in range(1, 6):
        for prices in product((1, 2, 3), repeat=n):
            for buys in product((0, 1), repeat=n):
                sides = int(any(buys)) + int(not all(buys))
                summary = prices[0], max(prices), min(prices), prices[-1], sides
                observed.setdefault(summary, n)
    for (o, h, l, c, sides), n in observed.items():
        cur = first.copy()
        cur[1:5] = [str(p).encode() for p in (o, h, l, c)]
        cur[9] = b"70" if sides == 2 else b"0"
        v.need(floor(cur) == n, "enumeration")
    print("Synthetic observation floor PASS", len(cases), "examples and", len(observed),
          "summaries across", sum(6**k for k in range(1, 6)), "sequences")


def released(pin, receipt):
    # A separate authorizing file plus both operator and independent receipt pins
    # must exist before looking at the real inputs.
    release = v.release_guard(pin)
    v.need(v.SHA.fullmatch(receipt), "audit pin")
    audit = v.unique_json(v.local_bytes(HERE / "Audit.json", 100000, receipt))
    v.need(audit["manifest"] == pin and audit["freeze"] == release["freeze"] and
           audit["checker"] == release["checker"] and
           audit["release"] == v.digest((HERE / "Release.json").read_bytes()), "linkage")
    checked = 0
    flagged = []
    minimums = {}
    for ref, prior in zip(v.schedule(), audit["evidence"], strict=True):
        key = ref["file"]
        v.need(key == prior["file"], "name")
        body = v.local_bytes(v.SOURCE / key, 250000, prior["zip_sha256"])
        with ZipFile(BytesIO(body)) as z:
            csv = z.read(key[:-4] + ".csv")
        v.need(v.digest(csv) == prior["csv_sha256"], "data changed")
        for line in csv.splitlines():
            fields = line.split(b",")
            observed = int(fields[8])
            minimum = floor(fields)
            symbol = ref["symbol"]
            minimums[symbol] = min(minimums.get(symbol, observed), observed)
            if observed < minimum:
                flagged.append(dict(symbol=symbol, utc_open_us=int(fields[0]), count=observed, minimum=minimum))
            checked += 1
    v.need(checked == 20496, "scope mismatch")
    return dict(script=v.digest(Path(__file__).read_bytes()), audit=receipt, manifest=pin,
                bars=checked, minimum_trades=minimums, flags=flagged, consistent=not flagged,
                scope="Necessary observation count only. No exclusion, replacement, proof of fills or trading.")


if __name__ == "__main__":
    v.need(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and
           sys.version_info[:2] == (3, 12), "Python 3.12 -I -B -S")
    if len(sys.argv) == 1:
        selftest()
    else:
        v.need(len(sys.argv) in (4, 5) and sys.argv[1] == "--released" and
               sys.argv[4:] in ([], ["--record"]), "release required")
        findings = released(sys.argv[2], sys.argv[3])
        data = v.canon(findings)
        path = HERE / "ObservationAudit.json"
        if len(sys.argv) == 5:
            with path.open("xb") as dest:
                dest.write(data)
        v.need(path.read_bytes() == data, "observation receipt mismatch")
        print("Observation audit", v.digest(data), "flags", len(findings["flags"]))
        v.need(findings["consistent"], "insufficient observations")
