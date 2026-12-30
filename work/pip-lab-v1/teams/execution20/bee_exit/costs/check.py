"""Second implementation. Verify the published table in integer 1/216000 dollars."""
from csv import DictReader
from datetime import datetime
from hashlib import sha256
from itertools import product
from pathlib import Path
import json
import sys


HERE = Path(__file__).resolve().parent
INPUT = HERE.parents[2] / "beebots" / "beebots-30-days-hourly.csv"
TABLE = HERE / "Bounds.csv"
SCALE = 216_000


def verify(ok, reason):
    if not ok:
        raise ValueError(reason)


def clock(text):
    time = datetime.strptime(text, "%Y-%m-%dT%H:00Z")
    return time.toordinal() * 24 + time.hour


def cents(text):
    whole, _, tail = text.partition(".")
    verify(len(tail) <= 2 and whole.isdigit(), "invalid mark")
    return int(whole) * 100 + int(tail.ljust(2, "0"))


def render(amount):
    scaled, left = divmod(abs(amount) * 1_000_000, SCALE)
    if 2 * left > SCALE or (2 * left == SCALE and scaled % 2):
        scaled += 1
    whole, sub = divmod(scaled, 1_000_000)
    return ("-" if amount < 0 else "") + f"{whole}.{sub:06}"


def read_export():
    raw = INPUT.read_text(encoding="utf-8").splitlines()
    verify(raw[0] == "hour_utc,breezy_usd,bizzy_usd,boozy_usd,total_usd", "columns")
    history = {}
    for line in raw[1:]:
        stamp, *fields = line.split(",")
        h = clock(stamp) - clock("2026-09-25T17:00Z")
        verify(not history or h > next(reversed(history)), "chronology")
        history[h] = (stamp, [cents(x) * 2160 for x in fields])
    missing = set(range(721)) - history.keys()
    verify(missing == (set(range(144, 158)) | set(range(636, 711))), "elapsed gaps")
    verify(len(history) == 632, "length")
    return history


def check_line(row, history):
    account = row["account"]
    index = ["breezy", "bizzy", "boozy", "total"].index(account)
    units = 3 if index == 3 else 1
    principal = 333 * units * SCALE
    extra = int(row["extra_usd"]) * SCALE
    eligible = [h for h in history if row["scope"] == "all" or h-1 in history]
    marks = {h: amounts[index] for h, (_, amounts) in history.items()}
    charges = {h: 4235 * units * {"none": 0, "elapsed": h, "full": 720}[row["model"]]
               for h in history}
    results = {h: marks[h] - principal - charges[h] - extra for h in history}
    raw_time = min(eligible, key=lambda h: (-marks[h], h))
    best = min(eligible, key=lambda h: (-results[h], h))
    expected = {
        "n": str(len(eligible)), "cash_usd": str(333 * units),
        "first_mark_usd": render(marks[0]), "raw_peak_utc": history[raw_time][0],
        "raw_peak_usd": render(marks[raw_time]), "net_at_raw_peak_usd": render(results[raw_time]),
        "best_utc": history[best][0], "best_hour": str(best),
        "best_mark_usd": render(marks[best]), "ai_at_best_usd": render(charges[best]),
        "best_profit_vs_cash_usd": render(results[best]),
        "best_balance_usd": render(results[best] + principal),
        "ending_mark_usd": render(marks[720]),
        "ending_hold_profit_usd": render(results[720] + extra),
        "ending_exit_profit_usd": render(results[720]),
        "best_less_hold_usd": render(results[best] - results[720] - extra),
        "best_less_ending_exit_usd": render(results[best] - results[720]),
        "ai_at_best_ticks": str(charges[best]), "best_profit_ticks": str(results[best]),
        "ending_hold_profit_ticks": str(results[720] + extra),
        "ending_exit_profit_ticks": str(results[720]),
    }
    for field, target in expected.items():
        verify(row[field] == target, field)
    return len(expected), len(eligible)


def check():
    history = read_export()
    with TABLE.open(encoding="utf-8", newline="") as file:
        table = list(DictReader(file))
    wanted = set(product(("breezy", "bizzy", "boozy", "total"), ("all", "adjacent"),
                         ("none", "elapsed", "full"), ("0", "1", "5")))
    actual = {(r["account"], r["scope"], r["model"], r["extra_usd"]) for r in table}
    verify(actual == wanted and len(table) == len(wanted), "missing or duplicated comparison")
    fields = comparisons = 0
    for row in table:
        count, eligible = check_line(row, history)
        fields += count
        comparisons += eligible
    rejected = []
    for field, wrong in (("best_utc", "2026-09-26T11:00Z"),
                         ("best_profit_ticks", "5853601"),
                         ("ending_hold_profit_usd", "-211.660000"),
                         ("ai_at_best_usd", "42.350000")):
        test = next(r for r in table if all(r[k] == v for k, v in
                    {"account": "total", "model": "none", "scope": "all", "extra_usd": "0"}.items()))
        try:
            check_line(dict(test, **{field: wrong}), history)
        except ValueError as exc:
            verify(str(exc) == field, "unexpected rejection")
            rejected.append(field)
        else:
            raise ValueError(f"missed mutation {field}")
    return {
        "method": "Second arithmetic implementation by the cost reviewer using integer ticks",
        "rows": len(table), "calculated_fields_matched": fields,
        "mark_evaluations_in_overlapping_rows": comparisons,
        "rejected_field_mutations": rejected,
        "sha256": {p.name: sha256(p.read_bytes()).hexdigest() for p in
                   (INPUT, TABLE, HERE / "Receipt.json", Path(__file__))},
    }


if __name__ == "__main__":
    verify(sys.argv[1:] in ([], ["--record"]), "arguments")
    result = check()
    data = (json.dumps(result, indent=2) + "\n").encode()
    evidence = HERE / "Check.json"
    if sys.argv[1:]:
        with evidence.open("xb") as file:
            file.write(data)
    verify(evidence.read_bytes() == data, "Preserve the original and investigate")
    print(f"Matched {result['calculated_fields_matched']} fields and rejected four mutations.")
