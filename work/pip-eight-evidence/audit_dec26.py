"""Verify the Dec 26 ballot window, classify fixed notices, export counts only."""
from collections import Counter
import json
import native as n
import morning as m
import post_repair as p
import pool_notices as price
from capture import STATE, journal, evidence
from live.tokens import USDC, WSOL, TOKEN_2022
from native import ok


def audit():
    lo = n.stamp("2026-12-26T01:31:35")
    hi = n.stamp("2026-12-26T14:03")
    rows = sorted((r for r in journal(STATE, lo) if lo <= r["at"] < hi), key=lambda r:r["at"])
    votes = [m.compact(r) for r in rows]
    ok(len(rows) == 4500 and all(v["stage"] == "market" for v in votes), "window changed")
    ok(all(r["entered"] is False for r in rows), "review entered an order")
    activity = p.activity(STATE, lo, hi)
    ok(activity["submitted"] == activity["finalized"] == 0, "execution changed")
    approved = [x for x in votes if x["approved"]]
    raw = (STATE/"execution.jsonl").read_bytes()
    codes = list(m.notices(STATE, lo, hi)) + list(price.extract(raw, lo, hi))
    for line in raw.splitlines(keepends=True):
        if line.endswith(b"\n"):
            item = json.loads(line)
            if lo <= item["at"] < hi and item.get("message") == "Market provider refused this request":
                codes.append([item["at"], "refused"])
    codes = [(s,t) for s,t in codes if t in {"refused","pool_or_age","buy","market","sale","recovery","initial_stop"}]
    table = []
    for vote, row in zip(votes, rows, strict=True):
        if vote["yes"] < 10:
            continue
        token = evidence(row)
        item = dict(time=m.local(vote["t"]), symbol=vote["symbol"], score=vote["yes"],
                    approved=vote["approved"], amount=row["amount"],
                    required=vote["required"], cycle=vote["cycle"])
        if vote["approved"]:
            ok(token.quote_mint == WSOL and token.token_program == TOKEN_2022,
               "different class of approved market")
            found = [(s,t) for s,t in codes if 0 <= s-vote["t"] < 30]
            ok(len(found)==1 and sum(0 <= found[0][0]-v["t"] < 30 for v in approved)==1,
               "ambiguous timing")
            at, outcome = found[0]
            item.update(code=outcome, seconds=round(at-vote["t"],2))
            if vote["cycle"] == 7386:
                no, = [v for v in row["votes"] if v["vote"]=="NO"]
                ok(no["agent"]=="VOLUME_ANALYST" and "82/205" in no["reason"]
                   and outcome=="pool_or_age" and item["seconds"]==7.43, "TAPP changed")
        table.append(item)
    direct = [r for r in rows if r["evidence"]["dex_id"]=="pumpswap"
              and r["evidence"]["quote_mint"]==USDC]
    ok(Counter(x["code"] for x in table if x["approved"]) ==
       Counter(buy=3,pool_or_age=2,market=1,refused=1), "recheck notice codes")
    return dict(reviews=len(votes), markets=len(set(v["id"] for v in votes)),
                tens=len(table), approved=len(approved), submitted=activity["submitted"],
                finalized=activity["finalized"], rows=table,
                direct=len(direct), direct_best=max(x["yes"] for x in direct),
                direct_tokens=len(set(x["mint"] for x in direct)))


if __name__=="__main__":
    record=audit()
    print(n.write("dec26-checked.json", record))
    print({k:v for k,v in record.items() if k!="rows"})
    print([(v["time"],v["symbol"],v["score"],v.get("code",v["required"])) for v in record["rows"]])
