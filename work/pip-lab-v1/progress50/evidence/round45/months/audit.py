"""Static chronology checks for the approved roadmap. No outcomes are rescored."""
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[6]
BASE = "work/pip-lab-v1/progress50/"
PAGE = "1f6c84e55ab7896d29e9f9912a7d6a073d17a82b578f62cd351ef59340ff5124"
SOURCES = {BASE + name: pin for name, pin in {
    "evidence/round35/Review.md": "cc3c848603636ad42b8d4c0e3cf9631025b833dc3e4d4e753cb2ec9b992f7dc4",
    "evidence/round36/Review.md": "49e6fec6b69417da09f321b2f6a112b465bb649f9c7d2c161c239ad5c87e1eeb",
    "evidence/round37/Review.md": "19b734482d335d8574fc69d3fdf2336d35cce4e2f09d26d8e797c7b27091cd0d",
    "evidence/round39/Review.md": "f14408652f61c79ca3da265f0f9d583f7c320a5416bdc36b114c428b5fdd26ad",
    "evidence/round43/Progress.json": "197dcb9044fbe551e03942ff6159611358827aa02ce4e695bbc2c3bbef0b3b69",
    "ops/Ninth.json": "9a4ef0b4e93e197f31d48e90f6fd9f090d27238ed31a6a8afc474b982c3e4fa9",
    "steps/NineReview.json": "10db9c381387e08e4490141db661758b03614452eb08ea84e28eaee1f734219f",
    "steps/Rehearsal.json": "252019196b2ffd35cd33ebdfdcee7847c342858a3c7c1055c88bfba6ae1a9e2f",
    "steps/QA-1f6c84e55ab7-installed.json": "644098c5bead9364d7c722cba49e1f47d4f3d98eabf8d80d0031a87a8e339543",
}.items()}


def _source(name):
    key = BASE + name
    if key not in SOURCES:
        raise ValueError("Source outside the approved list")
    file = ROOT / key
    if not file.is_file() or file.resolve() != file:
        raise ValueError("Missing or redirected summary")
    raw = file.read_bytes()
    if sha256(raw).hexdigest() != SOURCES[key]:
        raise ValueError("Changed summary")
    return json.loads(raw) if name.endswith(".json") else raw.decode("utf-8")


def _history():
    archive = _source("evidence/round37/Review.md")
    comparison = _source("evidence/round39/Review.md")
    spans = re.findall(r"\| (\d{4}-\d\d-\d\d) \| (\d{4}-\d\d-\d\d) \| (\d+) \|", archive)
    if len(spans) != 4:
        raise ValueError("Date table missing")
    ranges = []
    for begin, until, days in spans:
        a, b = date.fromisoformat(begin), date.fromisoformat(until)
        if (b-a).days != int(days):
            raise ValueError("Date table disagrees with elapsed days")
        ranges.append(set(range(a.toordinal(), b.toordinal())))
    first, second, both, combined = ranges
    if first & second != both or first | second != combined:
        raise ValueError("Historical coverage disagrees")
    if ("August 1, 2025 through November 30, 2026 UTC" not in comparison or
            "to $8 on August 1, 2026 and used the same end" not in comparison):
        raise ValueError("Comparison dates changed")
    restart = set(range(date(2026, 8, 1).toordinal(), date(2026, 12, 1).toordinal()))
    if not restart <= both:
        raise ValueError("Restart contains additional dates")
    return dict(binance=len(first), kucoin=len(second), full=len(both), restart=len(restart),
                additional_days=len(restart - both), outcome_dates=len(combined))


def proof(model, html):
    if isinstance(html, bytes):
        html = html.decode("utf-8")
    qa = _source("steps/QA-1f6c84e55ab7-installed.json")
    if qa["pin"] != PAGE or sha256(html.encode("utf-8")).hexdigest() != PAGE:
        raise ValueError("Unapproved roadmap snapshot")
    received, _ = json.JSONDecoder().raw_decode(html.split("const model=", 1)[1])
    if model != received:
        raise ValueError("Model differs from the approved HTML")
    calendar = _history()
    steps = model["steps"]
    screened = _source("evidence/round43/Progress.json")
    practice = _source("steps/Rehearsal.json")
    reviewed = _source("steps/NineReview.json")
    prior = _source("ops/Ninth.json")
    times = _source("evidence/round35/Review.md")
    sample = _source("evidence/round36/Review.md")
    if not all(text in times for text in ("at most 90 seconds at scan and review",
           "at most 12 seconds between requests", "both at most 60 seconds old", "explicit expiry still ahead")):
        raise ValueError("Timing source missing")
    if "December 29, 2026 from 23:23 to 23:53 UTC, excluding the end" not in sample:
        raise ValueError("Missing closed sample interval")
    if not (practice["diagnostic_only"] and practice["eligible_pairs"] == practice["forward_trades"] == 0
            and screened["diagnostic_only"] and prior["verified_trades"] == 0):
        raise ValueError("Practice and history separation changed")
    if (set(model["history"]) != set(prior["stats"]) or
            any(item[span]["days"] != calendar[span] or prior["stats"][k][span]["days"] != calendar[span]
                for k, item in model["history"].items() for span in ("full", "restart"))):
        raise ValueError("Historical selector periods disagree")
    if not all(label in html for label in ("Aug 2025 · 487 days", "Aug 2026 · 122 days",
            "Both periods end in November 2026.", "The short period repeats dates from the long one.",
            "29 Dec · 30 min · Watch only", "txt('asof',model.asof)")):
        raise ValueError("Displayed period labels disagree")
    if model["asof"] != reviewed["asof"] or model["asof"] != "Paper only · 30 Dec 2026 UTC":
        raise ValueError("Report date mismatch")
    for step, key in ((0, "market"), (3, "paper")):
        if (steps[step]["gone"], steps[step]["n"]) != (screened[key]["done"], screened[key]["total"]):
            raise ValueError("Practice signal counted as progress")
    if (steps[3]["observation"] != reviewed["notes"][3] or
            f'{calendar["outcome_dates"]} historical outcome dates' not in steps[3]["observation"] or
            "no purchase or timed sale" not in steps[3]["observation"]):
        raise ValueError("Evidence dates or paper-credit wording changed")
    issues = []
    if "expires after 90 seconds" in steps[0]["todo"][1][2]:
        issues.append("Step 1, market timing. Use ‘At scan and review, check that the matching market and "
                      "migration evidence are each at most 90 seconds old. Verify both risk votes.’")
    if "Within 12 seconds of the 50¢ practice quote" in steps[0]["todo"][2][2]:
        issues.append("Step 1, quote timing. Use ‘Request a fresh 50¢ buy quote. Within 12 seconds of "
                      "that request, ask to sell the exact minimum units. Verify both routes. Each quote "
                      "must be at most 60 seconds old and unexpired.’")
    if "today" in steps[5]["next"]:
        issues.append("Step 6, static snapshot. Remove ‘No wallet action today.’ Keep ‘This page cannot "
                      "authorize or place a trade.’")
    return dict(result="Calendar counts agree. The 29 December sample and historical simulations add zero "
                "fresh trades. The report is dated 30 December 2026 UTC.", issues=issues,
                calendar=calendar, sample_utc="2026-12-29 23:23–23:53, end excluded",
                numerical_issues=[], static_only=True)
