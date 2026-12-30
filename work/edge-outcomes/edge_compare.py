"""Offline comparison of forecast gates. Reads only fixed public decision journals.

The optional selector receives one immutable pre-decision-only Feature slice.
The returned object is aggregate only. There is no signer or network client.
"""
from __future__ import annotations

import json
import math
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, fields
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, median
from types import MappingProxyType
from typing import Callable

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SRC = HERE.parent / "pip-signal-research"
JOURNAL = ROOT / "outputs" / "crypto_consensus" / "runtime" / "mainnet"
sys.path.insert(0, str(SRC))
from agents.proof import route_risk
from core.models import AGENTS, Candidate, Plan, MAX_AGE, VETOES
from core.voting_engine import tally


def stamp(s: str) -> float:
    return datetime.fromisoformat(s).timestamp()


def iso(t):
    return datetime.fromtimestamp(t,timezone.utc).isoformat(timespec="seconds")


def valid(x, lo=0, hi=1e20):
    return type(x) in (int, float) and math.isfinite(x) and lo <= x <= hi


START = stamp("2026-12-24T02:28:56+00:00")
PARTITION = stamp("2026-12-24T12:00:00+00:00")
CUTOFF = stamp("2026-12-24T15:20:00+00:00")
HORIZONS = (300, 900)
WINDOW = 60
WINDOW_LOCK = max(HORIZONS)+WINDOW
REQUIRED = VETOES | {"POSITION_SIZER", "LIQUIDITY_WARDEN", "EXIT_MANAGER"}
EXCLUDED = {"symbol","creator","notes","x_link","tg_link","x_status","tg_status",
            "tg_public_status","dev_status","migration_status","migration_source",
            "volume_status","quote_status","quote_check","mint_check"}
PUBLIC_KEYS = {s.name for s in fields(Candidate)} - EXCLUDED
NUMBERS = {"age_minutes", "liquidity_usd", "volume_5m", "volume_1h", "buys_5m",
           "sells_5m", "change_5m", "change_1h", "top10_pct", "largest_pct",
           "lp_locked_pct", "whale_net_usd", "whale_wallets", "dev_rugs", "dev_dumps",
           "wash_pct", "buy_share_pct", "btc_change_pct", "sol_change_pct",
           "volatility_pct", "dev_prior_launches", "whale_dominance_pct", "flow_wallets",
           "seller_wallets", "volume_median_5m", "volume_windows", "impact_pct",
           "tokens_quote_raw", "entry_quote_raw", "return_quote_raw", "flow_at", "sale_at",
           "audit_at", "macro_at", "quote_at", "exit_quote_at", "migration_at"}


@dataclass(frozen=True)
class Feature:
    cycle: int
    at: float
    market: tuple[str, str, str, str]
    observed: float
    price: float
    yes: frozenset[str]
    approved: bool
    entry: int
    reverse: int
    quantity: int
    fees: float
    signals: MappingProxyType

    @property
    def mint(self):
        return self.market[0]

    @property
    def gap_pct(self):
        return 100*(1-(self.reverse-self.fees)/self.entry)

    @property
    def markup_pct(self):
        return 100*((self.entry+self.fees)/self.reverse-1)


@dataclass(frozen=True)
class Mark:
    at: float
    market: tuple[str, str, str, str]
    observed: float
    price: float
    # An unrelated contemporaneous screen is not an exit for an old purchase.
    valid_quote: bool = False
    quantity: int | None = None
    exit_at: float | None = None


def _candidate(row, e):
    # Only numeric fields and program identifiers are ever inspected.
    public = {key: value for key, value in e.items() if key in PUBLIC_KEYS}
    public.update(symbol="", quote_status=e.get("quote_status"))
    c = Candidate(**public)
    plan = Plan(**row["plan"])
    if row["amount"] != plan.amount or route_risk(c, plan, row["at"]):
        return None
    return c, plan


