"""Read only the two supplied pages' wording, links and display instructions."""
import json
import re

SOURCES = {}


def _require(page, *phrases):
    for text in phrases:
        if text not in page:
            raise ValueError("Unsupported wording or display mapping: " + text)


def _fragment(page, key):
    # Decode the requested copy or navigation fragment, never a row collection.
    marker = '"' + key + '":'
    if page.count(marker) != 1:
        raise ValueError("Missing or ambiguous page section: " + key)
    return json.JSONDecoder().raw_decode(page.partition(marker)[2].lstrip())[0]


def proof(roadmap_html: str, scan_html: str):
    r, s = roadmap_html, scan_html
    if type(r) is not str or type(s) is not str:
        raise ValueError("Need two archived page texts")
    _require(r, "No strategy has passed yet.", "Paper only · 30 Dec 2026 UTC",
             "This page cannot authorize or place a trade.", "29 Dec · 30 min · Watch only",
             "30 Dec · Why keep checking repeats?", "In 15 minutes,",
             'id="scanReview">Open scan review', "get(id).href=model.links[id]",
             "38 checks revisited a market at the same amount.",
             "For 34, only the evidence time had changed.",
             "The previous visit, #8, had checked a different size.",
             "33 routine refreshes, four changes to inspect and one unverified repeat.")
    steps = _fragment(r, "steps")
    if (type(steps) is not list or len(steps) != 6 or any(type(x) is not dict for x in steps)
            or [[x.get("gone"), x.get("n")] for x in steps] !=
            [[1, 4], [0, 1], [0, 1], [0, 100], [0, 4], [None, None]]
            or any(type(x.get(k)) is not int for x in steps[:5] for k in ("gone", "n"))
            or [t[0] for t in steps[0].get("todo", [])] != ["done", "wait", "wait", "wait"]):
        raise ValueError("Historical checks cannot complete the plan")
    _require(steps[0]["observation"], "00:35–00:45 UTC sample, 8 of 60 passed Migration and Rug Guard",
             "None had both risk approvals or usable prices.")
    _require(steps[3]["observation"], "adds zero new sales to this count.")
    _require(steps[5]["observation"], "cannot submit orders or authorize a wallet.")
    _require(s, "← Back to the roadmap", "$('home').href=packet.links.home",
             'id="observed">Saved sample', 'id="fiction">Fictional example',
             "let fictional=!packet.observed", "active=(fictional?packet.example:packet.observed).model",
             "$('disclaimer').hidden=!fictional", "The votes and quotes here are fictional.",
             "fictional?'Fictional example · offline':'30 Dec 2026 · 00:35–00:45 UTC · Saved sample'",
             "All 60 reviews in this saved sample had a veto.",
             "fictional?packet.links.fake:packet.links.check",
             "fictional?packet.links.contract:packet.links.method",
             "$('fiction').addEventListener('click',()=>show(true))",
             "$('observed').addEventListener('click',()=>{if(packet.observed)show(false)})",
             "$('group').addEventListener('click',()=>{if(!grouped){grouped=true;render()}})",
             "$('separate').addEventListener('click',()=>{if(grouped){grouped=false;render()}})",
             "press('observed',!fictional);press('fiction',fictional)",
             "press('group',grouped);press('separate',!grouped)",
             "put('prices',ids.filter(i=>active.rows[i].quote).length)",
             "put('risks',groups.filter(g=>g.state==='approved').length)",
             "Risk pass only", "Market and risk rules only", "No order can be placed from this page.",
             "carry no trading permission", "Prices and fees are indications, never payments.",
             "% fewer lines.", "const k=[r.asset,r.pool,r.principal]",
             "g.changed.length===1&&g.changed[0]==='migration_at'",
             "check=groups.filter(q=>q.changed.length&&!timeOnly(q))", "for(const g of check)")
    a, b = _fragment(r, "links"), _fragment(s, "links")
    if (a.get("scanReview") != "ScanReview.html" or b.get("home") != "Roadmap.html"
            or len({b.get(k) for k in ("fake", "contract", "check", "method")}) != 4):
        raise ValueError("Ambiguous navigation")
    if re.search(r"\b(?:eligible to trade|ready to trade|permission granted|live trading approved|"
                 r"paper trades? earned|guaranteed profit|verified profit)\b", r + s, re.I):
        raise ValueError("Unsupported eligibility or achievement")
    return dict(
        result=dict(checked="archived wording and navigation only", market="1/4", paper="0/100",
                    saved_scope="30 Dec 2026, 00:35–00:45 UTC, 60 vetoes",
                    jump_scope="changed fields other than time at the same size",
                    live_authority=False),
        issues=[
            "Replace “Pip still runs each check.” with “Grouping leaves every saved check intact.”",
            "Replace “Open scan review” with “Review the 60 saved checks from 30 Dec, 00:35–00:45 UTC”.",
            "Before the change links, add “These links compare checks at the same size. They skip time-only changes, even when another size came between checks. Unverified repeats can lack a link. See the roadmap for size switches.”",
            "On the roadmap, replace “Review #10 looked unchanged compared with #3.” with “Only the evidence time differed between #3 and #10 at the same size.”",
            "Replace “↑ Earlier review” with “↑ Earlier review at this size”.",
            "Under Usable pairs, write “Both quotes available. This alone does not qualify the market or advance the plan.”",
        ])
