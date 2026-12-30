"""Short-lived scheduling hints only. Never replay prices, ballots or positive evidence."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re

from agents.common import fresh, number
from agents.market import ENTRY_READY, entry_signal, turnover_multiple
from agents.proof import count
from data.issuer_status import SIGNER_LIMITS
from agents.risk import MAX_SINGLE, MAX_TOP10, MIN_LOCKED, rug_issues
from core.models import AGENTS, APPROVALS, MAX_AGE, MAX_SLIPPAGE_PCT, Candidate

# These are wall-clock windows. The scheduler always retains a live check.
HARD_SECONDS = 300
SOFT_SECONDS = 110
CREATOR_SECONDS = 150
OFF_BAND_SECONDS = 90
ROUTE_SECONDS = 55
LOOKBACK = 600
READ_LIMIT = 512 * 1024
_WEAK = frozenset({"DEV_WATCHER", "WHALE_TRACKER", "VOLUME_ANALYST"})
_CHART_NO = {"Below recent average", "Outside momentum range", "Outside support range"}
_HOLD = {"creator risk or limit": CREATOR_SECONDS, "unsupported path": ROUTE_SECONDS,
         "entry impact": ROUTE_SECONDS}
_CREATOR_ISSUES = {
    *SIGNER_LIMITS,
    "review limit reached at 240 successful transactions",
    "unresolved project risk", "prior liquidity flagged high risk",
}
_UNSUPPORTED = {f"{leg} {issue}" for leg in ("entry", "exit") for issue in
                ("unsupported SOL bridge", "unsupported intermediate asset", "route misses audited pool")}
_IMPACT = re.compile(r"Impact ([0-9]{1,3}(?:\.[0-9]{1,18})?)% exceeds the "
                     + re.escape(f"{MAX_SLIPPAGE_PCT:g}% cap on entry · exit quote skipped"))
_BRIDGE_IMPACT = re.compile(r"Impact ([0-9]{1,3}(?:\.[0-9]{1,18})?)% exceeds the "
                            + re.escape(f"{MAX_SLIPPAGE_PCT:g}% cap"))


def _same_market(reason: str, price: float, volume: float, liquidity: float,
                 new_price: float, new_volume: float, new_liquidity: float) -> bool:
    # A small move can change an otherwise unaffordable quote within one scan.
    fast = _HOLD.get(reason) == ROUTE_SECONDS
    price_move, volume_move, depth_move = (.01, .15, .10) if fast else (.05, .25, .20)
    return (price * (1 - price_move) < new_price < price * (1 + price_move)
            and volume * (1 - volume_move) < new_volume < volume * (1 + volume_move)
            and liquidity * (1 - depth_move) < new_liquidity < liquidity * (1 + depth_move))


def _outside_band(change):
    # Missing data is not proof of poor momentum.
    return number(change, -100, 1e16) and not 0 <= change <= 25


def directional_counts(c: Candidate) -> bool:
    """The DEX transaction fraction is distinct from the tape's dollar share."""
    if not count(c.buys_5m, 0, 999_999_999) or not count(c.sells_5m, 0, 999_999_999):
        return False
    n = c.buys_5m + c.sells_5m
    return n >= 20 and 52*n <= 100*c.buys_5m <= 85*n


def measured_surge(c: Candidate) -> bool:
    """An active five-minute total compared with separate prior windows."""
    return (number(c.volume_5m, 1000) and count(c.volume_windows, 3, 11)
            and number(c.volume_median_5m, 1e-12)
            and turnover_multiple(c) >= 1.5)


def _flow_shortfall(e: dict, at: float) -> bool:
    """Only an observed shortfall can establish a subsequent recovery."""
    try:
        c = Candidate(**e)
    except TypeError:
        return False
    if (rug_issues(c, at) or c.migration_verified is False
            or not count(c.buys_5m, 0, 999_999_999) or not count(c.sells_5m, 0, 999_999_999)
            or not count(c.volume_windows, 0, 11)):
        return False
    if c.volume_windows < 3:
        return c.volume_median_5m is None
    return (number(c.volume_median_5m, 1e-12)
            and not (directional_counts(c) and measured_surge(c)))


