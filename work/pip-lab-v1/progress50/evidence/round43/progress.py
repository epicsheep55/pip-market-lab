"""PIP-379. Read-only progress projection from archived, anonymous research only."""
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
SOURCES = {
    "steps/window/Rows.json":"81d49f7f978b99bd64f951aad278a314aad99205b63a84b20fdb329cc15f91e5",
    "steps/window/Counts.json":"a833a6975fa16a3b81689a20b6ac76b010692feadf8865e2801ce1fe5a8de2f7",
    "steps/window/Plan.md":"e0cd485d42c75b655bf72c30e2006ebbd6f2eded549a37590df4d537a835cd76",
    "evidence/round36/Result.json":"4372ef612f9429e393a0e90943ab8b08ec0136b3abaa503284187f243ce951ad",
    "evidence/round36/Review.md":"49e6fec6b69417da09f321b2f6a112b465bb649f9c7d2c161c239ad5c87e1eeb",
    "evidence/round35/Status.json":"19c039dfe1dadff25f3dbbfcafc02d7752933e863b041d2504442e8fe72199b5",
    "evidence/round37/Status.json":"74f428284c1b05ca93f6b0c2f9f3136196206ebbce161121a10451bc199c3ba3",
    "evidence/round41/Comparison.json":"2163f9fa060124352f464ade64a54fee62308aa741f78010b16b8bfa0ba4a38a",
    "evidence/round41/Tests.json":"94916d9a7aaac198b4fcd8612c7d5f7992e3333ab1aeee19ae370d57bba60d02",
}
STAGES = ("all","market","preliminary","usable","qualifies")


def _read(name):
    path=BASE/name
    if path.resolve()!=path or not path.is_file():
        raise ValueError("Unavailable record")
    item=path.read_bytes()
    if sha256(item).hexdigest()!=SOURCES[name]:
        raise ValueError("Review needed for changed input "+name)
    return json.loads(item) if name.endswith(".json") else None


def _market(row):
    return (row["asset"]!=row["pool"] and all(row[k] is True for k in
            ("dex","confirmed","source","same_mint","same_pool","covered"))
            and row["migration_at"] is not None
            and 0 <= D(str(row["at"]))-D(str(row["migration_at"])) <= 90)


def _summaries(rows):
    market=[r for r in rows if _market(r)]
    preliminary=[r for r in market if r["migration"] and r["rug"]]
    # Always evaluate the original market credit separately from price availability.
    approved=[r for r in preliminary if r["macro"] and not r["veto"]]
    usable=[r for r in preliminary if r["quote"]]
    final=[r for r in approved if r["quote"]]
    cohorts=(rows,market,preliminary,usable,final)
    return dict(counts=[len(c) for c in cohorts],
                pools=[len({(r["asset"],r["pool"]) for r in c}) for c in cohorts],
                repeats=[len(c)-len({(r["asset"],r["pool"],r["principal"]) for r in c}) for c in cohorts],
                approved=[r["i"] for r in approved])


def report():
    docs={name:_read(name) for name in SOURCES}
    rows=docs["steps/window/Rows.json"]
    result=docs["evidence/round36/Result.json"]
    prior=docs["evidence/round35/Status.json"]
    history=docs["evidence/round37/Status.json"]
    daily=docs["evidence/round41/Comparison.json"]
    replay=docs["evidence/round41/Tests.json"]
    whole=_summaries(rows)
    exact=_summaries([r for r in rows if r["principal"]==500000])
    if (whole["approved"]!=result["qualified"] or whole["approved"] or result["first"] is not None
        or result["verified_trades"] or prior["verified_trades"] or prior["live_authority"]
        or (prior["gone"],prior["n"])!=(1,4) or history["fresh_trades"] or history["eligible"]
        or daily["full"]["cash"]!=4 or replay["fresh_trades"] or replay["roadmap_credit"]):
        raise ValueError("New evidence requires a separate review")
    entry,=result["comparisons"]
    row=rows[entry["i"]]
    if (row["principal"]!=500000 or row["back"]!=482295 or row["threshold"]!=535000
        or row["macro"] or not row["veto"] or row["macro_reason"]!="cost"
        or not entry["pass_zero"] or entry["pass_charged"]):
        raise ValueError("Evidence contradicts the selected example")
    def check(key,condition,blocker,action,example):
        i=STAGES.index(key)
        return dict(id=key,all=whole["counts"][i],exact50=exact["counts"][i],
                    condition=condition,blocker=blocker,next=action,example=example)
    return dict(
        market=dict(done=prior["gone"],total=prior["n"]),
        paper=dict(done=history["fresh_trades"],total=100),
        stages=list(STAGES),
        all=whole["counts"],exact50=exact["counts"],
        pools=dict(all=whole["pools"],exact50=exact["pools"]),
        repeats=dict(all=whole["repeats"],exact50=exact["repeats"]),
        repeat_scope="A repeat is another review of the same asset, pool and size within that stage. Pool totals ignore size.",
        approved_markets=len(whole["approved"]),
        diagnostic_only=True,
        fee_test=dict(unit="microdollars",principal=entry["principal"],minimum=entry["back"],
                      fee_per_side=entry["fee"],required=entry["charged"],zero_fee_required=entry["zero"],
                      zero_fee_gain=entry["back"]-entry["principal"]),
        checks=[
            check("all","Keep every review in the predeclared window.",
                  "Repeat checks of one market can inflate apparent coverage.",
                  "Show distinct markets and repeat checks alongside totals.",
                  "The 105 reviews at 50¢ covered 30 markets."),
            check("market","Verify the matching PumpSwap asset, distinct pool and migration source within 90 seconds.",
                  "35 reviews lacked a complete market match.",
                  "Keep only timely, matching source evidence for this check.",
                  "A quote from a different pool cannot qualify."),
            check("preliminary","Require Migration and Rug Guard approval for the same observation.",
                  "Only 37 of 144 matching reviews passed both preliminary checks.",
                  "Check for both original prices even if Macro vetoed the case.",
                  "A preliminary pass cannot replace the Macro vote."),
            check("usable","Retain a usable public purchase and immediate sale indication.",
                  "One of the 37 preliminary reviews supported a price comparison.",
                  "Check the exact amount against the original charge assumption.",
                  "A 75¢ indication cannot establish the fixed 50¢ exercise."),
            check("qualifies","Require original Rug Guard and Macro Chief approvals with no veto.",
                  "The 50¢ example returned an indicative $0.482295 against a $0.535000 threshold.",
                  "Independently confirm the first fresh qualifying market in scan order. Check freshness again at review.",
                  "Removing the fee clears one threshold. The recorded veto still stands.")],
        market_scope="The market rule is known. Its next check requires both risk approvals, independently of price diagnostics.",
        paper_condition="A new, independently reconciled paper purchase and rule-timed sale at the exact size.",
        paper_blocker="The sole usable indication was an immediate reference check with a veto.",
        paper_next="After qualification, verify the exact purchase and minimum sale routes, then all costs.",
        paper_example="Four profitable historical daily cases add zero new paper trades.",
        live_authority=False)


def verify(candidate):
    """Check a complete published projection. No submitted value can update progress."""
    def compare(a,b):
        if type(a) is not type(b):
            return False
        if type(b) is dict:
            return (a.keys()==b.keys() and all(type(k) is str for k in a) and
                    all(compare(a[k],b[k]) for k in b))
        if type(b) is list:
            return len(a)==len(b) and all(compare(x,y) for x,y in zip(a,b))
        return a==b
    if not compare(candidate,report()):
        raise ValueError("Unverified or mismatched progress")
    return True