def _audited(row):
    if (not isinstance(row, dict) or row.get("roster") != "flip12-v1"
            or row.get("event") not in ("skip", "approval", "buy")
            or row.get("source") != "live" or row.get("mode") != "live"
            or type(row.get("cycle")) is not int or not valid(row.get("at"))
            or type(row.get("reference_only")) is not bool
            or type(row.get("yes")) is not int or row.get("faults") != []
            or not isinstance(row.get("votes"),list) or len(row["votes"]) != len(AGENTS)):
        return None
    d = tally(row["votes"])
    if (d.faults or d.yes != row["yes"] or d.approved is not row.get("approved")
            or list(d.vetoes) != row.get("vetoes")):
        return None
    e = row.get("evidence")
    if not isinstance(e, dict):
        return None
    market = tuple(e.get(k) for k in ("mint", "pair", "dex_id", "quote_mint"))
    obs = e.get("observed_at")
    if (e.get("source") != "live" or e.get("mint") != row.get("mint")
            or e.get("price") != row.get("price") or not valid(e.get("price"),1e-20)
            or not valid(obs) or not 0 <= row["at"] - obs <= MAX_AGE
            or not all(type(x) is str and 1 <= len(x) <= 64 for x in market)
            or len({market[0],market[1],market[3]}) != 3):
        return None
    yes=frozenset(v["agent"] for v in d.votes if v["vote"]=="YES")
    sized = not row["reference_only"] and "POSITION_SIZER" in yes
    quote = _candidate(row,e) if row.get("quote_coverage") is True else None
    at=row["at"]
    mark = Mark(at, market, obs, e["price"], bool(quote), e.get("tokens_quote_raw"),
                e.get("exit_quote_at"))
    anchor = None
    if (sized and quote and REQUIRED <= yes and not d.vetoes
            and market[2] in ("pumpswap", "raydium")):
        c, plan = quote
        signals = {k: e[k] for k in NUMBERS if valid(e.get(k),-1e20)
                   and (not k.endswith("_at") or valid(e[k],0,at))}
        closes = e.get("closes",[])
        if isinstance(closes,list) and len(closes) <= 50 and all(valid(x,1e-20) for x in closes):
            signals["closes"] = tuple(closes)
        anchor = Feature(row["cycle"], at, market, obs, e["price"], yes, d.approved,
                         c.entry_quote_raw,c.return_quote_raw,c.tokens_quote_raw,
                         2e6*plan.gas_usd, MappingProxyType(signals))
    return mark, anchor, sized, yes, d.approved


@dataclass
class Sample:
    audit: Counter
    anchors: list
    marks: dict
    seen_mints: frozenset[str]
    cutoff: float
    split: float
    observed_until: float


def load(*, start=START, cutoff=CUTOFF, split=PARTITION, observation_end=None):
    """Read fixed files only. A moving or conflicting snapshot fails closed."""
    if observation_end is None:
        observation_end = cutoff
    if not start < split < cutoff <= observation_end:
        raise ValueError("Require start < split < cutoff <= observation end")
    names = ("decisions.3.jsonl", "decisions.2.jsonl", "decisions.1.jsonl","decisions.jsonl")
    audit=Counter()
    marks=defaultdict(list)
    rows, anchors, prices = {}, [], {}
    prior=set()
    files=[JOURNAL/name for name in names]
    bounds=[f.stat().st_size for f in files]
    if (any(v>12*1024*1024 for v in bounds)
            or any(f.resolve()!=f or not f.is_file() for f in files)):
        raise RuntimeError("Unexpected archive")
    for f, size in zip(files,bounds):
        with f.open("rb") as fp:
            snap=fp.read(size)
        if len(snap)!=size or not snap.endswith(b"\n"):
            raise ValueError("Journal rotated or partial at read time, retry from stable files")
        for line in snap.splitlines():
            if len(line)>64*1024:
                raise ValueError("Oversize row")
            raw=json.loads(line)
            if not isinstance(raw,dict) or not valid(raw.get("at")):
                raise ValueError("Invalid row clock")
            if not start <= raw["at"] < observation_end:
                continue
            parsed = _audited(raw)
            if not parsed:
                audit["invalid"] += 1
                continue
            mark, anchor, sized, yes, approved = parsed
            event=(raw["cycle"],mark.at,mark.market[0])
            if event in rows:
                if rows[event]!=parsed:
                    raise ValueError("Duplicate record has conflicting evidence")
                audit["duplicate"] += 1
                continue
            rows[event]=parsed
            key=mark.market, mark.observed
            if prices.setdefault(key,mark.price)!=mark.price:
                raise ValueError("Conflicting marks on one pool, do not choose a favorable one")
            marks[mark.market].append(mark)
            if mark.at>=cutoff:
                continue
            audit["reviews"]+=1
            audit["sized"]+=int(sized)
            audit["actual_approvals"]+=int(approved)
            audit["risk_clear"]+=int(sized and VETOES<=yes)
            audit["quote_coverage_sized"]+=int(sized and raw.get("quote_coverage") is True)
            audit["valid_screen_sized"]+=int(sized and mark.valid_quote)
            if mark.at < split:
                prior.add(mark.market[0])
            if anchor is not None:
                anchors.append(anchor)
    if [f.stat().st_size for f in files[:-1]]!=bounds[:-1] or files[-1].stat().st_size<bounds[-1]:
        raise ValueError("Journal rotated. Read again")
    if not marks:
        raise ValueError("No observations")
    for values in marks.values():
        values.sort(key=lambda m:m.at)
    anchors.sort(key=lambda a:a.at)
    audit["sized_eligible"]=len(anchors)
    audit["unique_eligible"]=len({a.mint for a in anchors})
    audit["markets_observed"]=len(marks)
    audit["mints_observed"]=len({m[0] for m in marks})
    audit["first"]=iso(min(v[0].at for v in marks.values()))
    last=max(v[-1].at for v in marks.values())
    audit["last"]=iso(last)
    return Sample(audit,anchors,dict(marks),frozenset(prior),cutoff,split,last)


