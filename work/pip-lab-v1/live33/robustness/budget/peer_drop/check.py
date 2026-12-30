"""PIP-463 integrated transport and caller timing checks. Virtual times only."""
import ast
import asyncio
from email.utils import format_datetime, formatdate, parsedate_to_datetime
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from runpy import run_path
from types import MethodType


BASE = Path(__file__).resolve().parents[2]
PREVIOUS = run_path(str(BASE / "peer_drop/staged/test.py"))
Candidate = PREVIOUS["Candidate"]
DETAIL = "RugCheck detail"


class ConnectTimeout(Exception):
    pass


class Headers(dict):
    def get_list(self, name):
        return super().get(name, [])

    def get(self, name, default=None):
        values = self.get_list(name)
        return ", ".join(values) if values else default


class Response:
    status_code = 200

    def __init__(self, clock, mint, kind, at):
        self.clock, self.mint, self.kind, self.at = clock, mint, kind, at

    async def __aenter__(self):
        self.clock.elapsed = max(self.clock.elapsed, self.at)
        if self.kind == "timeout":
            raise ConnectTimeout()
        date_offset, ages = {
            "current": (0, ["0"]), "age600": (-1, ["600"]), "date600": (-600, ["0"]),
            "age601": (-1, ["601"]), "date601": (-601, ["0"]), "future": (1, []),
            "missing": (0, []), "malformed": (0, ["+1"]), "bad_date": (0, ["0"]),
            "duplicate": (0, ["0", "0"]), "two_dates": (0, ["1"]),
            "wrong_identity": (0, ["0"]), "short_body": (0, ["1"]),
        }[self.kind]
        dates = [formatdate(self.clock.time() + date_offset, usegmt=True)]
        if self.kind == "missing":
            dates = []
        if self.kind == "bad_date":
            dates = ["invalid-date"]
        if self.kind == "two_dates":
            dates *= 2
        self.headers = Headers(date=dates, age=ages)
        return self

    async def __aexit__(self, *args):
        pass

    async def aiter_bytes(self, size):
        if self.kind == "short_body":
            yield b"{"
        else:
            yield json.dumps({"mint": "other" if self.kind == "wrong_identity" else self.mint}).encode("ascii")


class Transport:
    def __init__(self, clock):
        self.clock, self.script, self.calls = clock, [], []

    def stream(self, method, url, **kwargs):
        mint, recovery, status, at = self.script.pop(0)
        assert method == "GET" and url == f"https://report.invalid/fixture/{mint}/report"
        assert kwargs == ({"headers": {"Cache-Control": "no-cache"}} if recovery else {})
        self.calls.append((mint, recovery))
        return Response(self.clock, mint, status, at)


def _compiled(path):
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    owner = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MarketFeeds")
    method = next(n for n in owner.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "_fetch")
    helpers = {"_num", "_only_keys", "_nonfinite", "_finite_float", "_decode_report", "_report_mint"}
    defs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in helpers] + [method]
    assert len(defs) == 7 and not any(isinstance(n, (ast.Import, ast.ImportFrom)) for d in defs for n in ast.walk(d))
    constants = {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                 and isinstance(n.targets[0], ast.Name) and n.targets[0].id in ("_FULL_REPORT_BYTES", "_DEFAULT_RESPONSE_BYTES")}
    return PREVIOUS["_compile"](path), compile(ast.Module(defs, type_ignores=[]), str(path), "exec"), constants


def _fixture(compiled):
    batch, fetch, constants = compiled
    clock, feed, _ = PREVIOUS["_setup"](batch)
    clock.client = feed.client = Transport(clock)
    env = feed._inspect.__func__.__globals__
    env["httpx"].HTTPError = ConnectTimeout
    env.update(constants, mint_address=lambda text: text in ("A", "B"), math=math, json=json,
               format_datetime=format_datetime, parsedate_to_datetime=parsedate_to_datetime, re=re)
    exec(fetch, env)
    feed._fetch = MethodType(env["_fetch"], feed)
    return clock, feed


