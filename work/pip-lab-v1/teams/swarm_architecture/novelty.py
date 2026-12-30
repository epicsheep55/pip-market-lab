"""Separate follow-up for one fresh candidate. Static snapshots only."""
from screen import MAX_ROWS, screen


def reserve(quotes,catalog,providers,now,ticket=620000,capacity=12,last=None,turn=0):
    """Return (result, status). Count and rejection totals describe the first pass."""
    args=(quotes,catalog,providers,now,ticket,capacity)
    base=screen(*args,last=last,turn=turn)
    picks=base["shortlist"]
    if not picks:
        return base,"empty"
    idx=next((i for i in range(1,len(picks)) if picks[i]["group"]==picks[0]["group"]),None)
    if idx is None:
        return base,"single"
    incumbent=picks[idx]
    prior={} if last is None else last
    if incumbent["asset"] not in prior:
        return base,"fresh"
    hold={k:now for k in prior}
    for item in picks:
        hold[item["asset"]]=now
    if len(hold)>MAX_ROWS:
        return base,"limit"
    alternate=screen(*args,last=hold,turn=turn)
    for item in alternate["shortlist"]:
        if item["venue"]==incumbent["venue"] and item["group"]==incumbent["group"]:
            picks[idx]=item
            return base,"replaced"
    return base,"unavailable"
