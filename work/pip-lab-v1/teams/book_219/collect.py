"""Manual PIP-219 public observation. No scheduler. All analysis is offline in report.py."""
import argparse
from datetime import UTC
from email.utils import parsedate_to_datetime
import http.client
from pathlib import Path
import re
import ssl
import sys
import time

sys.path.append(str(Path(__file__).resolve().parent))
from records import (ASSETS, CAPTURES, CLOCKS, GAP, HOST, LIMIT, MARGIN, SLOTS, WINDOW,
                     check, data_from, exclusion, inspect, instant, now, request_path,
                     save, sha, verify_freeze)


class Halt(Exception):
    """Only fixed categories may be saved."""


def require(condition, reason):
    if not condition:
        raise Halt(reason)


def validate_headers(response):
    status = response.status
    if status in (401, 407):
        raise Halt("authentication")
    if status in (403, 451):
        raise Halt("access")
    if status == 402:
        raise Halt("payment")
    if status == 429:
        raise Halt("quota")
    if 300 <= status < 400:
        raise Halt("redirect")
    require(status == 200 and response.version in (10, 11), "http_status")
    headers = response.headers
    require(not headers.defects, "http_headers")

    def one(name, default=None):
        values = headers.get_all(name) or []
        require(len(values) <= 1, "http_headers")
        return values[0].strip() if values else default

    require("Location" not in headers and "Refresh" not in headers, "redirect")
    require("WWW-Authenticate" not in headers and "Proxy-Authenticate" not in headers,
            "authentication")
    require(not any(h.lower() in {"cf-mitigated", "x-captcha", "x-amzn-waf-action"}
                    or "challenge" in h.lower() for h in headers), "challenge")
    require("Retry-After" not in headers, "quota")
    for key in headers:
        if "ratelimit-remaining" in key.lower() or "rate-limit-remaining" in key.lower():
            v = one(key)
            require(re.fullmatch(r"[0-9]{1,12}", v) and int(v) > 2, "quota")
    require(one("Content-Type", "").split(";")[0].strip().lower() == "application/json"
            and one("Content-Encoding", "identity").lower() == "identity", "media")
    encoding = one("Transfer-Encoding", "").lower()
    size = one("Content-Length")
    require(encoding in ("", "chunked") and not (encoding and size is not None), "http_headers")
    if size is not None:
        require(re.fullmatch(r"[0-9]{1,8}", size) and 0 < int(size) <= LIMIT, "body_length")
    date = one("Date")
    age = one("Age")
    require(date and (age is None or re.fullmatch(r"[0-9]{1,12}", age)), "http_headers")
    try:
        stamp = parsedate_to_datetime(date)
        require(stamp.tzinfo == UTC, "http_headers")
    except (TypeError, ValueError, OverflowError):
        raise Halt("http_headers") from None
    return stamp.isoformat(), None if age is None else int(age), None if size is None else int(size)


