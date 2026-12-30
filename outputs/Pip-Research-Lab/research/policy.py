"""Compare diagnostic labels without modifying the original ballot."""
from dataclasses import dataclass
from .launch_allocation import Candidate, screen
from .schema import APPROVALS, VETOES, Market, finite, roster

VERSION = "opening-range-public"
REPLACEMENTS = {"X_SENTIMENT": "CLOSED_BREAKOUT", "TG_SCANNER": "BUYER_BREADTH",
                "DEV_WATCHER": "LAUNCH_ALLOCATION"}
REQUIRED = VETOES | {"MIGRATION", "POSITION_SIZER", "SNIPER_EXEC",
                     "LIQUIDITY_WARDEN", "EXIT_MANAGER"}


@dataclass(frozen=True, slots=True)
class Reading:
    state: str
    detail: str

    def __post_init__(self):
        if self.state not in ("pass", "fail", "unknown") or type(self.detail) is not str:
            raise ValueError("Invalid research finding")


@dataclass(frozen=True, slots=True)
class BuyerSample:
    market: Market
    seen: float
    updated: float
    traders: int
    buyers: int
    organic: int
    gross_in: float
    gross_out: float
    organic_in: float
    organic_out: float
    assessed: bool
    quality: str


def breadth(sample, market, when):
    """Use one aggregate demand reading, never multiple votes from the same sample."""
    unknown = Reading("unknown", "No valid, timely and matched buyer sample.")
    if (type(sample) is not BuyerSample or type(market) is not Market or sample.market != market
            or not all(finite(t, 1) for t in (sample.seen, sample.updated, when))
            or not when - 90 <= sample.updated <= sample.seen <= when):
        return unknown
    if sample.assessed is False:
        return Reading("fail", "The aggregate audit failed.")
    if (sample.assessed is not True
            or not all(type(x) is int for x in (sample.organic, sample.buyers, sample.traders))
            or not 0 <= sample.organic <= sample.buyers <= sample.traders <= 10**9 or not sample.traders
            or not all(map(finite, (sample.gross_in, sample.gross_out, sample.organic_in, sample.organic_out)))
            or sample.organic_in > sample.gross_in or sample.organic_out > sample.gross_out):
        return unknown
    qualifies = (sample.buyers >= 10 and sample.organic >= 3 and 10 * sample.organic >= sample.buyers
                 and sample.organic_in > sample.organic_out and sample.quality in ("medium", "high"))
    return Reading("pass" if qualifies else "fail", "Organic participation and net flow.")


def breakout(read, when):
    setup, cutoff = read.get("setup"), read.get("cutoff")
    if (type(setup) is not dict or type(cutoff) is not int or not finite(when, 1)
            or cutoff % 300 or not 0 <= when - cutoff < 300 or not finite(setup.get("volume_ratio"))
            or type(setup.get("confirmed")) is not bool):
        return Reading("unknown", "Four consecutive closed bars are required.")
    ok = setup["confirmed"] and setup["volume_ratio"] >= 1.5
    return Reading("pass" if ok else "fail", "Prior range and volume threshold.")


def allocation(proof, row):
    if type(proof) is not tuple or len(proof) != 3:
        return Reading("unknown", "No launch observation.")
    observed, candidate, allocation_value = proof
    if (type(candidate) is not Candidate or candidate.market != row.get("market")
            or not finite(observed, 1) or not finite(row.get("at"), 1)
            or not candidate.observed_at == observed <= row["at"] <= observed + 120):
        return Reading("unknown", "Stale or mismatched launch observation.")
    result = screen(candidate, allocation_value, row["at"])
    state = "pass" if result == "SCREEN_CLEAR" else "fail" if result in ("REVIEW", "BLOCKED") else "unknown"
    return Reading(state, "Launch allocation screen.")


def compare(row, read, *, organic=None, proof=None, affordable=None):
    yes = roster(row["yes"])
    checks = dict(CLOSED_BREAKOUT=breakout(read, row["at"]),
                  BUYER_BREADTH=breadth(organic, row["market"], row["at"]),
                  LAUNCH_ALLOCATION=allocation(proof, row))
    positives = (yes - REPLACEMENTS.keys()) | {k for k, v in checks.items() if v.state == "pass"}
    warnings = []
    if not REQUIRED <= yes or row.get("checks_complete") is not True:
        warnings.append("Incomplete checks")
    if row.get("adverse") is not False:
        warnings.append("Adverse evidence unresolved")
    if checks["LAUNCH_ALLOCATION"].state != "pass":
        warnings.append("Issuer screen unresolved")
    if not {"WHALE_TRACKER", "VOLUME_ANALYST"} & yes:
        warnings.append("Missing independent flow support")
    if "CLOSED_BREAKOUT" not in positives:
        warnings.append("Unconfirmed breakout")
    if affordable is not True:
        warnings.append("Cost screen unresolved")
    if len(positives) < APPROVALS:
        warnings.append("Below the research threshold")
    return dict(control=len(yes) >= APPROVALS and VETOES <= yes,
                challenger=not warnings, count=len(positives), blockers=tuple(warnings),
                readings=checks, version=VERSION)
