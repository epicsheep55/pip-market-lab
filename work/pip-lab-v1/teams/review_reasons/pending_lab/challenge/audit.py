"""Independent unit conservation check for fixed synthetic PIP-43 illustrations."""
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
LAB = HERE.parent
LIVE = HERE.parents[5] / "outputs" / "crypto_consensus" / "live"
START_CASH = 7_500_000
START_NATIVE = 10_000_000
NATIVE_USD = 50
FEE = 5_000
# Signed changes in atomic quantities, one per unique event, including a fee-only failure.
CHANGES = (
    (-500_000, -FEE, 10),
    (320_000, -FEE, -5),
    (200_000, -FEE, -5),
    (0, -FEE, 0),
)


def require(condition, context):
    if not condition:
        raise ValueError(context)


def money(nanodollars):
    require(type(nanodollars) is int, "fractional nanodollar in synthetic case")
    value = abs(nanodollars)
    return ("-" if nanodollars < 0 else "") + f"{value // 10**9}.{value % 10**9:09d}"


def expected(count):
    """Conserve marked cash + native units + unsold basis at constant fixture rates."""
    require(0 <= count <= len(CHANGES), "event count")
    events = CHANGES[:count]
    cash, native, units = [sum(row[k] for row in events) for k in range(3)]
    initial_cost = -CHANGES[0][0] * 1000 - CHANGES[0][1] * NATIVE_USD
    basis, remainder = divmod(initial_cost * units, CHANGES[0][2])
    require(remainder == 0, "fixture requires exact unit basis")
    realized = cash * 1000 + native * NATIVE_USD + basis
    return dict(cash_micro=START_CASH + cash, native=START_NATIVE + native, raw=units,
                basis_usd=money(basis), realized_usd=money(realized),
                fills=sum(row[2] != 0 for row in events), receipts=count)


def differences(actual, target):
    mismatch = []
    for key, expected_value in target.items():
        value = actual[key]
        if key.endswith("_usd"):
            equal = type(value) is str and Fraction(value) == Fraction(expected_value)
        else:
            equal = type(value) is type(expected_value) and value == expected_value
        if not equal:
            mismatch.append(key)
    return mismatch


def negative_controls():
    """Mutate only balances so a correct receipt count cannot mask a repeated posting."""
    failures = []
    for i, (dcash, dnative, dunits) in enumerate(CHANGES, 1):
        correct = expected(i)
        doubled = dict(correct, cash_micro=correct["cash_micro"] + dcash,
                       native=correct["native"] + dnative, raw=correct["raw"] + dunits)
        found = differences(doubled, correct)
        require(set(found) == ({"cash_micro", "native", "raw"} if dunits else {"native"}),
                f"missed duplicate {i}")
        failures.append({"duplicated_event": i, "caught": found})
    return failures


def check_sequence(name, *needles):
    source = (LIVE / name).read_bytes()
    tail = source.decode("utf-8-sig")
    for needle in needles:
        _, match, tail = tail.partition(needle)
        require(match, (name, needle))
    return sha256(source).hexdigest()


def source_checks():
    return {
        "book.py": check_sequence("book.py", "def apply_failed_fee(", 'if signature in s["receipts"]:',
            '"Conflicting duplicate receipt"', "return False", 's.update(lamports=s["lamports"] - fee',
            "def apply(", 'if signature in s["receipts"]:', '"Conflicting duplicate receipt"',
            "return False", 'lot["raw"] += units', 's.update(usdc=s["usdc"] + cash'),
        "orders.py": check_sequence("orders.py", "def _finish(", "json.loads(lines[-1])",
            'self._write({**self.data, "pending": None', "async def reconcile(", "if receipt is None:",
            'return "pending"', "book.apply_failed_fee(", "book.sync()", "archive_receipt(",
            'self._finish("failed"', "book.apply(", "book.sync()", "archive_receipt(",
            'self._finish("finalized"', 'time.time() - p["at"] > 180',
            'p["last_height"] + 32 < height', "await rpc.receipt(", "await rpc.balances(",
            'self._finish("expired"'),
        "ledger.py": check_sequence("ledger.py", "def archive_receipt(", "signature TEXT UNIQUE",
            "if stored:", "for k in _CORE", 'previous["block_utc"] == row["block_utc"]',
            "INSERT INTO receipts("),
    }


