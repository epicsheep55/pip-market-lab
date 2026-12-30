"""RugCheck response boundaries on synthetic streams. No client, imports of the app or waits."""
import ast
import asyncio
from email.utils import formatdate
import json
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace


class HTTPError(Exception):
    """Only the caught HTTP exception hierarchy is modeled."""


class ConnectTimeout(HTTPError):
    pass


class PoolTimeout(HTTPError):
    pass


class ReadTimeout(HTTPError):
    pass


class ConnectError(HTTPError):
    pass


class OuterTimeout:
    def __init__(self, seconds):
        assert seconds == 5

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


def _extract(source, clock, mint):
    cls = source["_extract"](clock)
    env = cls._fetch.__globals__
    tree = ast.parse(source["_source_text"]())
    names = {"_report_mint", "_only_keys", "_nonfinite", "_finite_float", "_decode_report"}
    functions = [x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name in names]
    assert {x.name for x in functions} == names
    assert not any(isinstance(x, (ast.Import, ast.ImportFrom)) for fn in functions for x in ast.walk(fn))
    for x in tree.body:
        if isinstance(x, ast.Assign) and isinstance(x.targets[0], ast.Name):
            if x.targets[0].id in ("RUG", "_FULL_REPORT_BYTES"):
                env[x.targets[0].id] = ast.literal_eval(x.value)
    env["mint_address"] = lambda key: key == mint
    env["httpx"].HTTPError = HTTPError
    env["asyncio"] = SimpleNamespace(timeout=OuterTimeout)
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(source["SOURCE"]), "exec"), env)
    url = env["RUG"] + "/" + mint + "/report"
    assert env["_report_mint"](url) == mint
    return cls, url


async def _check():
    source = run_path(str(Path(__file__).with_name("outages.py")))
    clock, mint = source["Clock"](), "synthetic-report-only"
    cls, url = _extract(source, clock, mint)

    class Stream:
        def __init__(self, case):
            self.case = case
            self.status_code = case.get("code", 200)
            self.headers = {}

        async def __aenter__(self):
            clock.tick += self.case.get("elapsed", 0)
            if "failure" in self.case:
                raise self.case["failure"]
            if "date" in self.case:
                self.headers["date"] = formatdate(clock.time() + self.case["date"], usegmt=True)
            if "age" in self.case:
                self.headers["age"] = self.case["age"]
            return self

        async def __aexit__(self, *args):
            return False

        async def aiter_bytes(self, size):
            if self.case.get("body") == "empty":
                return
            if self.case.get("body") == "read_timeout":
                raise ReadTimeout()
            key = "different-synthetic-report" if self.case.get("body") == "wrong" else mint
            yield json.dumps({"mint": key}).encode("ascii")

    class Transport:
        def __init__(self):
            self.calls = 0
            self.next = {}

        def stream(self, method, target, **kwargs):
            assert method == "GET" and target == url and not kwargs
            self.calls += 1
            return Stream(self.next)

    async def request(obj, spec):
        obj.client.next = spec
        body, stamp, status = await obj._fetch(url, 600)
        assert (body == {"mint": mint}) == (status == "OK") == (stamp is not None)
        return {"status": status, "age_s": None if stamp is None else clock.time() - stamp}

    def fixture():
        obj = cls()
        obj.client, obj.cooldown = Transport(), {}
        return obj

    failures = {}
    connect = dict(failure=ConnectTimeout(), elapsed=4)
    for label, spec, expected in (
            ("connect_4s", connect, "ConnectTimeout"),
            ("outer_5s", dict(failure=TimeoutError(), elapsed=5), "TimeoutError"),
            ("pool", dict(failure=PoolTimeout()), "PoolTimeout"),
            ("read", dict(body="read_timeout"), "ReadTimeout"),
            ("lookup_wrapped", dict(failure=ConnectError("lookup failure")), "ConnectError"),
            ("connection_refused_wrapped", dict(failure=ConnectError("refused")), "ConnectError"),
            ("http_503", dict(code=503), "HTTP 503")):
        obj = fixture()
        record = await request(obj, spec)
        assert obj.client.calls == 1 and record == {"status": expected, "age_s": None}
        failures[label] = record["status"]

    responses = {}
    for label, spec, status, age in (
            ("missing_date_age", {}, "OK", 0),
            ("age_only", dict(age="60"), "OK", 60),
            ("date_only", dict(date=-95), "OK", 95),
            ("fresh_date_and_age", dict(date=0, age="0"), "OK", 0),
            ("future_60s", dict(date=60, age="0"), "OK", 0),
            ("future_61s", dict(date=61, age="0"), "stale", None),
            ("cache_600s", dict(date=-45, age="600"), "OK", 600),
            ("cache_601s", dict(date=-45, age="601"), "stale", None),
            ("date_601s", dict(date=-601, age="1"), "stale", None),
            ("date_older_than_age", dict(date=-210, age="120"), "OK", 210),
            ("age_older_than_date", dict(date=-20, age="120"), "OK", 120),
            ("empty_body", dict(date=0, age="0", body="empty"), "invalid report", None),
            ("other_mint", dict(date=0, age="0", body="wrong"), "invalid report", None)):
        obj = fixture()
        assert (await request(obj, connect))["status"] == "ConnectTimeout"
        assert obj.client.calls == 1 and not obj.cooldown
        # The test supplies a second call explicitly. _fetch never schedules it.
        record = await request(obj, spec)
        assert obj.client.calls == 2 and record == {"status": status, "age_s": age}
        responses[label] = record
    assert responses["missing_date_age"] == responses["future_60s"] == responses["fresh_date_and_age"]
    return {"failures": failures, "second_response": responses,
            "automatic_retries": 0, "snapshot_ambiguity": True}


def run():
    return asyncio.run(_check())


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
