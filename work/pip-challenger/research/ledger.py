"""Export a compact, account-free audit trail. Never place, stage or approve orders."""
from __future__ import annotations

import argparse
import csv
from datetime import UTC, datetime
from pathlib import Path

from research.schema import APPROVALS, VETOES
from research.day_bridge import market_read
from research.policy import compare
from research.render import public_followups
from research.report import candles, costs, fact_check, forward, load


def substitute(yes, trigger):
    """One-for-one research replacement. Never count X and its proxy together."""
    kept=set(yes)-{"X_SENTIMENT"}
    return len(kept)+int(trigger is True)


def audit(directory):
    directory=Path(directory)
    quotes=public_followups(directory)[0]
    seen=set()
    for group,src,title,tag in (
        ("original","baseline.json","fixed-summary.json","a"),
        ("follow-up","later.json","later-summary.json","c")):
        if group=="follow-up" and not (directory/src).exists():
            continue
        rows=load(directory/src)
        if group=="original":
            rows=[r for r in rows if 700<=r["cycle"]<=2124]
        elif not all(2124<r["cycle"]<=2179 for r in rows):
            raise ValueError("Overlapping samples")
        fact_check(rows,load(directory/title))
        for r in sorted(rows,key=lambda r:(r["at"],r["mint"])):
            five=candles(directory,r,5,tag)
            one=candles(directory,r,1,tag)
            read=market_read(five,r["at"])
            c=costs(r)
            trial=compare(r|dict(confirmed_scan=True,reference_only=False),read,
                          affordable=None if c[0]["passes"] else False)
            setup=read["setup"] or {}
            x=substitute(r["yes"],setup.get("trigger"))
            qualifies=x>=APPROVALS and VETOES<=set(r["yes"])
            key=(r["mint"],read["cutoff"])
            distinct=qualifies and key not in seen
            if qualifies:
                seen.add(key)
            mark=forward(r,one,15)
            matched=[p for p in quotes if p["cycle"]==r["cycle"] and p["scope"]==r["mint"]]
            if len(matched)>1:
                raise ValueError("Ambiguous follow-up")
            quote=matched[0] if matched else {}
            yield dict(sample=group,review=r["cycle"],token=r["label"],
                utc=datetime.fromtimestamp(r["at"],UTC).isoformat(timespec="seconds"),
                bar_end_utc=datetime.fromtimestamp(read["cutoff"],UTC).isoformat(timespec="seconds"),
                yes=len(r["yes"]),risk_votes=2,smart_money="WHALE_TRACKER"in r["yes"],
                volume_flow="VOLUME_ANALYST"in r["yes"],developer="DEV_WATCHER"in r["yes"],
                x="X_SENTIMENT"in r["yes"],telegram="TG_SCANNER"in r["yes"],
                liquidity="LIQUIDITY_WARDEN"in r["yes"],sniper="SNIPER_EXEC"in r["yes"],
                close_above_prior_high=setup.get("confirmed"),volume_multiple=setup.get("volume_ratio"),
                breakout=setup.get("trigger"),replacing_x_count=x,first_qualifying_candle=distinct,
                comparison_count=trial["count"],original_pass=trial["control"],
                comparison_pass=trial["challenger"],reasons=" / ".join(trial["blockers"]),
                ticket_usdc=r["amount"],immediate_sale_min_usdc=r["return_quote_raw"]/1e6,
                loss_room_new_accounts=c[0]["passes"],needed_new_pct=c[0]["breakeven"],
                needed_reused_pct=c[2]["breakeven"],minute15_spot_pct=mark["move"] if mark else None,
                estimated_excluding_deposits_pct=mark["net"] if mark else None,
                price_path_complete=mark["continuous"] if mark else None,
                minute5_public_min_usdc=quote.get("after5"),minute15_public_min_usdc=quote.get("after15"),
                quote_note=quote.get("description","No timed follow-up"))


def export(directory,destination):
    rows=list(audit(directory))
    if not rows or destination.suffix.lower()!=".csv":
        raise ValueError("Choose a new CSV file for a nonempty cohort")
    with destination.open("x",encoding="utf-8-sig",newline="")as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("destination",type=Path)
    args=p.parse_args()
    print(export(args.archive,args.destination),"historical reviews. No actions taken.")


if __name__=="__main__":
    main()