def torn_line():
    """A partial JSON line differs from the atomic-boundary model. Use bytes only."""
    full = b'{"event":"example"}\n'
    require(json.loads(full.splitlines()[-1]) == {"event": "example"}, "whole line")
    rejected = []
    for length in range(1, len(full)):
        try:
            json.loads((full + full[:length]).splitlines()[-1])
        except json.JSONDecodeError:
            rejected.append(length)
    require(rejected == list(range(1, len(full) - 1)), "unexpected torn-line behavior")
    return {"full_line_bytes_including_newline": len(full), "incomplete_json_rejected": len(rejected),
            "complete_json_without_newline_parses": True}


LABELS = ("BUY", "TAKE_PROFIT_1", "HARD_STOP", "FAILED_BUY")
BOUNDARIES = ("before_booking", "after_booking", "after_archive", "after_marker")


def snapshot(i, book=False, archive=False, marker=False, pending=False):
    return {**expected(i + int(book)), "archived": i + int(archive),
            "markers": i + int(marker), "pending": pending}


def compare(paths):
    count = fields = 0
    require(set(paths) == set(BOUNDARIES), "unexpected boundary labels")
    for boundary, name in enumerate(BOUNDARIES):
        rows = paths[name]
        require(tuple(row["action"] for row in rows) == LABELS, f"bad sequence in {name}")
        for i, row in enumerate(rows):
            final = snapshot(i, True, True, True, False)
            targets = {
                "before": snapshot(i),
                "interrupted": snapshot(i, boundary >= 1, boundary >= 2, boundary >= 3, True),
                "recovered": final,
                "replay": final,
            }
            for phase, target in targets.items():
                mismatch = differences(row[phase], target)
                require(not mismatch, (name, row["action"], phase, mismatch))
                count += 1
                fields += len(target)
    return {"snapshots": count, "fields": fields}


def compare_other(result):
    control = result["control"]
    require(len(control) == 4, "control length")
    for i, row in enumerate(control, 1):
        require(not differences(row, snapshot(i)),
                f"uninterrupted event {i}")
    dup = result["duplicate"]
    require(not differences(dup["unavailable_and_conflicting"], snapshot(0, book=True, pending=True)),
            "conflicting recovery")
    require(dup["reason"] == "Conflicting duplicate receipt", "conflict reason")
    require(not differences(dup["matching_after_200s"], snapshot(0, True, True, True)),
            "matching late receipt")
    expiry = result["expiry"]
    require(not differences(expiry["ending"], snapshot(0, marker=True)), "expiry changes")
    require(expiry["locked_after_cutoff"] is True and expiry["sufficient_evidence"] == "expired" and
            expiry["buy"] == expiry["protective_exit"] == "Reconcile the outstanding order first" and
            expiry["at_180"] == "Order may still land" and
            expiry["height_plus_32"] == "Blockhash expiry is not established", "expiry evidence")
    return {"control_rows": 4, "duplicate_rows": 2, "expiry_rows": 1}


if __name__ == "__main__":
    data = (LAB / "results.json").read_bytes()
    result = json.loads(data)
    summary = {
        "scope": "Offline synthetic arithmetic only, with static source ordering and an in-memory parser control.",
        "input_sha256": sha256(data).hexdigest(),
        "source_sha256": source_checks(),
        "verified": compare(result["paths"]),
        "other_checks": compare_other(result),
        "expected_per_event": dict(zip(LABELS, map(expected, range(1, 5)))),
        "deliberately_doubled_balances": negative_controls(),
        "outside_atomic_boundaries": torn_line(),
    }
    print(json.dumps(summary, indent=2))
