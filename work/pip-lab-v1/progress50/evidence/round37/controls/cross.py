"""Calendar exposure in the sealed two-venue study. No price or trade records."""
import json
from datetime import date, timedelta
from hashlib import sha256
from itertools import product
from pathlib import Path


SOURCES = {
    "source/Plan.md": "c7cee948f3e265dfe054a42bddf22443416b5a0db95fb82217003c1384435420",
    "source/Inputs.json": "070cabc6bff8b91dbaf97763def0e49643f445677d8b850a6ce951f1e0d86f30",
    "source/Choices.json": "ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c",
    "source/Cost-inputs.json": "5f88e41b15d5321b4c6a43a018d9d8ce05b6acef86850dfb3ab9340afa9ecf01",
    "source/Receipt.json": "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9",
    "source/Agreement.json": "a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3",
}


def _require(ok):
    if not ok:
        raise ValueError("Changed or inconsistent two-venue calendar evidence")


def _metadata():
    root = Path(__file__).resolve().parents[3]
    records = {}
    for name, expected in SOURCES.items():
        raw = (root / name).read_bytes()
        _require(sha256(raw).hexdigest() == expected)
        if name.endswith(".json"):
            records[Path(name).stem] = json.loads(raw)
    for item, key, source in (
        ("Inputs", "study", "Plan.md"), ("Choices", "inputs", "Inputs.json"),
        ("Cost-inputs", "source/Choices.json", "Choices.json"),
        ("Receipt", "inputs", "Cost-inputs.json"), ("Agreement", "primary", "Receipt.json"),
    ):
        _require(records[item][key] == SOURCES["source/" + source])
    return records


def proof() -> dict:
    meta = _metadata()
    venues = ("binance", "kucoin")
    pairs = [dict(signal=s, execution=e) for s, e in product(venues, repeat=2)]
    # Plan, sections 1–4. Normalize November 30 inclusive to [start, December 1) UTC.
    first, later, end = date(2025, 8, 1), date(2026, 8, 1), date(2026, 12, 1)
    history = timedelta(hours=168)
    windows, spans = [], {}
    for label, start in (("full", first), ("restart", later)):
        days = (end - start).days
        choices = meta["Choices"]["overlap"][label]
        events = choices["events"]
        _require(choices["dates"] == 4 * days == sum(events.values()))
        # failed-v1.txt equated nonempty times with distinct (time, asset) keys.
        # Different picks at one instant contribute a second key, never a second date.
        nonempty = choices["dates"] - events["both_blank"]
        _require(choices["union"] == nonempty + events["conflict"])
        _require(choices["union"] == choices["kucoin"] + choices["binance"] - choices["shared"])
        _require(choices["shared"] == events["same"])
        spans[label] = dict(days=days, review_times=choices["dates"],
                            shared_nominations=choices["shared"], nonempty_times=nonempty,
                            conflicting_times=events["conflict"], unique_nominations=choices["union"])
        for venue in venues:
            windows.append(dict(source=venue, start=start.isoformat(), end=end.isoformat(),
                                role="used", note=f"{label} signal and simulated execution dates"))
            windows.append(dict(source=venue, start=(start-history).isoformat(),
                                end=start.isoformat(), role="context",
                                note=f"{label} prior price inputs for the first review"))
    checks = meta["Agreement"]
    per_start = len(pairs) * 2 * 2  # Daily and extended exits at each of two charges.
    _require(checks["full"] == per_start)
    _require(checks["accounts"] == meta["Receipt"]["sizes"]["Accounts"] == 2 * per_start)
    _require(checks["reviews"] == per_start * sum(s["review_times"] for s in spans.values()))
    _require(checks["elections"] == spans["full"]["review_times"])
    return dict(windows=windows, pairs=pairs, spans=spans, accounts=checks["accounts"],
                shared_restart_days=spans["restart"]["days"], new_restart_days=0,
                unique_scored_days=spans["full"]["days"],
                unique_exposed_days=spans["full"]["days"] + history.days,
                conclusion="The second calculation checks reproducibility. Both venues use the "
                           "same dates. Crossed price feeds and the restart add no independent period.")
