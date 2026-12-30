"""Local per-installation cap. No key or user identifier goes into this file."""
from __future__ import annotations

import os
from pathlib import Path

from core.storage import read, write

SETTINGS = Path(__file__).resolve().parents[1] / "runtime" / "evidence" / "weir-free-limit.json"


def cap() -> int:
    value = read(SETTINGS).get("free_credits_per_utc_day")
    return value if type(value) is int and value in (0, 25, 50) else 0


def set_cap(value: int):
    if type(value) is not int or value not in (0, 25, 50):
        raise ValueError("Choose 0, 25 or 50")
    write(SETTINGS, {"free_credits_per_utc_day": value})


def apply_cap():
    os.environ["WEIR_DAILY_CREDITS"] = str(cap())
