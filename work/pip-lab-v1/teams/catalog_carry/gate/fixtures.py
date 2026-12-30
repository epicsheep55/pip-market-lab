"""Invented records only. Copy the schedule and method files, never observations."""
from pathlib import Path

from . import source

AFTER = 1798588800000  # 2026-12-30 00:00 UTC
METHOD_ROOT = Path(__file__).resolve().parents[2] / "broad_catalog"


def _rows(n):
    # One usable reference per page at minimum. No other real-data properties.
    return [dict(page=(i - 1) // 100, id=str(i), symbol=f"R{i}", slug=f"asset-{i}", rank=i,
                 active=True, price="3" if i <= 5 or i % 100 == 1 else None,
                 cap="100000000" if i <= 5 else None, volume="10000000",
                 h="0.1", d="2", w="1") for i in range(1, n + 1)]


def _observation(local, slot, start, claim, kind):
    n = {"compact": 1, "halt": 0}.get(kind, 2000)
    rows = _rows(n)
    pages = []
    for k, pos in enumerate(range(0, n, 100)):
        sent = start + 1600 * k
        pages.append(dict(start=pos, count=min(n-pos, 100), total=n,
                          next=pos+100 if pos+100 < n else None, sent=sent, received=sent+50,
                          sync=None if kind == "stale" and k == 1 else sent,
                          bytes=12345, hash=source._sha(f"invented-{slot}-{k}".encode())))
    complete = kind == "complete"
    return dict(slot=slot, attribution=local["run"].HREF, schedule=source.SCHEDULE, claim=claim,
                begin=start, finish=start+1600*len(pages)+50, attempted=max(1, len(pages)),
                halted="http_429" if kind == "halt" else None, rows=rows, pages=pages,
                status="complete" if complete else "unknown",
                screen=local["model"].screen(rows, complete))


def build(root: Path, mode="complete"):
    """Use a new, empty fixture directory. Return head, final, first claim and first visit."""
    root = root.resolve(strict=True)
    if any(root.iterdir()) or root == METHOD_ROOT:
        raise ValueError("empty synthetic directory required")
    if mode not in {"complete", "missing", "stale", "halt", "interrupted", "compact"}:
        raise ValueError("unknown synthetic case")
    for file in (*source.FILES, "Schedule.json"):
        dst = root / file
        dst.parent.mkdir(parents=True, exist_ok=True)
        with dst.open("xb") as f:
            f.write(source._read(METHOD_ROOT, file))
    local, _ = source._methods(root)
    run = local["run"]
    head = source.SCHEDULE
    for j, s in enumerate(source.SLOTS):
        if mode == "missing" and j == 2:
            continue
        t = run.clock(s) + 5000
        claim = run.save(f"Claim-{s}.json", dict(slot=s, previous=head, schedule=source.SCHEDULE, at=t))
        if mode == "interrupted" and j == 1:
            head = claim
            break
        kind = mode if mode == "compact" or (mode in {"stale", "halt"} and j == 1) else "complete"
        head = run.save(f"Visit-{s}.json", _observation(local, s, t+1, claim, kind))
        if not j:
            first = (claim, head)
        if kind == "halt":
            break
    history = run.history()
    assert history["head"] == head and local["independent.ledger"].validate(history)
    original = local["outcome"].analyze(history, len(source.SLOTS))
    final = run.save("Final.json", original)
    return head, final, *first