def _weak_creator(e: dict, r: dict, votes: dict) -> str:
    """Identify an observed one-sided market with a persistent issuer limit."""
    if (r.get("yes", 12) > 5 or r.get("reference_only") is not False
            or not all(votes.get(name) == "NO" for name in _WEAK)
            or any(votes.get(name) != "YES" for name in ("POSITION_SIZER","RUG_GUARD"))
            or e.get("dev_status") not in SIGNER_LIMITS
            or r.get("dev_status") != e.get("dev_status")
            or not isinstance(e.get("creator"), str) or not 0 < len(e["creator"]) <= 64
            or not count(e.get("whale_wallets"), 0, 0)
            or not number(e.get("whale_net_usd"), -1e20, 0)
            or not count(e.get("flow_wallets"), 1)
            or not fresh(e.get("flow_at"), r["at"], MAX_AGE)):
        return ""
    c = Candidate(**e)
    if (not count(c.buys_5m, 1, 999_999_999) or not count(c.sells_5m, 1, 999_999_999)
            or c.buys_5m + c.sells_5m < 20 or directional_counts(c)
            or measured_surge(c) or rug_issues(c, r["at"])):
        return ""
    return e["creator"]


@dataclass(frozen=True, slots=True)
class LastReview:
    at: float
    reason: str
    price: float
    volume: float
    liquidity: float
    venue: str
    quote_mint: str
    repeated: bool
    observed_at: float = 0.
    issuer_issue: tuple[str, str] | None = None
    off_band: bool = False
    flow_shortfall: bool = False
    weak_creator: str = ""
    weak_at: float = 0.
    one_sided: bool = False
    creator_veto_at: float = 0.

    def penalty(self, c: Candidate, now: float) -> int:
        # Higher values yield a review slot first. A new pool is a separate key.
        if (c.source != "live" or self.venue != c.dex_id or self.quote_mint != c.quote_mint
                or not fresh(c.observed_at, now, MAX_AGE)):
            return 0
        if self.reason == "ownership or lock" and fresh(self.at, now, HARD_SECONDS):
            return 2
        if self.reason == "creator veto":
            # A price change cannot clear a prior launch warning. This mint's
            # own recent sale can expire independently and is excluded.
            # Yield only while the original audit is recent. A new issuer or
            # independently refreshed contract record earns a new review.
            return 2 if (self.issuer_issue and fresh(self.creator_veto_at, now, MAX_AGE)
                         and self.observed_at <= c.observed_at
                         and (not c.creator or c.creator == self.issuer_issue[0])
                         and (c.audit_at is None or (number(c.audit_at)
                              and c.audit_at <= self.creator_veto_at))) else 0
        # Price movement alone cannot repair the same creator warning. Only
        # apply this short hint while the chart must still fail its 5m test.
        if (self.off_band and self.issuer_issue and fresh(self.at, now, OFF_BAND_SECONDS)
                and _outside_band(c.change_5m) and c.observed_at >= self.observed_at
                and (not c.creator or self.issuer_issue[0] == c.creator)):
            return 1
        if not self.repeated or not fresh(self.at, now, _HOLD.get(self.reason, SOFT_SECONDS)):
            return 0
        if (not number(c.price, 1e-20) or not number(c.volume_5m) or not number(c.liquidity_usd)
                or not _same_market(self.reason, self.price, self.volume, self.liquidity,
                                    c.price, c.volume_5m, c.liquidity_usd)):
            return 0
        if self.reason in _HOLD:
            # Check fresh market closes. A recovered setup deserves immediate
            # research even if the absolute price barely moved.
            if not isinstance(c.closes, (list, tuple)) or entry_signal(c)[0] == ENTRY_READY:
                return 0
        return 1


Key = tuple[str, str]


