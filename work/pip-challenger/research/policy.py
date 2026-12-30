"""Independent, observation-only comparison. No signal, order or wallet interface."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import math

from research.schema import AGENTS, APPROVALS, VETOES

VERSION = "opening-range-1"
REPLACEMENTS = {"X_SENTIMENT":"CLOSED_BREAKOUT", "TG_SCANNER":"BUYER_BREADTH",
                "DEV_WATCHER":"LAUNCH_ALLOCATION"}
REQUIRED = VETOES | {"MIGRATION","POSITION_SIZER","SNIPER_EXEC","LIQUIDITY_WARDEN","EXIT_MANAGER"}


@dataclass(frozen=True)
class Reading:
    state: str
    detail: str

    def __post_init__(self):
        if self.state not in ("pass","fail","unknown") or not isinstance(self.detail,str):
            raise ValueError("Invalid research finding")


def _number(n, low=0, high=10**16):
    return type(n) in (int,float) and math.isfinite(n) and low<=n<=high


def breadth(snapshot, mint, program, when):
    """A single chain-wide demand reading per mint, regardless of how many fields agree."""
    unknown=Reading("unknown","No fresh, matching five-minute buyer sample at decision time.")
    if not snapshot or not _number(when,1):
        return unknown
    try:
        received=snapshot["fetched_at"]
        payload=snapshot["rows"]
        if (not _number(received,1) or not 0<=when-received<=90
                or not isinstance(payload,list) or not 0<len(payload)<=100):
            return unknown
        matches=[r for r in payload if isinstance(r,dict) and r.get("id")==mint]
        if len(matches)!=1 or not mint or not program or matches[0].get("tokenProgram")!=program:
            return unknown
        r=matches[0]
        updated=datetime.fromisoformat(r["updatedAt"])
        if updated.tzinfo is None or not 0<=when-updated.timestamp()<=90:
            return unknown
        audit=r["audit"]
        if (audit.get("isSus",False) is not False or audit["mintAuthorityDisabled"] is not True
                or audit["freezeAuthorityDisabled"] is not True):
            return Reading("fail","Token audit does not support a research entry.")
        f=r["stats5m"]
        traders, buyers, organic=(f[k] for k in ("numTraders","numNetBuyers","numOrganicBuyers"))
        gross, sold, entered, left=(f[k] for k in
            ("buyVolume","sellVolume","buyOrganicVolume","sellOrganicVolume"))
        if (not all(type(x) is int and 0<=x<=10**9 for x in (traders,buyers,organic))
                or not 0<=organic<=buyers<=traders or not traders
                or not all(_number(x) for x in (gross,sold,entered,left))
                or not 0<=entered<=gross or not 0<=left<=sold):
            return unknown
        text=(f"{organic} organic buyers among {buyers} net buyers and {traders} traders. "
              f"Organic flow ${entered-left:+,.2f}.")
        qualifies=(buyers>=10 and organic>=3 and 10*organic>=buyers
                   and entered>left and r.get("organicScoreLabel") in ("medium","high"))
        return Reading("pass" if qualifies else "fail",text)
    except (TypeError,KeyError,ValueError,OSError,OverflowError,AttributeError):
        return unknown


def breakout(read, when):
    setup=read.get("setup")
    cutoff=read.get("cutoff")
    if (not isinstance(setup,dict) or type(cutoff)is not int or not _number(when,1) or
            cutoff%300 or not 0<=when-cutoff<300 or not _number(setup.get("volume_ratio"))
            or type(setup.get("confirmed"))is not bool):
        return Reading("unknown","Four consecutive closed five-minute candles are required.")
    confirmed=setup["confirmed"]
    ratio=setup["volume_ratio"]
    title="Closed above" if confirmed else "Did not close above"
    return Reading("pass" if confirmed and ratio>=1.5 else "fail",
                   f"{title} the previous 15-minute high. Volume was {ratio:.2f}× the average, with 1.50× required.")


def allocation(proof, row):
    """Only certified, current measurements can enter prospective research.

    A dated replay from before this information was collected is unknown.
    Both the issuer key and complete origin transaction are checked by the
    separate parser. Exported aggregate files are for display only.
    """
    if not isinstance(proof,tuple) or len(proof)!=3:
        return Reading("unknown","No verified launch distribution available at decision time.")
    from research.launch_allocation import Allocation, screen
    observed, c, parsed = proof
    if (not _number(observed,1) or not _number(row.get("at"),1) or
            not 0<=row["at"]-observed<=120 or not isinstance(parsed,Allocation) or
            (getattr(c,"mint",None),getattr(c,"pair",None),getattr(c,"quote_mint",None)) !=
            (row.get("mint"),row.get("pair"),row.get("quote_mint"))):
        return Reading("unknown","Stale or mismatched launch checks.")
    status=screen(c,parsed,row["at"])
    if status=="SCREEN_CLEAR":
        return Reading("pass","Verified initial allocation within the research threshold.")
    if status in ("REVIEW","BLOCKED"):
        return Reading("fail","Issuer exposure or an adverse observation needs review.")
    return Reading("unknown","Insufficient independent launch evidence.")


def compare(row, read, *, organic=None, proof=None, affordable=None):
    """A research label, never a ballot. Unknowns cannot add points."""
    yes=row["yes"]
    if (not isinstance(yes,list) or any(type(k)is not str for k in yes)
            or len(yes)!=len(set(yes)) or not set(yes)<=set(AGENTS)):
        raise ValueError("Untrusted roster")
    original=set(yes)
    incumbent=len(original)>=APPROVALS and VETOES<=original
    checks=dict(CLOSED_BREAKOUT=breakout(read,row["at"]),
                BUYER_BREADTH=breadth(organic,row["mint"],row["token_program"],row["at"]),
                LAUNCH_ALLOCATION=allocation(proof,row))
    positives=set(original)-set(REPLACEMENTS)
    positives.update(k for k,v in checks.items() if v.state=="pass")
    assert len(positives)<=len(AGENTS)
    warnings=[]
    if (not REQUIRED<=original or row.get('faults') or row.get("vetoes")
            or row.get("reference_only") is not False or row.get("confirmed_scan") is not True):
        warnings.append("Missing market or safety clearance")
    if any(v is not None and (type(v)is not int or v!=0)
           for v in (row.get("dev_dumps"),row.get("dev_rugs"))):
        warnings.append("Adverse issuer evidence")
    if checks["LAUNCH_ALLOCATION"].state!="pass":
        warnings.append("Issuer screen unresolved")
    if not ({"WHALE_TRACKER","VOLUME_ANALYST"} & original):
        warnings.append("No independent flow support")
    if "CLOSED_BREAKOUT" not in positives:
        warnings.append("Entry unconfirmed")
    if affordable is not True:
        warnings.append("Cost or account check unresolved")
    if len(positives)<APPROVALS:
        warnings.append("Below 10 distinct signals")
    return dict(control=incumbent, challenger=not warnings, count=len(positives),
                blockers=warnings, readings=checks, version=VERSION)
