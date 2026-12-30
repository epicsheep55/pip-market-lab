"""PIP-299 independent, synthetic-only comparison. No operator invocation or saved visits."""
import sys
from pathlib import Path
from contextlib import nullcontext
from unittest.mock import patch
from types import SimpleNamespace
from collections import Counter
from email.message import Message
from email.utils import formatdate
from urllib.parse import parse_qs, urlsplit
import datetime
import json

assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert sys.version_info[:2] == (3, 12) and __debug__
def block(event, args):
    if event.startswith(("socket.", "subprocess.", "os.system")):
        raise AssertionError("offline")
    if event == "open" and isinstance(args[1], str) and set("wa+x") & set(args[1]):
        raise AssertionError("read only")
sys.addaudithook(block)
lab = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(lab / "format_check"))
import diagnostic as d
v, c = d.bind()
from test_contract import sample

def check_clock():
    utc = datetime.timezone.utc
    for hour in (2, 21):
        t = datetime.datetime(2026,12,29,hour,15,tzinfo=utc)
        for seconds, ok in ((-0.001,False),(0,True),(217.999,True),(218,False)):
            stamp = t + datetime.timedelta(seconds=seconds)
            class Clock(datetime.datetime):
                @classmethod
                def now(cls, tz):
                    assert tz == utc
                    return stamp
            mod = SimpleNamespace(datetime=Clock, timezone=datetime.timezone)
            with patch.object(d, "datetime", mod):
                try:
                    assert d.validate(f"{hour:02d}15") == hour
                    assert ok
                except ValueError:
                    assert not ok

def check_dependencies():
    pinned = d.pin
    for filename in ("read_window.py","Seal.json","prices.py","visit.py","contract.py",
                     "test_contract.py","ledger.py","Measures.md","Plan.md"):
        def changed(path):
            return "0"*64 if path.name == filename else pinned(path)
        with patch.object(d,"pin",changed):
            try:
                d.check_original()
            except ValueError as error:
                assert str(error) in ("operator","source")
            else:
                raise AssertionError(filename)
    print("rejected nine synthetic input digest changes")

class ArtificialStop(Exception): pass

class VisitClock:
    def __init__(self, index, faults, offset):
        self.ms = c.tick(index) + offset
        self.faults = faults
        self.actions = []
        self.n = 0
    def now(self):
        return self.ms
    def pause(self, seconds):
        self.ms += round(seconds * 1000)
    def connect(self, host, timeout):
        self.n += 1
        assert host == v.HOST and timeout == 4
        self.actions.append(("connection", host, timeout, self.ms))
        return Reply(self, self.faults.get(self.n, "OK"))

class Reply:
    def __init__(self, clock, mode):
        self.clock = clock
        self.mode = mode
        self.status = {"redirect": 302, "pay": 402, "quota": 429, "http": 503,
                       "simple_http": 503}.get(mode, 200)
        self.headers = Message()
        self.headers["Content-Type"] = "application/json"
        self.headers["Date"] = formatdate((clock.now() - (10000 if mode=="stale" else 0)) / 1000, usegmt=True)
        if mode == "encoding":
            self.headers["Content-Encoding"] = "test"
        if mode == "retry":
            self.headers["Retry-After"] = "42"
    def request(self, method, path, headers):
        assert method == "GET"
        self.clock.actions.append((method, path, tuple(headers.items())))
        # Only the synthetic transport needs the proposed quantity to build its answer.
        query = parse_qs(urlsplit(path).query)
        ids, _ = c.p.identity()
        rev = query["outputMint"][0] == ids["USDC"]
        mint = query["inputMint" if rev else "outputMint"][0]
        name = next(s for s, m in ids.items() if m == mint)
        self.body = sample(name, rev, name != "WSOL" and self.clock.n % 2 == 0)
        data = self.body["data"]
        data["inputAmount"] = data["actualInputAmount"] = query["amount"][0]
        if self.mode == "leg_missing":
            del data["routePlan"][-1]["feeRate"]
        if self.mode == "leg_added":
            data["routePlan"][-1]["new"] = 1
        if self.mode == "summary":
            del data["actualInputAmount"]
        if self.mode == "envelope":
            self.body["unexpected"] = 1
        if self.mode == "units":
            data["outputAmount"] = "bad"
        if self.mode == "denied":
            self.body = {"success": False, "error": "forbidden"}
    def getresponse(self):
        if self.mode == "transport":
            raise OSError()
        if self.mode == "interrupt":
            raise ArtificialStop()
        return self
    def getheader(self, key):
        return self.headers.get(key)
    def read(self, count):
        self.clock.actions.append(("read", count))
        assert count == c.MAXLEN + 1
        self.clock.ms += {"overrun":10000, "slow":46000}.get(self.mode,50)
        if self.mode in ("json", "overrun"):
            return b"{"
        if self.mode == "duplicate":
            return b'{"x":1,"x":2}'
        if self.mode == "object":
            return b"[]"
        if self.mode == "simple_http":
            return b'{"message":"server fault"}'
        if self.mode == "long":
            return b"0" * count
        return json.dumps(self.body).encode("ascii")[:count]
    def close(self):
        self.clock.actions.append(("close",))