def _statistics(xs):
    xs=list(xs)
    return ({k:round(fn(xs),5) for k,fn in (
        ("min",min),("median",median),("mean",mean),("max",max))}
        if xs else None)


def episodes(anchors, first_only=False):
    """Select anchors from available evidence in decision order, never by outcome."""
    next_at={}
    kept=[]
    for a in sorted(anchors,key=lambda a:a.at):
        if a.at < next_at.get(a.mint,0):
            continue
        kept.append(a)
        next_at[a.mint] = math.inf if first_only else a.at+WINDOW_LOCK
    return kept


def endpoint(s:Sample, a:Feature, h:int, end:float):
    """First eligible observation. Both the observation and log must be in the minute."""
    t=a.at+h
    if t+WINDOW>end:
        return "pending", None, False, False
    matches=[m for m in s.marks.get(a.market,()) if t<=m.observed<=m.at<t+WINDOW]
    if not matches:
        return "missing", None, False, False
    m=matches[0]
    quotes=[q for q in matches if q.valid_quote and valid(q.exit_at)
            and t<=q.exit_at<=q.at<t+WINDOW]
    return "seen", m, bool(quotes), any(q.quantity==a.quantity for q in quotes)


def measure(s:Sample, anchors:list, h:int, end:float):
    raw, pseudo, costs = [], [], []
    missing=pending=quote=exact=0
    for a in anchors:
        tag, m, quoted, same = endpoint(s,a,h,end)
        if tag=="pending":
            pending+=1
        elif tag=="missing":
            missing+=1
        else:
            quote+=int(quoted)
            exact+=int(same)
            ratio=m.price/a.price
            raw.append(100*(ratio-1))
            # Sensitivity only. The sale minimum is scaled by a spot ratio,
            # never called a fill. Fees already built into the quotes are not added twice.
            pseudo.append(100*((a.reverse*ratio-a.fees)/a.entry-1))
            costs.append(a.gap_pct)
    due=len(anchors)-pending
    wins=sum(x>0 for x in pseudo)
    return {
        "anchors":len(anchors),"due":due,"not_due":pending,"missing_due":missing,
        "matched_marks":len(raw),"matched_usable_screens":quote,
        "exact_quantity_usable_screens":exact,"realized_exit_observations":0,
        "coverage_pct":round(100*len(raw)/due,2) if due else None,
        "mark_change_pct": _statistics(raw),"higher_marks":sum(x>0 for x in raw),
        "matched_anchor_gaps_pct":_statistics(costs),
        "constant_terms_proxy_pct":_statistics(pseudo),
        "above_modeled_cost":wins,
        "proxy_win_rate_ignorance_interval_pct":(
            [round(100*wins/due,2),round(100*(wins+missing)/due,2)] if due else None),
    }


