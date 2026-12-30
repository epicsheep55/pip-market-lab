"""PIP-381. Read two pinned dashboard scripts only. No JS execution."""
import json
from hashlib import sha256
from pathlib import Path

WEB = Path(__file__).resolve().parents[3] / "steps/screen/strict/dashboard/web"
PINS = {
    "decision_review.js": "87d0e300375c857475fca35dc90102da3e1e319ec16d7090a2119867e9f51340",
    "app.js": "2c3a426b25c60bef87ed2ea158f7db88dfb07119bd2919e1e63471c81395cc67",
}
ANCHORS = {
    "decision_review.js": {
        11: "['RUG_GUARD', 'MACRO_CHIEF']", 19: "t <= now + 5 && now - t <= limit",
        30: "Scan stale or timestamp unverified", 39: "function ballot(",
        43: "row.cycle !== data.cycle", 44: "row.at > data.at", 47: "row.votes.length !== 12",
        58: "mandatory.filter", 60: "yes >= 10 && vetoes.length === 0",
        66: "path.vetoed !== Boolean(vetoes.length)", 82: "watch && walletVotes.some",
        138: "function gateReason(text)", 143: "exit quote skipped", 145: "? 'Sell' : 'Buy'",
        150: "Price impact above the cap", 159: "Round trip could cost over 5%",
        170: "Expired or missing quote", 172: "Entry and exit route or cost unverified",
        221: "function reasonsFor(best)", 225: "rugReason(text) : gateReason(text)",
        232: "reasons.length === 4", 242: "Watch-only reviews stop at 9/12",
        358: "window.pipBoardReviews", 367: "reasonsFor(result)", 373: "Number(b.row.approved)",
        377: "window.pipDecisionReview", 383: "interval + 65", 388: "!issue && !scanning",
        393: "result.yes > best.yes", 407: "now - at > 30 || at > now",
        408: "reasonsFor(best)", 419: "Waiting for 12 healthy voters", 435: "setText(node, reasons[i]",
    },
    "app.js": {
        137: "seconds=30", 199: "Both quotes expire after 60 seconds",
        216: "return 'Risk flag'", 217: "if(value===true)return 'Complete'",
        227: "return 'Missing evidence'", 238: "textValue(row[src.key+'_status'])",
        239: "evidenceState(row[src.key+'_coverage']", 305: "Price impact over limit",
        458: "textValue(row.quote_check)", 546: "esc(value)", 553: "function currentRoleBallot(s)",
        559: "s.vetoes.includes(v.agent)", 571: "function quorumExplanation(s)",
        585: "!currentRoleBallot(s)", 597: "s.vetoes.includes(v.agent)",
        602: "limiting the tally to 9/12", 615: "function voteDetails(s)",
        620: "esc(v.reason)", 624: "evidenceFor(src,s)", 630: "'Jupiter quote',s.quote_check",
        633: "quorumExplanation(s)", 640: "when(s.at,true)",
        641: "message+quorum+historicalNotice(s)+follow+showFills+quotePreview(s)",
        643: "Evidence at review", 1149: "That route check blocked",
        1226: "function quotePreview(s,compact=false)", 1228: "s.quote_coverage!==true",
        1229: "s.vote_path?.watches_only!==false", 1244: "excludes token account rent",
        1610: "function boardFace", 1620: "entry.reasons[0]", 1623: "verified?'Reviewed':'Recorded'",
        1631: "fresh(data.at,30)", 1638: "row.quote_coverage", 1691: "window.pipDecisionReview(panel,projection)",
        1870: "voteDetails(selected.get(scan))",
    },
}


def check():
    text = {}
    for name, pin in PINS.items():
        raw = (WEB / name).read_bytes()
        assert sha256(raw).hexdigest() == pin, name
        text[name] = raw.decode("utf8")
        lines = text[name].splitlines()
        for line, fragment in ANCHORS[name].items():
            assert fragment in lines[line - 1], (name, line)
    review, app = text["decision_review.js"], text["app.js"]
    assert not any(field in review for field in ("quote_status", "quote_check", "quote_coverage"))
    parts = app.splitlines()
    assert "textValue(row.quote_check)" in parts[237]
    assert "s.archived" in parts[1227] and "reference_only" in parts[1227]
    assert "quote_check" not in "".join(parts[1635:1638])
    assert "quote_status" not in "".join(parts[1635:1638])
    return {
        "source_pins": dict(PINS), "line_checks": sum(map(len, ANCHORS.values())), "other_checks": 5,
        "vetoes": ["RUG_GUARD", "MACRO_CHIEF"],
        "review": "decision_review.js 39–83 checks the 12 roles, vetoes, tally, path and watch status. Lines 221–236 share up to four explanations between the board and review panel.",
        "age": "Review accepts a scan interval plus 65 seconds and at most 5 seconds future skew. Over 30 seconds or future-dated votes show as recorded. Waiting for voters adds its own recorded warning. The 60-second quote expiry is a separate tooltip.",
        "selection": "The board prefers passed reviews, then YES count and time. The panel prefers highest complete tally then latest. The detail modal uses the selected ballot.",
        "already_explained": "Explicit buy or sell impact, generic above-cap impact, route and expiry failures, estimated round-trip loss above 5%, watch-only ceiling and veto reasons.",
        "gap": "No combined explanation in these scripts links a verified quote label to a Risk Gate refusal. Quote status and coverage are separate from the veto. A generic impact reason gives no side.",
        "detail": "app.js 615–643 displays dated votes, the Jupiter quote check and per-source evidence. Source detail prefers the status field and falls back to the quote check. Coverage false with a plain verified label can read as missing evidence.",
        "narrowest_display_change": "app.js 641, within voteDetails, after message+quorum and before historicalNotice. Use a current-role, validated ballot with a matching Risk Gate veto and same-review quote evidence. Escape fixed explanatory text. Omit if ambiguous.",
        "limits": "Keep quotePreview 1226–1245 separate. It suppresses archived, reference, watch-only and incomplete coverage estimates. Board refresh keys at 1636–1638 omit quote status and quote check. This audit ran no UI and tested no payload.",
    }


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