def read_public(record, rule):
    """One direct TLS connection and at most one HTTP request. No URL or proxy input."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_default_certs(ssl.Purpose.SERVER_AUTH)
    require(context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED, "tls")
    conn = http.client.HTTPSConnection(HOST, 443, timeout=6, context=context)
    try:
        conn.connect()
        conn.auto_open = False
        sent = now()
        require(CLOCKS[record["slot"]] <= instant(record["start"]) <= sent <
                CLOCKS[record["slot"]] + WINDOW, "deadline")
        require(not (CAPTURES / "VenueBlocked.json").exists(), "access")
        record["sent"] = sent.isoformat()
        conn.request("GET", request_path(record["asset"]), headers={
            "Accept": "application/json", "Accept-Encoding": "identity",
            "Connection": "close", "User-Agent": "Pip-Public-Depth/1.0"})
        with conn.getresponse() as response:
            record["status"] = response.status
            date, age, size = validate_headers(response)
            body = response.read(LIMIT + 1)
            require(0 < len(body) <= LIMIT and (size is None or len(body) == size), "body_length")
    finally:
        conn.close()
    try:
        data = data_from(body)
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise Halt("invalid_payload") from None
    record.update(end=now().isoformat(), http_date=date, age=age, raw=body.decode("ascii"),
                  data=data, sha256=sha(body), bytes=len(body))
    require(instant(record["end"]) >= sent, "clock_order")
    record["reason"] = exclusion(record, rule)
    record["state"] = "excluded" if record["reason"] else "valid"


def capture(slot, public_clear):
    check(slot in SLOTS and public_clear is True, "manual public clearance required")
    start = CLOCKS[slot]
    close = start + WINDOW
    check(start <= now() < close, "outside this five-minute UTC window")
    freeze, terms = verify_freeze()
    inventory, _ = inspect(terms, freeze, now(), CAPTURES)
    check(not inventory["halt"] and inventory["clocks"][slot] == "open",
          "past stop, interrupted or previously claimed window")
    check(inventory["request_attempts"] <= 35, "study request cap")
    claim = now()
    check(start <= claim < close, "window closed")
    CAPTURES.mkdir(exist_ok=True)
    folder = CAPTURES / slot
    folder.mkdir(exist_ok=False)
    begin = save(folder / "Begin.json", dict(slot=slot, utc=claim.isoformat(),
                 previous=inventory["head"], freeze=freeze, public_clear=True))
    files = {}
    status = "complete"
    last_end = None
    last_ns = None
    for asset in ASSETS:
        if last_end is not None:
            # Only the requested gap between consecutive observations. No waiting for windows.
            time.sleep(1.55)
        clock = now()
        if clock > close - MARGIN:
            status = "window_closed"
            break
        gap_ns = time.monotonic_ns() - last_ns if last_ns is not None else None
        check(clock >= claim and (last_end is None or
              (clock >= last_end + GAP and gap_ns >= 1_500_000_000)), "clock order or spacing")
        check(not (CAPTURES / "VenueBlocked.json").exists(), "venue blocked")
        request = dict(slot=slot, asset=asset, host=HOST, path=request_path(asset), method="GET",
                       status=None, start=clock.isoformat(), sent=None, gap_ns=gap_ns)
        reason = None
        try:
            read_public(request, terms[asset])
        except Halt as failure:
            reason = failure.args[0]
        except ssl.SSLError:
            reason = "tls"
        except (OSError, http.client.HTTPException):
            reason = "transport"
        except KeyboardInterrupt:
            reason = "interrupted"
        except Exception:
            reason = "unexpected_error"
        if reason is not None:
            status = "stopped"
            request = {k: request[k] for k in ("slot", "asset", "host", "path", "method",
                       "status", "start", "sent", "gap_ns")}
            request.update(state="stopped", reason=reason, end=now().isoformat())
        last_ns = time.monotonic_ns()
        last_end = instant(request["end"])
        files[asset] = save(folder / (asset + ".json"), request)
        print(slot, asset, request["state"], request["reason"] or "ok", flush=True)
        if status == "stopped":
            break
    seal = save(folder / "End.json", dict(slot=slot, utc=now().isoformat(), status=status,
                begin=begin, files=files))
    verified, _ = inspect(terms, freeze, now(), CAPTURES)
    check(verified["head"] == seal, "post-capture check failed")
    print("Clock", status, "recorded attempts", verified["request_attempts"],
          "valid books", verified["valid"], "head", seal)
    return 2 if status == "stopped" else 0


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False,
        description="One manual PIP-219 window on 29 Dec 2026 UTC.")
    parser.add_argument("slot", choices=SLOTS)
    parser.add_argument("--public-clear", action="store_true", required=True,
                        help="Operator checked that public access was not previously denied.")
    options = parser.parse_args()
    try:
        return capture(options.slot, options.public_clear)
    except (ValueError, OSError, TypeError, KeyError, RuntimeError, KeyboardInterrupt):
        print("No further requests. Check the UTC window, seals and stop evidence offline.",
              file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