def path_coverage(s:Sample, candidates, end):
    """Coverage alone, without choosing a horizon or an exit by performance."""
    paths=Counter()
    for a in candidates:
        if a.at+WINDOW_LOCK>end:
            continue
        paths["due"]+=1
        matched=[m for m in s.marks.get(a.market,())
                 if a.at+60<=m.observed<=m.at<a.at+WINDOW_LOCK]
        paths["any_mark"]+=int(bool(matched))
        usable=[m for m in matched if m.valid_quote and valid(m.exit_at,a.at+60,m.at)]
        paths["any_valid_screen"]+=int(bool(usable))
        paths["exact_quantity_screen"]+=int(any(m.quantity==a.quantity for m in usable))
        minutes={int((m.observed-a.at)//60) for m in matched}
        paths["all_minutes_have_marks"]+=int(len(minutes)==15)
    return {k:paths[k]for k in ("due","any_mark","any_valid_screen",
                                "exact_quantity_screen","all_minutes_have_marks")}


def _group(s:Sample, candidates, end):
    return {
        "count":len(candidates),
        "mints":len({a.mint for a in candidates}),
        "quote_gap_after_two_network_fees_pct":_statistics(a.gap_pct for a in candidates),
        "required_markup_if_constant_terms_pct":_statistics(a.markup_pct for a in candidates),
        "five":measure(s,candidates,300,end),
        "fifteen":measure(s,candidates,900,end),
        "minutes_one_to_fifteen":path_coverage(s,candidates,end),
    }


def compare(s:Sample, predicate:Callable[[Feature],bool]):
    """Evaluate a veto-preserving boolean filter using only immutable decision data.

    Both decision and endpoint windows are time-ordered. An embargo keeps endpoint
    windows on the correct side of the temporal split. A token must be absent from
    every earlier review to count as new in the last comparison.
    """
    raw=[]
    for a in s.anchors:
        ok=predicate(a)
        if type(ok) is not bool:
            raise TypeError("Selector must return bool")
        if ok:
            raw.append(a)
    unique=episodes(raw,first_only=True)
    locked=episodes(raw)
    earlier=[a for a in locked if a.at + WINDOW_LOCK <=s.split]
    later=[a for a in locked if a.at >=s.split]
    new=[a for a in later if a.mint not in s.seen_mints]
    return dict(
        selected_reviews=len(raw),
        selected_mints=len(unique),
        selected_cycles=len({a.cycle for a in raw}),
        recorded_approvals=sum(a.approved for a in raw),
        yes_counts=dict(sorted(Counter(len(a.yes)for a in raw).items())),
        all_quote_gaps_pct=_statistics(a.gap_pct for a in raw),
        all_required_markup_pct=_statistics(a.markup_pct for a in raw),
        first_per_mint=_group(s,unique,s.observed_until),
        episodes=_group(s,locked,s.observed_until),
        before_split=_group(s,earlier,min(s.split,s.observed_until)),
        embargoed=len(locked)-len(earlier)-len(later),
        after_split=_group(s,later,s.observed_until),
        after_split_new_mint_only=_group(s,episodes(new,True),s.observed_until),
        realized_net_profit=None,
        out_of_sample_edge_proven=False,
    )


def replacement_selector(roles):
    """Research a replacement ballot. The live roster and vetoes cannot be changed."""
    replaceable={"X_SENTIMENT","TG_SCANNER","DEV_WATCHER","WHALE_TRACKER"}
    if type(roles) is not dict or not roles or not set(roles)<=replaceable:
        raise ValueError("Only the four research roles are eligible")
    rules=dict(roles)
    if not all(callable(fn) for fn in rules.values()):
        raise TypeError("Each new rule must be callable")
    def selected(a):
        if not REQUIRED<=a.yes:
            return False
        support=len(a.yes-set(rules))
        for vote in rules.values():
            ok=vote(a)
            if ok is not None and type(ok) is not bool:
                raise TypeError("Each vote must be True, False or None for missing data")
            support+=int(ok is True)
        return support>=10
    return selected


def default(s:Sample):
    return {
        "audit": dict(s.audit), "cutoff_exclusive":iso(s.cutoff), "time_split":iso(s.split),
        "method":{
            "use":"Offline comparison only. No purchases simulated or authorized.",
            "cohort":"All captured complete, live, wallet-sized ballots with both risk approvals, size, liquidity, exit, and a full exact-market quote within risk limits.",
            "screen":"A passing quote is not a transaction or an entry approval. Candidate ROIs are not identifiable from this history.",
            "episodes":"First selected observation per mint. No overlapping forward windows per mint for the next 16 minutes, even on a different pool.",
            "timing":"First same-mint, pool, venue and quote-asset mark whose observation and receipt are both in the minute starting at 5 or 15 minutes. Right-censored windows are excluded until due.",
            "time_split":"Earlier episodes cannot overlap the split. A separate comparison excludes all tokens seen before the split. Exploratory only, not a sealed out-of-sample experiment.",
            "proxy":"100*((original reverse minimum times later/initial mark minus two estimated network fees)/initial quoted amount - 1). Deposits, failed transactions, changing routes and selective missing exits can change the result materially.",
            "bounds":"Missing due marks treated as all below or all above modeled cost. These are identification bounds on a proxy, not confidence intervals.",
            "limitation":"Journal stores only reviewed markets. No exact future sale transaction, full exit path or actual net gain can be inferred."
        },
        "as_recorded":compare(s,lambda a:a.approved),
        "eligible_before_votes":compare(s,lambda a:True),
        "historical_eights":compare(s,lambda a:len(a.yes)==8),
    }


if __name__=="__main__":
    if sys.argv[1:] not in ([],["--save"]):
        raise SystemExit("Use no option for stdout or --save for the local aggregate.")
    report=default(load())
    output=json.dumps(report,indent=2,sort_keys=True,allow_nan=False)+"\n"
    if sys.argv[1:]:
        (HERE/"summary.json").write_text(output,encoding="utf-8")
        print("Saved aggregate",report["audit"])
    else:
        print(output)
