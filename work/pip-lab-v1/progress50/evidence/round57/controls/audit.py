"""PIP-417. Check the scope of the follow-up against approved static summaries."""
from decimal import Decimal
from hashlib import sha256
from itertools import product
import json
from pathlib import Path


_BASE = "work/pip-lab-v1/progress50/"
SOURCES = {
    _BASE+"ideas/round55/Review.md": "34863528b72629cadb4426a83a4e595b53eda8a0634c782ece06393240703b54",
    _BASE+"ideas/round55/Release.json": "4624f644c5a0966e07a5b8e88250743af36d4f34956dd994546eb35e2c8305e6",
    _BASE+"ops/Fourteenth.json": "ef5d1f88c741a95f224dfb1c14820be6bd5dcd91f83f0071e7c51dec7d154739",
    _BASE+"ops/Fourteenth.md": "ff0c289291c9cf614edbe2d76fc5e65cea988887a01d523f8cfbd37e028022af",
    _BASE+"ops/Thirteenth.json": "96bb489fb421a047fdda112f9f04bcd360c6fd3a10cb79f9342a72aa76c7b33c",
    _BASE+"ops/Thirteenth.md": "0634683c954450ae03236e22200eb638928a3f3dd4f8a98a8bc2585e99d16fc1",
    _BASE+"ops/Eleventh.json": "d7e0ba85ccd2f012c28afc1df33abfdd38bd67e60cf4a7ab86e8bc35601b955a",
}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _read():
    root = Path(__file__).resolve().parents[6]
    data = {}
    for name, pin in SOURCES.items():
        raw = (root/name).read_bytes()
        _require(sha256(raw).hexdigest() == pin, "Changed historical summary")
        data[name.removeprefix(_BASE)] = json.loads(raw) if name.endswith(".json") else raw.decode()
    return data


def _comparisons(review):
    """Read only the published rounded comparisons. None of these comparisons is tied."""
    seen = set()
    wins = {k: dict(cash=0, daily=0, weak=0, passive=0) for k in ("full", "restart")}
    for line in review.splitlines():
        if not line.startswith(("| Full |", "| Restart |")):
            continue
        fields = [v.strip() for v in line.strip("|").split("|")]
        w, feed, fee = fields[:3]
        key = w.lower(), feed.lower(), fee.lower()
        _require(key not in seen, "Duplicate historical setting")
        seen.add(key)
        cash, daily, weak, passive = map(Decimal, fields[6:10])
        for label, level in dict(cash=8, daily=daily, weak=weak, passive=passive).items():
            _require(cash != level, "Rounded comparison is ambiguous")
            wins[key[0]][label] += cash > level
    _require(seen == set(product(wins, ("binance", "kucoin"), ("base", "extra"))),
             "Incomplete comparator table")
    return wins


def proof(roadmap_html: str, scan_html: str) -> dict:
    # The scan page supplies no historical comparator or candidate.
    data = _read()
    model = json.JSONDecoder().raw_decode(roadmap_html.split("const model=", 1)[1])[0]
    report = data["ops/Fourteenth.json"]
    study = data["ideas/round55/Review.md"]
    release = data["ideas/round55/Release.json"]
    _require(release["historical"] is release["overlapping"] is release["post_hoc_exploratory"] is True
             and (release["original_days"], release["restart_days"]) == (487, 122)
             and release["restart_reused_sales"] == 144, "Unexpected cohort")
    _require("The full run began August 1, 2025. The 122-day restart began August 1, 2026." in study
             and "Both ended before December 1, 2026 UTC." in study
             and "Both end before December 1, 2026 UTC." in data["ops/Thirteenth.md"],
             "Periods do not match")
    _require("at least four of seven coins" in study and "six completed four-hour intervals" in study
             and "median return of the other six" in study
             and "unique highest positive count or abstain" in study, "Selection rule changed")
    _require("Neither adds to the 40 settings of the original ten rules." in data["ops/Fourteenth.md"],
             "Historical scope changed")
    old = data["ops/Eleventh.json"]["stats"]
    _require(model["history"] == old and sorted(model["order"]) == sorted(old)
             and "55" not in old and "peer" not in old, "New follow-up mixed into old rules")
    _require(model["peer"] == report["additional_rule"]
             and model["reserved"] == data["ops/Thirteenth.json"]["reserved"], "Wrong alternative")
    for option, fees in (("peer", {"0","200"}), ("reserved", {"0","200","600","30000"})):
        _require(model[option].keys() == {"full", "restart"}, "Unexpected period")
        for window in model[option].values():
            _require(window.keys() == fees and all(r.keys() == {"binance", "kucoin"}
                     for r in window.values()), "Unsupported comparison setting")
    wins = _comparisons(study)
    _require((wins["full"]["daily"], wins["restart"]["daily"]) == (release["full_beat_daily"], 4)
             and sum(c["passive"] for c in wins.values()) == release["above_passive"] == 3
             and sum(c["weak"] for c in wins.values()) == release["cases_beating_pip388"] == 0
             and sum(c["cash"] for c in wins.values()) == release["above_cash"] == 0,
             "Historical comparisons disagree")
    _require(report["step_credit"] == report["verified_trades"] == release["new_market_evidence"] == 0
             and report["live_authority"] is release["passed"] is release["accepted_for_live_use"] is False,
             "Historical comparison cannot promote a rule")
    _require(model["links"]["laterRule"] == "../../"+_BASE+"ideas/round55/Review.md"
             and "lost in all eight cases" in model["steps"][1]["observation"]
             and "All eight simulations lost money." in roadmap_html
             and "Only the two tested cost levels are available." in roadmap_html
             and "favor coins that often beat their peers across six four-hour periods" in roadmap_html
             and "The short period repeats dates from the long one." in roadmap_html,
             "Follow-up or period claims changed")
    return dict(result="The peer study is separate from the ten original rules. All eight cases lost.",
                issues=[], wins=wins, cases=8, added_to_ten=0, reused_restart_sales=144,
                wording="ZEC accounted for a smaller share of purchases in the full histories. "
                        "All eight simulations ended below $8.",
                note="Each of the four restarts beat daily but trailed cash, passive SOL and the weak-hour rule.")
