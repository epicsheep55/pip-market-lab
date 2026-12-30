"""PIP-465. Pinned scheduler branches, fictional responses and two local clocks only."""
from email.utils import formatdate, parsedate_to_datetime
from hashlib import sha256
import json
import math
from pathlib import Path
from textwrap import indent
from types import SimpleNamespace


PIN = "4cf3d5caee59d46ef5dc601e5c6475b224d0333824f89e13e2c4d4c66d29832d"
HOST = "api.jup.ag"
UTC_ORIGIN = 1_800_000_000


class Unavailable(Exception):
    pass


def require(test, explanation):
    if not test:
        raise ValueError(explanation)


def reserved_until(state, host, response, now, wall, *, metadata=False):
    """Proposed policy. Store only a monotonic deadline. Never schedule a retry."""
    status = response.status_code
    if status not in (401, 403, 418, 429, 451):
        return
    if status in (401, 403, 451):
        pause = 600
    else:
        value = response.headers.get("retry-after", "")
        fallback = 86_400 if status == 418 else 60
        try:
            if value.isdecimal():
                seconds = int(value)
            else:
                stamp = parsedate_to_datetime(value)
                seconds = stamp.timestamp() - wall
                if stamp.tzinfo is None:
                    # Never let an ambiguous timestamp reduce the existing fallback or
                    # the delay the old parser would have applied on this host.
                    seconds = max(fallback, seconds)
        except (TypeError, ValueError, OverflowError, OSError):
            seconds = fallback
        if status == 418:
            # Use the existing metadata default even with a shorter hint.
            pause = max(86_400, min(seconds, 10**16))
        else:
            pause = min(86_400, max(10, seconds))
        if metadata:
            # Preserve any larger pause already established by the feed reader.
            pause = max(pause, 60 if status == 429 else 600)
    state[host] = max(state.get(host, 0), now + pause)


class Fixture:
    """Only a verified local extract is compiled. No scanner or network module is imported."""
    def __init__(self, fixed):
        raw = Path(__file__).with_name("Original.json").read_bytes()
        require(sha256(raw).hexdigest() == PIN, "Baseline projection changed")
        pieces = {k: v["source"] for k, v in json.loads(raw).items()}
        self.fixed = fixed
        self.tick = 100
        self.slot = {}
        self.client = object()
        self.cooldown = {}
        self.calls = 0
        self.host = SimpleNamespace(host=HOST)
        pace = SimpleNamespace(lock=SimpleNamespace(locked=lambda: False), due=0)
        ns = dict(_COOL={self.client: self.slot}, _PACING={}, _Pace=lambda: pace,
                  math=math, Unavailable=Unavailable, parsedate_to_datetime=parsedate_to_datetime,
                  time=SimpleNamespace(monotonic=lambda: self.tick, time=lambda: UTC_ORIGIN + self.tick))
        exec(pieces["number"], ns)
        for name, args in (("direct", "r, state, parsed"), ("fetch", "self, response, host"),
                           ("metadata", "status, shared, host"), ("merge", "self"),
                           ("gate", "client, parsed"), ("metadata_gate", "client, host")):
            body = indent(pieces[name], "    ")
            exec(f"def {name}({args}):\n{body}\n", ns)
        self.orig = ns

    def gate(self, metadata=False):
        if metadata:
            result = self.orig["metadata_gate"](self.client, HOST)
            return result[-1] if result else "available"
        try:
            self.orig["gate"](self.client, self.host)
        except Unavailable as err:
            return str(err)
        return "available"

    def complete(self, status, hint=None, *, metadata=False):
        # A completion may have been sent before a concurrent response set a pause.
        self.calls += 1
        response = SimpleNamespace(status_code=status, headers={} if hint is None else {"retry-after": hint})
        if metadata:
            self.orig["fetch"](self, response, HOST)
            label = f"HTTP {status}"
            self.orig["metadata"](label, self.slot, HOST)
            self.orig["merge"](self)
            if self.fixed:
                reserved_until(self.slot, HOST, response, self.tick, UTC_ORIGIN + self.tick, metadata=True)
            return label
        if self.fixed:
            reserved_until(self.slot, HOST, response, self.tick, UTC_ORIGIN + self.tick)
            return "rate limited" if status == 429 else (f"HTTP {status}" if status != 200 else "OK")
        try:
            self.orig["direct"](response, self.slot, self.host)
        except Unavailable as err:
            return str(err)
        return "OK"

    def boundary(self, expected):
        require(self.slot.get(HOST, 0) == expected, ("deadline", self.slot, expected))
        sent = self.calls
        self.tick = expected - 0.001
        require((self.gate(), self.gate(True)) == ("on cooldown", "busy"), "early release")
        self.tick = expected
        require((self.gate(), self.gate(True)) == ("available", "available"), "late release")
        require(self.calls == sent, "preflight must not dispatch")


def check():
    future = formatdate(UTC_ORIGIN + 100 + 180, usegmt=True)
    # Each row lists original/proposed waits after the same refusal.
    cases = [
        (False, 418, None, 0, 86400), (True, 418, None, 86400, 86400),
        (False, 418, "120", 0, 86400), (True, 418, "120", 600, 86400),
        (False, 429, "75", 75, 75), (False, 429, future, 180, 180),
        (False, 429, "invalid", 60, 60), (False, 429, None, 60, 60),
        (False, 429, "0", 10, 10), (False, 429, "1.25", 60, 60),
        (False, 429, "999999", 86400, 86400), (True, 429, "90", 90, 90),
        (True, 429, "12", 60, 60), (True, 429, "invalid", 60, 60),
        (True, 429, future, 60, 180), (True, 429, "999999", 999999, 999999),
        (False, 400, None, 0, 0), (False, 503, None, 0, 0), (False, 200, None, 0, 0),
    ] + [(meta, status, None, 600, 600) for meta in (False, True) for status in (401, 403, 451)]
    boundaries = 0
    for metadata, status, hint, old, proposed in cases:
        require(old <= proposed, "shortened pause")
        labels = []
        for fixed, pause in ((False, old), (True, proposed)):
            f = Fixture(fixed)
            require(f.gate(metadata) == "available", "initial gate")
            labels.append(f.complete(status, hint, metadata=metadata))
            if pause:
                f.boundary(100 + pause)
                boundaries += 1
            else:
                require(not f.slot and f.gate() == "available", "unexpected pause")
            require(f.calls == 1, "unexpected retry")
        require(labels[0] == labels[1], ("refusal changed", labels))
    races = {}
    for status, hint, old in ((429, "10", 112), (401, None, 702), (403, None, 702), (451, None, 702)):
        results = []
        for fixed in (False, True):
            f = Fixture(fixed)
            require(f.gate() == f.gate() == "available", "both requests dispatched before first event")
            f.tick = 101
            require(f.complete(429, "900") == "rate limited", "first refusal")
            f.tick = 102
            label = f.complete(status, hint)
            require(label == ("rate limited" if status == 429 else f"HTTP {status}"), "second refusal")
            expected = 1001 if fixed else old
            f.boundary(expected)
            boundaries += 1
            require(f.calls == 2, "unexpected third dispatch")
            results.append(expected)
        races[str(status)] = results
    return dict(original_418_seconds={"direct": 0, "metadata": 86400},
                proposed_418_seconds=86400, isolated_cases=len(cases),
                original_then_proposed_deadlines=races, boundary_checks=boundaries,
                metadata_429_http_date_seconds=[60, 180], changed_refusals=0, extra_retries=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
