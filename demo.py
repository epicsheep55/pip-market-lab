"""Offline entry point for Pip's fictional two-ballot walkthrough."""
from pathlib import Path
import subprocess
import sys


def main() -> int:
    app = Path(__file__).resolve().parent / "outputs" / "crypto_consensus"
    return subprocess.call(
        [sys.executable, "-B", "-E", "-S", "-X", "utf8", "main.py"],
        cwd=app,
    )


if __name__ == "__main__":
    raise SystemExit(main())
