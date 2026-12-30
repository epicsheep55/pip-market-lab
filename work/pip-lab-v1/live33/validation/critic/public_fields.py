"""PIP-467 output challenge with only pinned functions and synthetic records."""
from __future__ import annotations

import json
import runpy
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
BRIDGE = runpy.run_path(str(HERE / "check_bridge.py"))
MATRIX = runpy.run_path(str(HERE.parent / "matrix.py"))
NOW = MATRIX["NOW"]
MARK = "SYNTHETIC_PIP467_DO_NOT_PUBLISH"
DETAIL = MARK + '\n"\\' + " · Ω " + ("x" * 4096)
FLAGS = {"guardian_fresh", "supervisor_fresh", "connected", "recent_market_batch",
         "healthy", "jupiter_recent_prices", "jupiter_recent_quotes"}
COUNTERS = {"guardian_restarts", "scanner_restarts", "worker_restarts",
            "review_count", "veto_count", "approval_count"}
WORKERS = {"workers_online", "workers_with_recent_ballots"}
FIELDS = FLAGS | COUNTERS | WORKERS | {"checked_at", "last_scan_utc_epoch",
                                      "without_recent_ballot", "mode", "meaning", "gmgn"}
GATEWAY = {"off", "ready", "query key needed", "invalid query key", "invalid minute cap",
           "sampled", "partial", "rate limited", "local minute cap", "timeout",
           "provider unavailable", "access denied", "missing creator", "unconfirmed"}


def require(ok, code):
    if not ok:
        raise ValueError(code)


def encoded(data):
    value = json.dumps(data, allow_nan=False, ensure_ascii=True, separators=(",", ":"))
    require(MARK not in value, "raw-text")
    return value


def allowlist(data, additional=None):
    additional = additional or {}
    require(type(data) is dict and set(data) == FIELDS | set(additional), "schema")
    require(not (set(additional) & FIELDS), "overlapping-rules")
    require(all(type(data[k]) is bool for k in FLAGS), "flags")
    require(all(type(data[k]) is int and 0 <= data[k] < 2**63 for k in COUNTERS), "counter")
    require(all(type(data[k]) is int and 0 <= data[k] <= 12 for k in WORKERS), "workers")
    require(type(data["checked_at"]) is int and data["checked_at"] == NOW, "check-time")
    stamp = data["last_scan_utc_epoch"]
    require(stamp is None or (type(stamp) is int and NOW - 420 <= stamp <= NOW + 2), "scan-time")
    absent = data["without_recent_ballot"]
    require(type(absent) is list and len(absent) <= 12 and
            all(item in MATRIX["ROLES"] for item in absent) and len(set(absent)) == len(absent),
            "anonymous-roles")
    require(data["gmgn"] in GATEWAY, "provider-class")
    require(data["mode"] in {"watch-only", "check local wallet window"}, "mode")
    require(data["meaning"] == "Scanner health only. No wallet readiness or trading authority.", "meaning")
    for key, test in additional.items():
        require(test(data[key]), "additional-field")
    # Fixture budget only. No production limit is inferred.
    require(len(encoded(data)) <= 2048, "payload-budget")


def serialize(health_reader):
    """Exercise the archived bridge dispatch, including JSON encoding of the payload."""
    state = object()

    def read(obj):
        require(obj is state, "unexpected-state")
        return health_reader()

    env = dict(STATE=state, health=read, json=json, SUPPORTED=("offline",), NOTES=("pip_health",),
               Unavailable=BRIDGE["Unavailable"], asyncio=SimpleNamespace(timeout=BRIDGE["Immediate"]))
    exec(BRIDGE["load_fragment"](), env)
    bridge = env["Bridge"](object())
    finish = BRIDGE["finish"]
    finish(bridge.reply({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                         "params": {"protocolVersion": "offline"}}))
    finish(bridge.reply({"jsonrpc": "2.0", "method": "notifications/initialized"}))
    response = finish(bridge.reply({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                    "params": {"name": "pip_health", "arguments": {}}}))
    require(set(response) == {"result", "jsonrpc", "id"} and response["jsonrpc"] == "2.0" and
            response["id"] == 2, "envelope")
    block = response["result"]
    require(set(block) == {"isError", "content"} and block["isError"] is False and
            len(block["content"]) == 1, "call-failed")
    part = block["content"][0]
    require(set(part) == {"type", "text"} and part["type"] == "text", "content")
    return response, json.loads(part["text"])


