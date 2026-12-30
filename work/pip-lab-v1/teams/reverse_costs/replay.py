"""Reconstruct the two PIP-177 reference sets sequentially, each in isolation."""
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import score


def encoded(data):
    return (json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def bind(create=False):
    score.checks()
    payload = dict(pins=score.SOURCES, code={name: sha((HERE / name).read_bytes())
                                            for name in ("score.py", "replay.py")})
    seal = HERE / "Seal.json"
    if create:
        with seal.open("xb") as out:
            out.write(encoded(dict(utc=datetime.now(timezone.utc).isoformat(), manifest=payload)))
    assert json.loads(seal.read_bytes())["manifest"] == payload
    return sha(seal.read_bytes())


def produce(sample):
    proc = subprocess.run([sys.executable, "-I", "-S", "-B", str(HERE / "score.py"), sample],
                          capture_output=True)
    if proc.returncode:
        raise SystemExit(proc.stderr.decode(errors="replace")[:600] or "Historical check failed")
    report = json.loads(proc.stdout)
    assert report["sample"] == sample and len(report["results"]) == 6
    text = io.StringIO()
    market = csv.writer(text, lineterminator="\n")
    market.writerow(("sample", "rank", "reserves", "cut_bps", "state", "before_network_micro",
                     "after_network_micro"))
    for item in report["results"]:
        rows = item.pop("grid")
        assert len(rows) == 10_000
        independent = hashlib.sha256()
        for cut, row in enumerate(rows):
            market.writerow((sample, item["rank"], item["reserves"], cut, *row))
            independent.update((json.dumps(row, separators=(",", ":")) + "\n").encode())
        assert independent.hexdigest() == item["review_sha256"]
        item["matched_points"] = len(rows)
    grid = text.getvalue().encode()
    file = io.BytesIO()
    with gzip.GzipFile(fileobj=file, mode="wb", filename="", mtime=0, compresslevel=7) as gz:
        gz.write(grid)
    report["csv_sha256"] = sha(grid)
    return file.getvalue(), report


def main():
    if (sys.version_info[:2] != (3, 12) or not sys.flags.isolated or not sys.flags.no_site
            or not sys.dont_write_bytecode or not __debug__
            or sys.argv[1:] not in ([], ["--freeze"], ["--record"])):
        raise SystemExit("Use Python 3.12 with -I -S -B")
    if sys.argv[1:] == ["--freeze"]:
        print("Frozen", bind(True))
        return
    seal = bind()
    reports, files = {}, {}
    for sample in ("late", "opening"):
        print("Reading historical interval", sample, flush=True)
        files[f"Grid-{sample}.csv.gz"], reports[sample] = produce(sample)
        assert seal == bind()
        print("Matched all 60,000 cases for", sample, flush=True)
    files["Replay.json"] = encoded(dict(seal=seal, independent_anchors=24, points=120_000,
                                        units="micro-USDC", intervals=reports))
    if sys.argv[1:]:
        assert not any((HERE / file).exists() for file in files)
        for name, data in files.items():
            with (HERE / name).open("xb") as out:
                out.write(data)
    for name, data in files.items():
        original = (HERE / name).read_bytes()
        if name.endswith(".gz"):
            assert gzip.decompress(original) == gzip.decompress(data)
        else:
            assert original == data
    print("Both intervals and 24 published anchor prices verified.")


if __name__ == "__main__":
    main()