def _repeat_issue(r: dict, e: dict, votes: dict) -> str:
    """Only a failed setup with too many independent gaps can yield a slot.

    One bad route can cost four ballots. Count none of those as independent
    failures unless the chart separately rules out Sniper. Never presume a
    missing social source will still be missing on the next review.
    """
    if (r.get("reference_only") is not False or votes["POSITION_SIZER"] != "YES"
            or votes["SNIPER_EXEC"] != "NO" or r.get("sniper_trigger") not in _CHART_NO):
        return ""
    missing = 1 + sum(votes[k] == "NO" for k in (*_WEAK, "MIGRATION"))
    if len(AGENTS) - missing >= APPROVALS:
        return ""
    dev = e.get("dev_status")
    if (votes["DEV_WATCHER"] == "NO" and isinstance(dev, str) and dev == r.get("dev_status")
            and re.sub(r"^([123])/\1 prior RugCheck reports, ", "", dev) in _CREATOR_ISSUES):
        return "creator risk or limit"
    quote = e.get("quote_status")
    if (not isinstance(quote, str) or quote != r.get("quote_status") or e.get("quote_full") is not False
            or "MACRO_CHIEF" not in r.get("vetoes", ())
            or any(votes[k] != "NO" for k in ("LIQUIDITY_WARDEN", "EXIT_MANAGER", "MACRO_CHIEF"))):
        return ""
    if quote in _UNSUPPORTED:
        return "unsupported path"
    issue, _, detail = quote.partition(" · ")
    if (issue in _UNSUPPORTED and (cap := _BRIDGE_IMPACT.fullmatch(detail))
            and MAX_SLIPPAGE_PCT < float(cap[1]) <= 100):
        return "unsupported path"
    impact = _IMPACT.fullmatch(quote)
    if impact and MAX_SLIPPAGE_PCT < float(impact[1]) <= 100:
        return "entry impact"
    return ""


def _reason(r: dict, e: dict, votes: dict) -> str:
    if (r.get("approved") is not False or r.get("entered") is not False
            or r.get("event") != "skip" or r.get("faults") or set(votes) != set(AGENTS)
            or len(r["votes"]) != len(AGENTS) or any(v not in ("YES", "NO") for v in votes.values())
            or sum(v == "YES" for v in votes.values()) != r.get("yes")):
        return ""
    if (votes["RUG_GUARD"] == "NO" and "RUG_GUARD" in r["vetoes"]
            and fresh(e.get("audit_at"), r["at"], 600)
            and ((number(e.get("largest_pct"), 0, 100) and e["largest_pct"] > MAX_SINGLE)
                 or (number(e.get("top10_pct"), 0, 100) and e["top10_pct"] > MAX_TOP10)
                 or (number(e.get("lp_locked_pct"), 0, 100) and e["lp_locked_pct"] < MIN_LOCKED))):
        return "ownership or lock"
    if r["yes"] >= 7:
        return ""
    if (r.get("reference_only") is False and votes["POSITION_SIZER"] == "YES"
            and votes["DEV_WATCHER"] == votes["RUG_GUARD"] == "NO"
            and "RUG_GUARD" in r.get("vetoes", ())
            and isinstance(e.get("creator"), str) and 0 < len(e["creator"]) <= 64
            and e["creator"] == e["creator"].strip()
            and fresh(e.get("audit_at"), r["at"], MAX_AGE)
            and e.get("dev_status") == "adverse observation on a prior mint"
            and (count(e.get("dev_rugs"), 1) or count(e.get("dev_dumps"), 1))):
        return "creator veto"
    if issue := _repeat_issue(r, e, votes):
        return issue
    # Fallback for reviews with all three weak signals, including older
    # records that did not report the chart separately.
    if all(votes[k] == "NO" for k in _WEAK):
        return "three missing signals"
    return ""


