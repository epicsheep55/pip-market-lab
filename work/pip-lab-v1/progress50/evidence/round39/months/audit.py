"""PIP-367. Reconcile calendar denominators from plans and freeze metadata only."""
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[3]
PINS = {
    25: ("7027ae8cd9cdec1c8c1cd4434449473190423bcfcbbab574ae97430f125fb1ca",
         "9b2ff20845193e0fbb29b409779136c4395d72d9430372c456851908b64f60de"),
    27: ("69bad9eae77526ef266ded0c32037eb6dea4811a880639b85babae975c0770ad",
         "9e7fd32f8b772e9d19e4a871a638d8dd0bbb7fc7991aca696f36a0b56c44af38"),
    29: ("92dce3cc484c2dadc4308678e4507efdf8886ffa15b6cd36b5daec591cf833fa",
         "1e27c677762e355eda67de721ef71184293556bb0b07345b6464e7268b04ef77"),
    31: ("2e94042079d88e30b465b362bd9241fdaf4f9f91bff15e10e6bc14633bfa1c4e",
         "9d1b1eab1644da15a9179488523e1cd24c36bb5926c7c09c896a0884de767182"),
    35: ("db41eb07bb98961b8c495f9df7e834b2f15f871f6d47cdd0a67b79103bdea164",
         "a668167542e56d62bebdfdd6d433f906c1bbbe6b22979c8c2e21f64ed83cf310"),
    37: ("819693394e32e5f353533e872a59458520f0894d910c050e5816bb36ce1bc1e5",
         "318747456e96b3edf965fb15033663db76fca17447c66cc47e52ff3d74b4f411"),
}
SOURCES = {f"ideas/round{n}/{name}": pin for n, pins in PINS.items()
           for name, pin in zip(("Plan.md", "Freeze.json"), pins, strict=True)}


def _read(name):
    path = ROOT / name
    if path.resolve() != path or not path.is_file():
        raise ValueError("Missing or redirected plan or freeze")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != SOURCES[name]:
        raise ValueError("Pinned file differs from reviewed copy")
    return raw.decode("utf-8")


def _calendar(n, text, freeze):
    key = f"ideas/round{n}/Plan.md"
    if freeze["inputs"].get(key) != SOURCES[key]:
        raise ValueError("Plan reference mismatch")
    if freeze["feeds"] != ["kucoin", "binance"] or freeze.get("micro", freeze.get("fees")) != [0, 200]:
        raise ValueError("Mismatched feed or charge controls")
    if not all(t in text for t in ("UTC", "passive SOL", "daily", "$8")):
        raise ValueError("Missing comparison terms")
    years = re.findall(r"August 1, (\d{4})", text)
    if n == 35 and "00:00 UTC August 1 starts" in text:
        years = re.findall(r"begins in (\d{4}) and covers", text)
    if len(years) != 2:
        raise ValueError("Missing full or restart date")
    full, restart = (date(int(year), 8, 1) for year in years)
    if n in (27, 29):
        if "November 30, 2026 inclusive UTC" not in text:
            raise ValueError("Unknown inclusive end")
        end = date(2026, 11, 30) + timedelta(days=1)
    else:
        if not ("before December 1, 2026" in text or "December 1, 2026 exclusive" in text):
            raise ValueError("Unknown exclusive end")
        end = date(2026, 12, 1)
    if not full < restart < end or freeze.get("end_exclusive", True) is not True:
        raise ValueError("Invalid date order or cutoff")
    days = {"full": (end - full).days, "restart": (end - restart).days}
    if n != 25 and not all(f"{length} days" in text for length in days.values()):
        raise ValueError("Declared day count disagreement")
    if n in (25, 27) and freeze["clocks"] != {k: 4 * v for k, v in days.items()}:
        raise ValueError("Six-hour clock disagreement")
    return full, restart, end


def _span(start, end):
    return dict(start=start.isoformat(), end=end.isoformat(), days=(end-start).days)


def proof():
    periods = set()
    for n in PINS:
        base = f"ideas/round{n}/"
        periods.add(_calendar(n, _read(base + "Plan.md"), json.loads(_read(base + "Freeze.json"))))
    if len(periods) != 1:
        raise ValueError("Plans do not share a calendar")
    full, restart, end = periods.pop()
    shared = (end - max(full, restart)).days
    return dict(full=_span(full, end), restart=_span(restart, end), shared_days=shared,
                new_days=(end - restart).days - shared,
                note="All six plans reuse the same UTC dates. The restart resets cash to $8 on known dates. "
                     "Match the cash, original daily and passive SOL controls by feed, fee and start. "
                     "Repeated controls add no independent observations.")
