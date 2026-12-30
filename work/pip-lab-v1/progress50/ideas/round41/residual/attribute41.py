"""Reuse the frozen R37 attribution, changing only the in-memory release directory."""
from hashlib import sha256
from pathlib import Path
import sys

release = Path(__file__).resolve().parents[1]
prior = release.parent / "round37/residual"
assert sha256((prior / "attribute37.py").read_bytes()).hexdigest() == (
    "7f92a80940289d3fd34d25c9ff75480dbea3b848c6a9d957b2f5ed194fd2e9a2")
sys.path.insert(0, str(prior))
import attribute37

attribute37.release = release

if __name__ == "__main__":
    assert len(sys.argv) == 5 and sys.argv[1] == "--release"
    attribute37.report(*sys.argv[2:])
