"""One research handoff per assigned team."""
from pathlib import Path
import re
LIVE = Path(__file__).resolve().parents[2]
STATUS = (
    ("evidence50","next/closed.py","exercise","Preserve a known debit on any inconsistent exit."),
    ("execution","next/Review.md","proposal","Check message age at response completion."),
    ("costs","next/Clarification.md","comparison","A reference lacks a candidate minimum."),
    ("robustness","next/data/feeds.py","staged","Match risk reports to each candidate."),
    ("ideas","next/Protocol.md","hold","Four hypothetical balances share one time slot."),
    ("routing","next/harness.py","exercise","A reader handoff can stop locally."),
    ("opportunity","next/proposal.py","proposal","One safety refusal cannot prove rotation effects."),
    ("validation","After.json","exercise","A current pair can coexist with a risk outage."),
    ("dataset","next/Prospective.json","hold","No forward date approved."),
    ("visual","Review.md","staged","Compare display with the same published cycle."),
    ("challenge","next/Review.md","historical","A skipped trade can restore later opportunities."),
)


def proof():
    rows = []
    brief = (LIVE / "Brief.md").read_text(encoding="utf-8")
    listed = re.findall(r"^\| (4[67][0-9]) \| ([a-z0-9]+) \|", brief, re.M)
    assert len(listed) == len(STATUS) == 11
    for (number, name), (team, path, status, limit) in zip(listed, STATUS):
        source = LIVE / team / path
        assert name == team and source.is_file() and source.resolve().is_relative_to(LIVE / team)
        rows.append(dict(task="PIP-"+number,team=team,proof=source.relative_to(LIVE).as_posix(),
                         type=status,limit=limit))
    for k in ("proof","team","task","limit"):
        assert len({r[k] for r in rows}) == len(rows)
    return dict(checks=16, rows=rows, root="live33", verified_trades=0, live_authority=False,
                scope="11 research handoffs. Linked paths and assigned distinctions only.")
