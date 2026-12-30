"""Run with Python 3.12 -B -I -S test.py. All inputs are synthetic."""
from pathlib import Path
from runpy import run_path
import sys

assert __debug__ and sys.version_info[:2] == (3, 12)
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
check = run_path(str(Path(__file__).with_name("rule.py")))["check"]
mint, pool = "1" * 31 + "2", "1" * 31 + "3"
base = dict(mint=mint, pool=pool, dex="pumpswap", at=100.1, migration_at=10.1,
            migration_mint=mint, migration_pool=pool, migration_verified=True,
            migration_coverage=True, migration_source="Solana finalized · PumpSwap")
other = dict(votes=[{"agent": "MIGRATION", "vote": "YES"}],
             buy={"at": 100.1}, sale={"at": 100.1})
good = [base, dict(base, migration_at=100.1), dict(base, at=100, migration_at=10),
        dict(base, migration_at=10.100000001), dict(base, votes=[], buy=None, sale=None)]
bad = [None, [], {}, dict(base, pool=mint, migration_pool=mint),
       dict(base, migration_at=10.099999999, **other),
       dict(base, migration_coverage=False, **other)]
for key in base:
    bad.append({k: v for k, v in base.items() if k != key})
for key in ("migration_at", "at"):
    for value in (None, True, False, 0, -1, "99", float("inf"), float("nan"), [], {}):
        bad.append(dict(base, **{key: value}))
for key in ("migration_verified", "migration_coverage"):
    for value in (False, 1, "True", None):
        bad.append(dict(base, **{key: value}))
for key in ("mint", "pool"):
    for value in (None, "", "  ", " padded ", 1, []):
        bad.append(dict(base, **{key: value, "migration_" + key: value}))
for patch in (dict(migration_at=100.100000001), dict(migration_mint=pool),
              dict(migration_pool=mint), dict(dex="PumpSwap"), dict(dex=None),
              dict(migration_source="Solana finalized · PumpSwap "),
              dict(migration_source="PumpSwap"), dict(migration_source=1)):
    bad.append(dict(base, **patch))
for record in good:
    assert check(record) == ()
for record in bad:
    errors = check(record)
    assert type(errors) is tuple and errors and all(type(s) is str and s for s in errors)
print(len(good), "accepted controls,", len(bad), "rejections,", len(good)+len(bad), "checks")
