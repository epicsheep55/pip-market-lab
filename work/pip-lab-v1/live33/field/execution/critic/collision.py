"""A later count of fresh pairs cannot be reconstructed from the maximum deadline."""
import ast
from hashlib import sha256
import json
from pathlib import Path


OP = Path(__file__).resolve().parents[3]/"operator"


def source(name,pin):
    data = (OP/name).read_bytes()
    assert sha256(data).hexdigest() == pin
    return ast.parse(data)


def check():
    monitor = source("trial02/core/quote_monitor.py","d18b6fd591a352674922f6123b171e567cf26480d0106b11942e4af3c6ad217b")
    proof = source("trial02/agents/proof.py","74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b")
    observer = source("observe.py","acdcd85f273ebdaa0564c100736c4eb4d831011ae4a65ab0c88d89d45b9ce14d")
    ttl, = [n.value.value for n in proof.body if isinstance(n,ast.Assign)
            and ast.unparse(n.targets[0])=="QUOTE_TTL"]
    assert ttl==60
    rules = ast.unparse(monitor)
    assert "0 <= end - begin <= 12" in rules
    assert "end <= row['at'] <= begin + QUOTE_TTL" in rules
    assert "until = max(until, begin + QUOTE_TTL)" in rules
    assert "c['quote_at'] <= c['exit_quote_at'] <= t <= c['quote_at'] + 60" in ast.unparse(observer)
    review,published,capture = 114,115,116

    def export(rows):
        if not all(0 < b <= s <= b+12 and s <= review <= b+ttl for b,s in rows):
            return None
        assert review <= published <= capture
        return dict(complete=len(rows),fresh_rows=fresh(rows,capture),
                    fresh_until_ms=1000*max(b+ttl for b,s in rows),now_ms=1000*capture)

    def fresh(rows,when):
        return sum(b <= s <= when <= b+ttl for b,s in rows)

    # Only the first pair differs. A later scan time probes these same old pairs.
    a,b = ((100,103),(110,113)), ((105,108),(110,113))
    packet = export(a)
    assert packet == export(b) == dict(complete=2,fresh_rows=2,fresh_until_ms=170000,now_ms=116000)
    counts = {str(t):[fresh(a,t),fresh(b,t)] for t in (160,163,165,166,170,171)}
    assert list(counts.values()) == [[2,2],[1,2],[1,2],[1,1],[1,1],[0,0]]
    # Last expiry moves if the latest pair changes. An invalid row cannot substitute.
    assert export((a[0],(111,114)))["fresh_until_ms"] == 171000
    assert export((a[0],(110,109))) is None
    assert export(((90,103),a[1])) is None
    assert export(((50,53),a[1])) is None
    # With only one pair the latest deadline is its own inclusive deadline.
    assert export((a[1],))["fresh_until_ms"] == 170000
    assert fresh((a[1],),170)==1 and fresh((a[1],),171)==0
    return dict(shared_export=packet,prior_pairs_still_fresh_at=counts,
                earliest_expiries=[160,165],later_count_identifiable=False,
                limit="At 163 only one or two prior pairs can be asserted. No next-cycle pair may be credited.")


if __name__ == "__main__":
    print(json.dumps(check(),sort_keys=True))
