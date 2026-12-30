"""PIP-436. Check what a calendar review can establish using sealed summaries only."""
import json
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3] / "progress50"
SERIES = "evidence/round25/Status.json"
COUNT = "evidence/round25/Review.md"
SALE = "evidence/round35/Review.md"
SLOTS = "evidence/round37/Status.json"
CALENDAR = "evidence/round37/Review.md"
OFFICIAL = "evidence/round59/Result.json"
HANDOFF = "ops/Seventeenth.md"
SOURCES = {
    SERIES: "c5fda3f63006c3bef5987ad59b45293fa4b922c416024206e254e79f1b5ba178",
    COUNT: "6e51a1ebd4542b5c24405e94826435d2a139e5bbdba93c0cdddab994ed1c2db9",
    SALE: "cc3c848603636ad42b8d4c0e3cf9631025b833dc3e4d4e753cb2ec9b992f7dc4",
    SLOTS: "74f428284c1b05ca93f6b0c2f9f3136196206ebbce161121a10451bc199c3ba3",
    CALENDAR: "19b734482d335d8574fc69d3fdf2336d35cce4e2f09d26d8e797c7b27091cd0d",
    OFFICIAL: "f26dafbbd94ebaa1a60b336964c79238d4c56df31edd2f95d0c211d8562e2375",
    HANDOFF: "cc632020e22d5f3ea8944052bc80b613de329753e6f2178e3aedefff349f5e0d",
}


def proof():
    # Pins guard the input versions. Count only content checks, never files or sales.
    text = {}
    for name, digest in SOURCES.items():
        raw = (ROOT / name).read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError("Changed sealed summary " + name)
        text[name] = raw.decode("utf-8")
    checks = 0

    def require(condition, reason):
        nonlocal checks
        if not condition:
            raise ValueError(reason)
        checks += 1

    def evidence(name, *parts):
        require(all(part in text[name] for part in parts), name + " missing " + parts[0])

    status = json.loads(text[SERIES])
    steps, record = status["steps"], status["record"]
    calendar = json.loads(text[SLOTS])
    official = json.loads(text[OFFICIAL])["official"]
    require([x["step"] for x in steps] == [1, 2, 3, 4, 5, 6] and
            [x["state"] for x in steps] == ["current"] + ["waiting"] * 5,
            "step order or hold changed")
    require([steps[0]["gone"], steps[0]["n"]] == official["market"] == [1, 4]
            and [steps[1]["gone"], steps[1]["n"]] == [0, 1], "market or rule changed")
    require(calendar["eligible"] is False and calendar["retained_slots"] == 0
            and record["started"] is False and record["calendar"] is None, "registration changed")
    require([steps[2]["gone"], steps[2]["n"]] == [0, 1]
            and steps[2]["measure"] == "examples verified", "first example changed")
    require([steps[3]["gone"], steps[3]["n"]] == official["paper"] == [0, 100]
            and record["completed"] == calendar["fresh_trades"] == official["credit_added"] == 0,
            "sale counters disagree")
    require(official["live_authority"] is calendar["live_authority"] is False,
            "authority changed")
    require(record["cash"] == 8_000_000 and record["outstanding"] == record["open"] == 0
            and record["missed"] == 0 and not record["missed_ids"] and not record["open_ids"],
            "paper ledger changed")
    require([x["mark"] for x in record["marks"]] == [10, 25, 50, 100],
            "checkpoint sequence changed")
    require(all(x["reached"] is False and x["reviewed"] is False and x["digest"] is None
                for x in record["marks"]), "checkpoint credit changed")

    evidence(CALENDAR, "verify a complete exposure history", "confirm a genuinely new source period",
             "frozen rule, profile, source, separate review and exact UTC interval")
    evidence(CALENDAR, "Record the reservation before inspection.",
             "Cover all observations through the final exit.")
    evidence(CALENDAR, "Keep failed, unpriced, withdrawn and expired attempts consumed.",
             "A new rule or exchange cannot reclaim those dates.")
    evidence(CALENDAR, "rejects overlapping seconds, retries and obsolete receipts",
             "independently retain the latest receipt and the complete book")
    evidence(SALE, "actual research profile", "exact size and debit", "10 of 12 votes",
             "both risk approvals, no veto", "Reprice both legs if the size changes.")
    evidence(SALE, "Only a separate rule-timed sale with reconciled costs could count toward 100.",
             "A missing exit leaves the debit open.")
    evidence(COUNT, "A completed loss counts once, including the first example.",
             "A missed opportunity retains its reason.", "An unpriced exit keeps its debit and blocks replacement.")
    evidence(COUNT, "Balances carry forward", "counts sales at exit",
             "A new rule starts a new series and preserves the old one.")
    evidence(COUNT, "Each review at 10, 25, 50 and 100 binds every observation through that sale.",
             "include those through the instant of sale.")
    evidence(COUNT, "Earlier edits invalidate affected reviews.",
             "Duplicate or conflicting submissions withhold the affected checkpoint.",
             "Unresolved sales or missing reviews keep the next stage blocked at 100.")
    evidence(HANDOFF, "Activity on old data adds zero verified forward trades.",
             "No strategy was selected.")

    return {
        "decision": "Hold the first verified example at 0/1 and fresh sales at 0/100. PIP-444 checks calendar eligibility. It cannot supply a sale.",
        "disproof": "An overlapping or previously inspected period, a replaced history, or a reservation after inspection defeats a fresh-period claim. Even a valid reservation supplies no verified exit.",
        "next_test": "Ask the independent reviewer to reconcile the complete exposure history and latest retained receipt with the frozen rule, profile, source and UTC reservation before inspection, including coverage through the final exit.",
        "checks": checks,
        "claims": [
            "The sealed record has 1/4 market checks, 0/1 qualified rules and no independently retained fresh period. This check reserves no dates.",
            "Failed, unpriced, withdrawn and expired attempts consume their periods. Changing feed or rule cannot reuse them. A new rule starts a separate series that preserves the old record.",
            "The first independently verified, rule-timed sale at the actual paper size with reconciled costs would fill 1/1 and contribute exactly 1/100, even at a loss. An immediate resale quote cannot do this.",
            "Keep every observation in original order with balances carried forward. A miss keeps its reason. An unpriced exit retains its debit and blocks replacement.",
            "At 10, 25, 50 and 100, bind all observations through the closing instant, including misses during the final position. Edits invalidate affected reviews. Duplicate or conflicting submissions withhold the checkpoint.",
            "Unresolved sales or missing reviews block the next stage even at 100. No checkpoint grants trading authority.",
        ],
    }