async def _batch(clock, feed, sources, elapsed, first, recovery=None, age=0):
    # The upstream collection cap starts before discovery, not at inspection launch.
    begin = clock.elapsed
    deadline = clock.monotonic() + 35
    clock.elapsed += elapsed
    start = clock.elapsed
    candidates = [Candidate(name, clock.time() - age) for name in ("A", "B")]
    client = clock.client
    before = len(client.calls)
    client.script = [(name, False, first, start + (4 if first == "timeout" else .25)) for name in ("A", "B")]
    if recovery:
        client.script.append(("A", True, recovery, start + 4.5))
    values = await feed._inspect_batch(candidates, [0, 1], deadline, sources)
    assert not client.script and [c.mint for c in values] == ["A", "B"]
    assert feed._rug_active is None
    # Bound the synthetic pipeline's enrichment and subsequent separate screen arithmetically.
    since_launch = clock.elapsed - start
    assert begin + 35 >= clock.elapsed + 9 and age + since_launch + 9 + 14 <= 120
    return dict(attempts=len(client.calls)-before, reports=sum(c.audit_at is not None for c in values),
                detail=sources.get(DETAIL), age_at_receipt=None if values[0].audit_at is None
                else clock.time()-values[0].audit_at, first_notes=list(values[0].notes),
                elapsed_to_reports=clock.elapsed-begin)


async def _run(compiled):
    clock, feed = _fixture(compiled)
    sources = {}
    no_room = await _batch(clock, feed, sources, 22, "timeout")
    assert no_room["attempts"] == 2 and no_room["reports"] == 0 and no_room["detail"] == "2 connection timeouts"
    assert no_room["elapsed_to_reports"] == 26 and not clock.deadlines
    ordinary = [await _batch(clock, feed, sources, 22, "current") for _ in range(2)]
    assert all(x["attempts"] == x["reports"] == 2 and x["detail"] is None for x in ordinary)
    assert DETAIL not in sources and not feed._rug_retry_blocked
    clock, feed = _fixture(compiled)
    quote_edge = await _batch(clock, feed, {}, 5, "timeout", age=93)
    assert quote_edge["attempts"] == 2 and quote_edge["reports"] == 0 and not clock.deadlines
    tested = {}
    for kind in ("age600", "date600", "age601", "date601", "future", "missing", "malformed",
                 "bad_date", "duplicate", "two_dates", "wrong_identity", "short_body"):
        clock, feed = _fixture(compiled)
        sources = {}
        sample = await _batch(clock, feed, sources, 20.5, "timeout", kind)
        valid = kind in ("age600", "date600")
        assert sample["attempts"] == 3 and sample["reports"] == int(valid), (kind, sample)
        assert sample["age_at_receipt"] == (600 if valid else None)
        assert sample["detail"] == "1 connection timeout" and feed._rug_retry_blocked
        assert all(d == 125.5 for d in clock.deadlines)
        tested[kind] = sample["first_notes"] or ["accepted at 600 seconds"]
        if kind == "age600":
            after = [await _batch(clock, feed, sources, 10, "current") for _ in range(2)]
            assert all(v["reports"] == v["attempts"] == 2 and v["detail"] is None for v in after)
            assert DETAIL not in sources and not feed._rug_retry_blocked
    return {"zero_room": no_room, "ordinary_after_zero_room": ordinary,
            "ordinary_after_recovery": after, "quote_edge": quote_edge, "header_checks": tested}


def run(path):
    return asyncio.run(_run(_compiled(Path(path))))


def boundary(path):
    async def _at_deadline():
        clock, feed = _fixture(_compiled(Path(path)))
        result = await _batch(clock, feed, {}, 21.5, "timeout", "current")
        assert result["elapsed_to_reports"] == 26 and result["attempts"] == 3 and result["reports"] == 0
        assert clock.deadlines and all(t == 126 for t in clock.deadlines)
        return result
    return asyncio.run(_at_deadline())


def compare():
    paths = {name: BASE / name / "data/feeds.py" for name in ("next", "budget")}
    before, after = map(run, paths.values())
    assert before == after
    edge = {name: boundary(path) for name, path in paths.items()}
    assert edge["next"]["detail"] == "1 connection timeout" and edge["budget"]["detail"] == "2 connection timeouts"
    return {"sha256": {k: sha256(p.read_bytes()).hexdigest() for k, p in paths.items()},
            "unchanged": before, "at_deadline": edge}


if __name__ == "__main__":
    result = compare()
    assert result == json.loads(Path(__file__).with_name("Results.json").read_text(encoding="utf-8"))
    print(json.dumps(result, sort_keys=True))
