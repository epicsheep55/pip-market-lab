"""PIP-461. Compare the staged reader to a body-end veto with synthetic inputs."""
import ast
import hashlib
import json
from collections import Counter
from decimal import Decimal
from email.utils import formatdate, parsedate_to_datetime
from pathlib import Path
from types import SimpleNamespace


HERE = Path(__file__).resolve()
# Byte-identical to live33/operator/staged/data/market_checks.py at review.
BEFORE = HERE.parents[4] / "progress50/steps/screen/before/data/market_checks.py"
AFTER = HERE.parents[1] / "data/market_checks.py"
PIN = "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107"
NEW_PIN = "65acf1deecaf8cc8637b98f82b8e4b1c2150732d63e27a878492b63b82094f24"
NS, T, LIMIT = 10**9, 1700000000, 196608
OK, STALE = "accepted", "stale or invalid response"
BODY = b'{"v":0.25000000000000000001}'
ENDPOINTS = (("order",8),("order",15),("build",8),("price",60),
             ("rpc_mint",30),("rpc_migration",30))


def profiles():
    calls = []
    for name in ("market_checks.py","entry_quotes.py","migration.py"):
        tree = ast.parse((BEFORE.parent/name).read_bytes())
        for node in ast.walk(tree):
            if isinstance(node,ast.Call) and getattr(node.func,"id",None) == "_request":
                ttl, = [kw.value.value for kw in node.keywords if kw.arg == "ttl"]
                url = {"PRICE":"price","QUOTE":"order","endpoint":"build"}.get(
                    getattr(node.args[2],"id",None),
                    "rpc_migration" if name=="migration.py" else "rpc_mint")
                assert node.args[1].value == ("POST" if url.startswith("rpc_") else "GET")
                calls.append((url,ttl))
    assert Counter(calls) == Counter(ENDPOINTS)
    return calls


def isolate(path):
    source = path.read_bytes()
    digest = hashlib.sha256(source).hexdigest()
    assert digest == (PIN if path == BEFORE else NEW_PIN)
    tree = ast.parse(source)
    selected = [x for x in tree.body if getattr(x, "name", "") in
                {"_request", "_unique", "Unavailable"}]
    assert len(selected) == 3
    subset = ast.Module(selected, [])
    assert not any(isinstance(x,(ast.Import,ast.ImportFrom)) for x in ast.walk(subset))
    tree.body = [x for x in tree.body if getattr(x,"name","") != "_request"]
    return compile(subset, "<synthetic reader>", "exec"), ast.dump(tree), digest


class Scope:
    async def __aenter__(self):
        return self

    async def __aexit__(self,*exc):
        return False