def simulate(i, prior, faults, offset, monitored):
    clock = VisitClock(i, faults, offset)
    completed = None
    with patch.object(v.http.client, "HTTPSConnection", clock.connect), patch.object(v, "now", clock.now):
        try:
            with (d.record_lines(v,c) if monitored else nullcontext([])) as trace:
                completed = v.visit(i, prior, "c"*64, v.request, clock.now, clock.pause)
        except ArtificialStop:
            assert "interrupt" in faults.values()
    assert sys.monitoring.get_tool(3) is None
    assert clock.n <= 28 and clock.n == sum(a[0]=="GET" for a in clock.actions)
    assert clock.n == sum(a[0]=="close" for a in clock.actions)
    assert len(trace) == clock.n * monitored
    return completed, clock.actions, trace, clock.n

def compare(i, prior, faults, offset=2000):
    plain, sent, _, n = simulate(i, prior, faults, offset, False)
    watched, seen, trace, m = simulate(i, prior, faults, offset, True)
    assert n == m and sent == seen and c.p.encode(plain) == c.p.encode(watched)
    if watched is None:
        return None, n, None
    v.validate(watched,prior,i)
    # Mimic the original sorted JSON. Insertion order no longer indicates send order.
    saved = json.loads(c.p.encode(watched))
    summary = d.extract(saved,trace)
    assert set(summary) == {"available","format_count","stages"} and summary["available"]
    assert summary["format_count"] == sum(x["status"]=="shape" for x in watched["quotes"].values())
    if n:
        assert not d.extract(saved,trace[1:])["available"]
    return watched,n,summary

def main():
    before = d.fingerprint()
    check_clock()
    check_dependencies()
    prior = []
    count = 0
    for i in range(22):
        record,n,summary = compare(i,prior,{})
        assert all(x["status"]=="ok" for x in record["quotes"].values())
        assert summary["stages"] == {}
        prior.append(record)
        count += n
    assert count == 580
    print("clean synthetic visits",len(prior),"matched requests per arm",count)
    faults = dict(enumerate(("encoding","long","json","duplicate","object","envelope",
                            "summary","leg_missing","leg_added","transport","units","http","stale"),1))
    record,n,result = compare(4,prior[:4],faults)
    # First challenge. A valid-shaped synthetic body on status 503 contains
    # feeRate, matching the original conservative 'rate' denial rule.
    assert n == 12 and record["halted"] and c.halted("feeRate")
    print("503 with synthetic quote fields stopped both arms at 12")
    # Second challenge. A simple 503 response exercises non-denial handling.
    record,n,result = compare(4,prior[:4],{**faults,12:"simple_http"})
    assert n == 28 and not record["halted"]
    assert result["stages"] == dict(encoding=1,body_size=1,json=2,object=1,envelope=1,
                                    summary_fields=1,leg_fields=2)
    print("mixed",n,"attempts",result)
    for stop in ("denied","quota","retry","redirect","pay"):
        record,n,result = compare(4,prior[:4],{2:"leg_missing",3:stop})
        assert n == 3 and record["halted"] and result["stages"] == {"leg_fields":1}
    print("denials",5,"each stopped after 3 attempts")
    record,n,result = compare(4,prior[:4],{2:"interrupt"})
    assert record is None and n == 2 and result is None
    record,n,result = compare(4,prior[:4],{1:"overrun"},230999)
    assert n == 1 and result["stages"] == {}
    assert Counter(q["status"] for q in record["quotes"].values())["timeout"] == 1
    record,n,result = compare(2,[None,None],{1:"object"})
    assert n == 10 and result["stages"] == {"object":1} and record["selection"] is None
    record,n,result = compare(2,[None,None],{2:"slow",4:"summary"})
    assert n == 11 and result["stages"] == {"summary_fields":1}
    states = Counter(q["status"] for q in record["quotes"].values())
    assert states["clock"] == states["bad_lag"] == states["shape"] == 1
    print("interruption, timeout, missing-lot and off-time scenarios matched")
    assert d.fingerprint() == before
    print(json.dumps(before,indent=2))

if __name__ == "__main__":
    main()
