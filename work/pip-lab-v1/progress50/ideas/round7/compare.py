"""Cross-check the sample against the independent ZIP reader before any outcomes."""
import csv
from datetime import datetime, UTC
from hashlib import sha256
import json
from pathlib import Path
import runpy
import struct
import sys


HERE = Path(__file__).resolve().parent
RAW = HERE / "critic"


def load(path):
    with path.open(encoding="ascii", newline="") as stream:
        return list(csv.DictReader(stream))


def nominations(path):
    rows = load(path)
    index = {(r["rule"], r["decision_utc"]): r["symbol"] for r in rows}
    assert len(rows) == len(index) == 128
    return index


def compare():
    assert nominations(HERE / "Sample.csv") == nominations(RAW / "Sample.csv")
    reader = runpy.run_path(str(RAW / "sample.py"))
    manifest = json.loads(reader["pinned"](reader["ARCH"]/"manifest.json",
        "761391255516741359daed3bdceb84a03d897089060fac157ae9127a4e9ec078"))
    data = {(r["symbol"], r["month"]): r for r in manifest["sources"]}
    checked = set()
    windows = load(HERE / "Windows.csv")
    assert len(windows) == 16
    for i, record in zip(range(0, 1501, 100), windows, strict=True):
        assert i == int(record["index"])
        decision = datetime.fromisoformat(record["decision_utc"])
        assert decision == reader["START"] + i * 6 * reader["H"]
        assert decision.tzinfo == UTC
        assert decision - 168 * reader["H"] == datetime.fromisoformat(record["first_utc"])
        assert decision - reader["H"] == datetime.fromisoformat(record["last_utc"])
        check = sha256()
        for name in reader["TICKERS"]:
            for close in reader["prior"](name, decision, data, checked):
                check.update(struct.pack("<d", close))
        assert check.hexdigest() == record["closes_sha256"]
    assert len(checked) == 91
    print("128/128 choices and 16/16 window hashes matched from 91 ZIPs with 18,816 closes")


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3, 12)
    compare()
