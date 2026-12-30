"""Check the frozen protocol and count calendar slots without opening any prices."""
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path


root = Path(__file__).resolve().parents[4]
protocol = json.loads((root / "protocol.json").read_text(encoding="utf-8"))["data"]
checks = {"Study.md": protocol["spec"]}
for name in ("tape.py", "features.py", "sim.py", "rules.py"):
    checks["engine/" + name] = protocol["rules"][name]
for path, expected in checks.items():
    assert sha256((root / path).read_bytes()).hexdigest() == expected, path
print("Round 1 protocol hashes matched", len(checks))

hour = timedelta(hours=1)
start = datetime(2024, 7, 1, tzinfo=UTC)
first = start + 168 * hour
explore, current = [
    datetime.fromisoformat(month + "-01").replace(tzinfo=UTC)
    for month in protocol["periods"]["majors"][:2]
]
end = current - 168 * hour
assert end == datetime(2025, 7, 25, tzinfo=UTC)
hours = (end - start) // hour
assert hours == 9336
print("UTC interval", start, end, "exclusive", hours, "hours", 7 * hours, "symbol-hours")
slots = [start + i * hour for i in range(168, hours, 6)]
assert slots[0] == first == datetime(2024, 7, 8, tzinfo=UTC)
assert sum(t < explore for t in slots) == 96
assert sum(t >= explore for t in slots) == 1432
print("Pre-account slots", 96, "exploratory slots", 1432)
for left, count, capacity in ((first, 1528, 1524), (explore, 1432, 1428)):
    reviews = [t for t in slots if t >= left]
    fit = [t for t in reviews if t + 25 * hour < end]
    assert len(reviews) == count and len(fit) == capacity
    assert fit[-1] == datetime(2025, 7, 23, 18, tzinfo=UTC)
    print(left, len(reviews), "reviews ending", reviews[-1],
          len(fit), "fit D+25, last", fit[-1])
