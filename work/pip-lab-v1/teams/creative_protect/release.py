"""Seal PIP-168 files, including all reviewer receipts, after independent checks."""
from datetime import datetime, UTC
from pathlib import Path
import hashlib
import json
import re
import sys
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "Release.json"


def verify(mode):
    if sys.version_info[:2] != (3, 12) or not __debug__ or mode not in ("build", "check"):
        raise RuntimeError("Use Python 3.12 with assertions and build or check")
    files = sorted(p for p in ROOT.rglob("*") if p.is_file() and p != OUT)
    links = 0
    for path in files:
        if path.suffix == ".md":
            for href in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
                if href.startswith(("http:", "https:", "#")):
                    continue
                destination = path.parent / unquote(href.split("#", 1)[0])
                assert destination.is_file() or (mode == "build" and destination == OUT), (path, href)
                links += 1
    hashes = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    for p in ("reproduction", "timing", "critic"):
        assert f"{p}/Receipt.json" in hashes
    for name, section in [("Verification.json", "checksums"), ("critic/Audit.json", "sha256"),
                          ("critic/Bridge.json", "sha256"), ("Methods.json", "sha256")]:
        for rel, expected in json.loads((ROOT / name).read_bytes())[section].items():
            assert hashes[rel] == expected, rel
    receipt = dict(task="PIP-168", utc=(datetime.now(UTC).isoformat() if mode == "build" else
                                      json.loads(OUT.read_bytes())["utc"]),
                   contributors=["creative_protect", "reproduction", "timing", "critic"],
                   decision="Keep in research", distinct_crossover_entries=12,
                   primary="half", sensitivity="three_quarters", local_links=links, sha256=hashes)
    data = (json.dumps(receipt, indent=2) + "\n").encode()
    if mode == "build":
        with OUT.open("xb") as f:
            f.write(data)
    assert OUT.read_bytes() == data
    print(f"PIP-168 checked {len(files)} files and {links} local links")


if __name__ == "__main__":
    verify(sys.argv[1])
