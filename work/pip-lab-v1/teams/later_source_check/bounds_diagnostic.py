"""Supplemental after-release diagnostic only. Does not alter the preflight or selection."""
import sys
from decimal import Decimal, localcontext
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import verify as v

MANIFEST = "d3bf659e2ffd8cfc24c7777da16c094f2b2f361e4b2ae84b907abe9a39130ed6"
SOURCES = "d11c98e1f137b9b0c091a68b59b76a2a4351d7dd6050f9f5a671c4efda0acb43"


def measure():
    rel = v.release_guard(MANIFEST)
    audit = v.unique_json(v.local_bytes(HERE / "Audit.json", 100000, SOURCES))
    v.need(audit["manifest"] == MANIFEST and rel["freeze"] == audit["freeze"], "links")
    ticket = v.local_bytes(v.SOURCE / "Operator.lock", 100)
    v.need(ticket == (rel["freeze"] + "\n").encode("ascii"), "operator ticket")
    start = v.local_bytes(v.SOURCE / "Started.json", 500)
    v.need(v.unique_json(start) == {"start": audit["first"], "freeze": rel["freeze"]}, "start receipt")
    labels = ("total", "taker_buy", "residual")
    failures = {k: 0 for k in labels}
    count = 0
    with localcontext() as ctx:
        ctx.prec = 96
        for row in audit["evidence"]:
            zbytes = v.local_bytes(v.SOURCE / row["file"], 250000, row["zip_sha256"])
            with ZipFile(BytesIO(zbytes)) as z:
                data = z.read(row["file"][:-4] + ".csv")
            v.need(v.digest(data) == row["csv_sha256"], "inner digest")
            for line in data.decode("ascii").splitlines():
                tokens = line.split(",")
                high, low, base, quote, buy, paid = (Decimal(tokens[i]) for i in (2, 3, 5, 7, 9, 10))
                parts = ((base, quote), (buy, paid), (base - buy, quote - paid))
                for name, (x, y) in zip(labels, parts):
                    if not low * x <= y <= high * x:
                        failures[name] += 1
                count += 1
    v.need(count == 20496, "hour count")
    return dict(audit=SOURCES, script=v.digest(Path(__file__).read_bytes()), operator_lock=v.digest(ticket),
                started=v.digest(start), source_hours=count, below_low_or_above_high=failures,
                scope="After-release supplement. Exact price-times-units bounds, zero allowance. No sample change.")


if __name__ == "__main__":
    v.need(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and
           sys.version_info[:2] == (3, 12) and sys.argv[1:] in (["--released"], ["--released", "--record"]),
           "isolated release run required")
    receipt = v.canon(measure())
    dest = HERE / "Bounds.json"
    if len(sys.argv) == 3:
        with dest.open("xb") as f:
            f.write(receipt)
    v.need(dest.read_bytes() == receipt, "receipt")
    print("Bounds", v.digest(receipt), v.unique_json(receipt)["below_low_or_above_high"])