def remember(history: dict[Key, LastReview], r: dict, now: float) -> None:
    """Apply one prior final review, never an unexamined quote or an old positive."""
    if (not isinstance(r, dict) or r.get("roster") != "flip12-v1" or r.get("source") != "live"
            or not fresh(r.get("at"), now, LOOKBACK)):
        return
    e = r.get("evidence")
    if not isinstance(e, dict) or e.get("source") != "live" or r.get("mint") != e.get("mint"):
        return
    key = e.get("mint"), e.get("pair")
    if any(type(x) is not str or not 0 < len(x) <= 64 for x in key):
        return
    prior = history.get(key)
    if prior and prior.at >= r["at"]:
        return
    history.pop(key, None)
    if not (number(e.get("price"), 1e-20) and number(e.get("liquidity_usd"), 1e-12)
            and number(e.get("volume_5m"), 1e-12) and fresh(e.get("observed_at"), r["at"], MAX_AGE)):
        return
    try:
        votes = {v["agent"]: v["vote"] for v in r["votes"]}
        reason = _reason(r, e, votes)
        if not reason:
            return
        # A report timeout is not another observation of a weak market.
        # Keep the prior hint and its original expiry. Never change the
        # ballot, safety veto or a stronger rejection.
        if (reason == "three missing signals" and votes["RUG_GUARD"] == "NO"
                and isinstance(r.get("vetoes"), (list, tuple))
                and tuple(r["vetoes"]) == tuple(a for a in ("RUG_GUARD", "MACRO_CHIEF")
                                                 if votes[a] == "NO")
                and isinstance(e.get("notes"), (list, tuple))
                and all(type(s) is str for s in e["notes"])
                and [s for s in e["notes"] if s.startswith("RugCheck:")] in (
                    ["RugCheck: ConnectTimeout"], ["RugCheck: ReadTimeout"], ["RugCheck: TimeoutError"])
                and all(k in e and e[k] is None for k in ("audit_at", "contract_safe",
                        "mint_disabled", "freeze_disabled", "largest_pct", "top10_pct", "lp_locked_pct"))
                and (e.get("migration_verified", False) is None or e.get("migration_verified") is True)
                and all(k in e and (e[k] is None or (type(e[k]) is int and e[k] == 0))
                        for k in ("dev_rugs", "dev_dumps"))
                and all(type(e.get(k)) is str and 0 < len(e[k]) <= 64 and e[k] == e[k].strip()
                        for k in ("dex_id", "quote_mint"))
                and (prior is None or (prior.venue, prior.quote_mint) == (e["dex_id"], e["quote_mint"]))):
            if prior is not None:
                history[key] = prior
            return
        repeated = bool(prior and prior.reason == reason and 0 < r["at"]-prior.at <= LOOKBACK
                        and prior.venue == e["dex_id"] and prior.quote_mint == e["quote_mint"])
        if repeated and e["observed_at"] <= prior.observed_at:
            # Keep the newest observation and its original expiry. An older
            # response followed by a replay must not look like two fresh reads.
            if reason == "three missing signals":
                history[key] = prior
                return
            # Issuer and audit information can change independently.
            repeated = False
        issue = None
        if (reason == "creator risk or limit" and r.get("sniper_trigger") == "Outside momentum range"
                and _outside_band(e.get("change_5m")) and isinstance(e.get("creator"), str)
                and 0 < len(e["creator"]) <= 64):
            issue = e["creator"], e["dev_status"]
        off_band = bool(repeated and issue and issue == prior.issuer_issue)
        veto_at = 0.
        if reason == "creator veto":
            issue = e["creator"], e["dev_status"]
            veto_at = e["audit_at"]
        if repeated and reason in _HOLD:
            repeated = _same_market(reason, prior.price, prior.volume, prior.liquidity,
                                    e["price"], e["volume_5m"], e["liquidity_usd"])
        shortfall = (reason == "three missing signals" and repeated
                     and _flow_shortfall(e, r["at"]))
        weak_creator = _weak_creator(e, r, votes)
        weak_at = e["flow_at"] if weak_creator else 0.
        # A chart classification may change while these independent misses
        # stay identical. Require two advances of the DEX and wallet samples.
        one_sided = bool(prior and weak_creator and prior.weak_creator == weak_creator
                         and prior.venue == e["dex_id"] and prior.quote_mint == e["quote_mint"]
                         and 0 < r["at"] - prior.at <= CREATOR_SECONDS
                         and e["observed_at"] > prior.observed_at and weak_at > prior.weak_at)
        history[key] = LastReview(r["at"], reason, e["price"], e["volume_5m"],
                                  e["liquidity_usd"], e["dex_id"], e["quote_mint"], repeated,
                                  e["observed_at"], issue, off_band, shortfall,
                                  weak_creator, weak_at, one_sided, veto_at)
    except (KeyError, TypeError, ValueError):
        return


def load_history(log: Path, now: float) -> dict[Key, LastReview]:
    """Recover bounded, recent scheduling hints on restart. No new state file."""
    history: dict[Key, LastReview] = {}
    for path in (log.with_suffix(".1.jsonl"), log):
        try:
            with path.open("rb") as stream:
                start = max(0, stream.seek(0, 2) - READ_LIMIT)
                stream.seek(start)
                lines = stream.read(READ_LIMIT).splitlines()
            for line in lines[int(start > 0):]:
                if len(line) > 32_768:
                    continue
                try:
                    remember(history, json.loads(line), now)
                except (ValueError, TypeError, OverflowError, RecursionError):
                    continue
        except OSError:
            continue
    return history
