"""Invented normalized inputs only. No reads, writes, clocks or remote sources."""
import datetime
from hashlib import sha256


def row(i, price=100, eligible=True, **extra):
    result = dict(id=str(i), rank=i, symbol="TEST" + str(i), slug="test-" + str(i),
                  page=(i-1)//100, active=True, cap="1000000000",
                  volume=str(100000000 - 10000*i), price=str(price),
                  h="1", d="4" if eligible else "0", w=str(min(i, 20)))
    result.update(extra)
    return result


def compact(*blocks):
    """Make any number of miniature visits up to 12, repeating the last block."""
    from copy import deepcopy
    slots = [f"{2*i:02d}40" for i in range(12)]
    visits = []
    for i, slot in enumerate(slots):
        rows = deepcopy(blocks[min(i, len(blocks)-1)])
        visits.append(None if rows is None else dict(rows=rows, status="complete", slot=slot))
    return dict(slots=slots, visits=visits, halted=None)


def sample():
    """Full shape for in-memory checks. All hashes and page metadata are invented."""
    slots = [f"{2*i:02d}40" for i in range(12)]
    rosters = (
        (1, 2, 3, 4, 5, 6, 101, 102), (1, 2, 3, 4, 6, 101), (2, 3, 4, 101),
        (2, 3, 4, 101), (1, 2, 3, 4, 5, 6, 101, 102), (4, 5, 102), (),
        (1, 5, 101), (2, 3, 4, 6, 101, 102), (2, 3, 4, 5, 6, 102),
        (2, 3, 4, 5, 6, 102), (1, 3, 4, 5, 6, 101),
    )
    def fake(text):
        return sha256(("fixture " + text).encode()).hexdigest()
    visits = []
    for t, (slot, names) in enumerate(zip(slots, rosters, strict=True)):
        when = datetime.datetime(2026, 12, 29, 2*t, 40, 1, tzinfo=datetime.UTC)
        start = int(when.timestamp()) * 1000
        rows = [row(i, 100 + (i * 17 + t * 11 + i * t) % 23, i in names,
                    w=str(i if i <= 6 else 7 if i == 101 else 8))
                for i in range(1, 2001)]
        pages = []
        for j in range(20):
            sent = start + j * 1600
            pages.append(dict(start=j*100, count=100, total=2000, sent=sent,
                              received=sent+100, bytes=35000, sync=sent-5000,
                              next=(j+1)*100 if j < 19 else None,
                              hash=fake(f"page {slot} {j}")))
        small = [str(i) for i in names if i <= 100]
        # Strictly falling volume and increasing movement score on eligible IDs.
        picks = dict(liquid=small[:5], core=small[::-1][:5],
                     broad=[str(i) for i in names[::-1][:5]])
        counts = dict(movement=2000-len(names))
        if names:
            counts["eligible"] = len(names)
        screen = dict(raw=2000, distinct=2000, duplicates=0, collisions=0,
                      conflicts=0, picks=picks, counts=counts)
        visits.append(dict(attempted=20, begin=start, finish=start+30500,
                           rows=rows, pages=pages, status="complete", slot=slot,
                           schedule=fake("schedule"), claim=fake("claim " + slot),
                           halted=None, screen=screen,
                           attribution="Data provided by CoinLore https://www.coinlore.com/"))
    return dict(slots=slots, visits=visits, halted=None, last=visits[-1]["begin"],
                schedule=fake("schedule"), head=fake("head"))
