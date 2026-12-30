"""Apply the prespecified cash split to the published dates, including reranked paths."""
import csv
from decimal import Decimal as D
from datetime import datetime, UTC
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
tools = SimpleNamespace(**runpy.run_path(str(HERE / "checkpoints.py")))
assert sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and __debug__
run = sys.argv[1] if len(sys.argv) > 1 else "original"
assert run.isidentifier()
directory = HERE / run
source = directory / "Replica.json"
assert tools.digest(source) == tools.read(directory / "Receipt.json")["outputs"][source.name]
cases = tools.read(source)
table = HERE.parent / "Checkpoints.csv"
expected = {}
for k, original in cases.items():
    if k.startswith(("prior/", "all/")):
        dates = ["2026-08-01", "2026-12-01"]
        if k.startswith("all/"):
            dates.append("2026-12-28")
        for label, rec in (("primary", original), ("rerank", original.get("rerank"))):
            if rec:
                for stamp in dates:
                    item = tools.as_of(rec, stamp)
                    item.update(excluded=None if label == "primary" else original["best_asset"])
                    expected[(k, label, stamp)] = item
count = checks = 0
with table.open(encoding="utf-8", newline="") as f:
    for row in csv.DictReader(f):
        key = (row["case"], row["path"], row["cutoff_exclusive"])
        computed = expected.pop(key)
        count += 1
        for col, value in computed.items():
            if value is None:
                assert row[col] == ""
            elif col in ("open_coin", "excluded"):
                assert row[col] == value
            else:
                assert abs(D(value) - D(row[col])) <= D("1e-10")
            checks += 1
assert not expected and count == 75
report = dict(time=datetime.now(UTC).isoformat(), rows=count, checked=checks, table=tools.digest(table),
              code=tools.digest(Path(__file__)), reader=tools.digest(HERE / "checkpoints.py"),
              source=tools.digest(source))
with (directory / "CheckpointAgreement.json").open("x", encoding="utf-8", newline="\n") as f:
    tools.json.dump(report, f, indent=2)
    f.write("\n")
print(report)