def observe(code, endpoint, ttl, *, age=None, date_age=0, elapsed=0, tail=0,
            wall_jump=0, status=200, headers=None, body=BODY, no_date=False,
            interrupted=False, prior_cooldown=False):
    """The final await can consume time even when it yields no further bytes."""
    base = int(date_age // 1)
    initial = T + (date_age - base)
    ticks = 10 * NS
    wall_samples, mono_samples, requests = [], [], []
    state = dict(read=False)
    rpc = endpoint.startswith("rpc_")
    extra = {"json":{"example":endpoint}} if rpc else {"params":{"example":"only"}}
    if ttl == 8:
        extra["auth"] = None

    def wall():
        wall_samples.append(ticks)
        return initial + (ticks - 10*NS)/NS + (wall_jump if state["read"] else 0)

    def mono_ns():
        mono_samples.append(ticks)
        return ticks

    class FakeHTTPError(Exception):
        pass

    class Stream(Scope):
        def stream(self, method, parsed, **kwargs):
            assert method == ("POST" if rpc else "GET")
            assert kwargs == dict(timeout=4,follow_redirects=False,
                                  headers={"Cache-Control":"no-cache","Accept-Encoding":"identity"},**extra)
            requests.append(1)
            self.status_code = status
            self.headers = {} if no_date else {"date":formatdate(T-base,usegmt=True)}
            if age is not None:
                self.headers["age"] = age
            self.headers.update(headers or {})
            return self

        async def aiter_bytes(self,size):
            nonlocal ticks
            assert size == 16384
            state["read"] = True
            ticks += elapsed
            yield body[:2]
            if interrupted:
                raise FakeHTTPError
            for i in range(2,len(body),size):
                yield body[i:i+size]
            ticks += tail

    client, host = Stream(), "synthetic.invalid"
    cool = {client:{host:11}} if prior_cooldown else {}
    def timeout(seconds):
        assert seconds == 4.5
        return Scope()
    def url(value):
        assert value == endpoint
        return SimpleNamespace(scheme="https",host=host,userinfo="",fragment="")
    env = dict(json=json, Decimal=Decimal, parsedate_to_datetime=parsedate_to_datetime,
               time=SimpleNamespace(time=wall,monotonic_ns=mono_ns,monotonic=lambda:ticks/NS),
               asyncio=SimpleNamespace(timeout=timeout), _COOL=cool, _LIMIT=LIMIT, QUOTE="order",
               httpx=SimpleNamespace(URL=url,HTTPError=FakeHTTPError,InvalidURL=FakeHTTPError))
    exec(code,env)
    coro = env["_request"](client,"POST" if rpc else "GET",endpoint,ttl=ttl,**extra)
    try:
        coro.send(None)
    except StopIteration as done:
        assert done.value == ({"v":Decimal("0.25000000000000000001")} if endpoint=="order"
                              else {"v":0.25})
        result = OK
    except env["Unavailable"] as exc:
        result = str(exc)
    else:
        raise AssertionError("unexpected wait")
    assert len(requests) == (0 if prior_cooldown else 1)
    if state["read"]:
        assert wall_samples == [10*NS]
    return result, state["read"], cool.get(client,{}).get(host), mono_samples


def timings(ttl):
    # Straight integer margins, independent of the proposed floating elapsed formula.
    for title, age, date, budget in (
        ("date", "0", ttl-1, NS), ("age", str(ttl-1), 0, NS),
        ("both", str(ttl-1), ttl-1, NS), ("fraction",str(ttl-2),ttl-1.5,3*NS//2),
        ("future_age",str(ttl-1),-5,NS), ("absent_age",None,ttl-.5,NS//2)):
        for delta in (-1,0,1):
            yield title, dict(age=age,date_age=date,elapsed=budget-1,tail=1+delta), delta <= 0
    for name, kwargs, accepted in (
        ("at_date",dict(date_age=ttl),True), ("date_passed",dict(date_age=ttl,tail=1),False),
        ("at_age",dict(age=str(ttl)),True), ("age_passed",dict(age=str(ttl),elapsed=1),False),
        ("rollback",dict(tail=-1),False),
        ("wall_back",dict(date_age=ttl-1,tail=NS+1,wall_jump=-100),False),
        ("wall_ahead",dict(date_age=ttl-1,tail=NS,wall_jump=100),True),
        ("future_edge",dict(date_age=-5,elapsed=NS),True),
        ("past_five",dict(date_age=5,elapsed=NS),True)):
        yield name, kwargs, accepted


def preserved(ttl):
    for h in ("+1","0_1"," \t01 ","\u0661"):
        yield dict(age=h), OK
    for h in ("1, 2","1.0","bad"):
        yield dict(age=h), "unavailable"
    for h in ("-1",str(ttl+1)):
        yield dict(age=h), STALE
    for h in ("Identity","identity, identity","identity, gzip","gzip",""):
        yield dict(headers={"content-encoding":h}), STALE
    for code in (401,403,451,500,302,204):
        yield dict(status=code), f"HTTP {code}"
    yield dict(status=429,headers={"retry-after":"17"}), "rate limited"
    yield dict(prior_cooldown=True), "on cooldown"
    yield dict(date_age=-5.25), STALE
    yield dict(date_age=ttl+.25), STALE
    yield dict(no_date=True), "unavailable"
    yield dict(headers={"date":"bad"}), "unavailable"
    yield dict(headers={"content-length":str(LIMIT+1)}), STALE
    yield dict(body=BODY.ljust(LIMIT)), OK
    yield dict(body=BODY.ljust(LIMIT+1),date_age=ttl,elapsed=1), "oversized response"
    yield dict(interrupted=True,date_age=ttl,elapsed=1), "unavailable"
    yield dict(body=b'{"v":1,"v":2}'), "unavailable"
    yield dict(body=b"[]"), "invalid response"


def check():
    old, before_tree, _ = isolate(BEFORE)
    new, after_tree, digest = isolate(AFTER)
    assert before_tree == after_tree, "out-of-scope change outside _request"
    counts = Counter()
    for endpoint, ttl in profiles():
        for name, args, accepted in timings(ttl):
            previous = observe(old,endpoint,ttl,**args)
            current = observe(new,endpoint,ttl,**args)
            assert previous[:3] == (OK,True,None), (endpoint,name,args,previous)
            assert current[:3] == (OK if accepted else STALE,True,None), (endpoint,name,args,current)
            assert current[3] == [10*NS,10*NS + args.get("elapsed",0) + args.get("tail",0)]
            counts["preserved_fresh" if accepted else "rollback_held" if name=="rollback" else "expired_held"] += 1
        for args, expected in preserved(ttl):
            previous = observe(old,endpoint,ttl,**args)
            current = observe(new,endpoint,ttl,**args)
            assert previous[:3] == current[:3] and current[0] == expected, (endpoint,expected,current)
            counts["compatibility" if expected == OK else "unchanged_errors"] += 1
    return dict(staged_sha256=PIN, candidate_sha256=digest, cases=sum(counts.values()),
                outcomes=dict(counts), supported_profiles=len(ENDPOINTS), recovered_holds=0,
                network_calls=0, approval_granted=False,
                limit="Transport freshness through EOF only. Provider data age remains unknown.")


if __name__ == "__main__":
    print(json.dumps(check(),sort_keys=True))