def sample(covered=False):
    scan = MATRIX["scan"](covered, "exit quote timed out")
    monitor = dict(cycle=8, at=NOW-1, skipped=0, requested=1, failed=int(not covered),
                   complete=int(covered), fresh_until=NOW+10 if covered else 0)
    return MATRIX["status"]([scan], quote_monitor=monitor)


def challenges():
    for accepted in (False, True):
        record = sample(accepted)
        record["quote_monitor"][MARK] = {"nested": [{"text": DETAIL}]}
        yield ("complete_nested" if accepted else "failed_nested"), record
    for key in ("cycle", "at", "skipped", "requested", "failed", "complete", "fresh_until"):
        record = sample()
        record["quote_monitor"][key] = {"text": DETAIL, MARK: [DETAIL]}
        yield "invalid_" + key, record
    record = sample()
    record["quote_monitor"].update(requested=2**80, failed=2**80)
    record["totals"] = {"scans": 2**80, "vetoes": True, "approved": DETAIL}
    yield "unbounded_counts", record
    record = sample()
    record["sources"] = {"Jupiter": DETAIL, "GMGN": DETAIL, "Entry/exit": DETAIL, MARK: {"raw": DETAIL}}
    yield "raw_provider", record
    record = sample()
    record["sources"] = {"Jupiter": "no two-way quote · " + DETAIL, "GMGN": "timeout / " + DETAIL}
    yield "negative_label", record
    record = sample()
    record["sources"] = {"Jupiter": {"error": "no USD marks · " + DETAIL}, "GMGN": {"raw": DETAIL}}
    yield "nested_provider", record
    record = sample()
    record["scans"][0].update(quote_status="entry rejected " + DETAIL, detail={MARK: DETAIL})
    yield "raw_refusal", record
    record = sample()
    record["scans"][0].update(quote_status={"text": DETAIL}, extra=[{MARK: DETAIL}])
    yield "nested_refusal", record
    record = sample()
    record["scans"][0].update(quote_status="Quote skipped " + DETAIL)
    record["quote_monitor"].update(skipped=1, requested=0, failed=0, nested={MARK: DETAIL})
    record["sources"].update(GMGN="partial · " + DETAIL)
    yield "skipped_diagnostics", record
    record = sample(True)
    record.update(raw={MARK: [DETAIL]}, sources={"GMGN": "sampled · " + DETAIL,
                  "Jupiter": DETAIL, "Entry/exit": "1/1 complete · " + DETAIL})
    record["workers"][MARK] = {"text": DETAIL}
    record["quote_monitor"].update(nested={MARK: [DETAIL]}, raw=DETAIL)
    record["scans"][0].update(raw=[{MARK: DETAIL}])
    yield "combined", record


def evaluate(env, additional=None):
    rows = []
    for name, record in challenges():
        def produce():
            return MATRIX["report"](env, record)

        direct = produce()
        wire, decoded = serialize(produce)
        allowlist(direct, additional)
        allowlist(decoded, additional)
        require(encoded(direct) == encoded(decoded), "different-reply")
        size = len(encoded(wire))
        require(size <= 3072, "wire-budget")
        rows.append(dict(name=name, payload_bytes=len(encoded(direct)), wire_bytes=size,
                         quotes=direct["jupiter_recent_quotes"], prices=direct["jupiter_recent_prices"],
                         provider=direct["gmgn"]))
    return rows


def control(env):
    # Deliberately bypass the health projection once using artificial output.
    # Confirm the bridge does not secretly strip an extra and the test detects it.
    legitimate = MATRIX["report"](env, sample())
    wire, tainted = serialize(lambda: dict(legitimate, unexpected=MARK))
    require(MARK in json.dumps(wire), "ineffective-control")
    failures = []
    for function, obj in ((allowlist, tainted), (encoded, wire)):
        try:
            function(obj)
        except ValueError as exc:
            failures.append(str(exc))
    require(failures == ["schema", "raw-text"], "missed-negative-control")


def verify():
    env = MATRIX["reader"]()
    rows = evaluate(env)
    control(env)
    require(rows == json.loads((HERE / "PublicBefore.json").read_text("utf-8")), "baseline-drift")
    return {"fixtures": len(rows), "allowed_health_fields": len(FIELDS),
            "max_payload_bytes": max(x["payload_bytes"] for x in rows),
            "max_wire_bytes": max(x["wire_bytes"] for x in rows), "negative_control_caught": True}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
