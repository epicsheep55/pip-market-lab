"""TWSE dataset 11549. Explicit collect only. Import and project are offline."""
from __future__ import annotations

from collections import Counter
import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import io
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
cap = runpy.run_path(str(HERE / "capture.py"))
classify = runpy.run_path(str(HERE / "stop_gap/codebook.py"))["classify"]
URL = "https://www.twse.com.tw/exchangeReport/STOCK_DAY_ALL?response=open_data"
META = "https://data.gov.tw/en/datasets/11549"
FAQ = "https://data.gov.tw/dataset/11549"
LICENSE = "https://data.gov.tw/en/license"
TPE = timezone(timedelta(hours=8))
HEADER = "日期,證券代號,證券名稱,成交股數,成交金額,開盤價,最高價,最低價,收盤價,漲跌價差,成交筆數".split(",")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def fixed(raw):
    if not re.fullmatch(r"(?:0|[1-9][0-9]{0,12})(?:\.[0-9]{1,8})?", raw):
        raise ValueError("decimal")
    value = Decimal(raw)
    if value <= 0:
        raise ValueError("positive price required")
    return value


def project(raw, retrieved_utc):
    """Keep reported units intact. Do not construct a price, prior close or share count."""
    if len(raw) > 2_000_000:
        raise ValueError("size limit")
    instant = datetime.fromisoformat(retrieved_utc)
    if instant.tzinfo is None or instant.utcoffset() != timedelta():
        raise ValueError("UTC required")
    latest = instant.astimezone(TPE).date()
    rdr = csv.reader(io.StringIO(raw.decode('utf-8-sig'), newline=""), strict=True)
    if next(rdr, None) != HEADER:
        raise ValueError('wrong schema')
    rows, seen, day = [], set(), None
    for cells in rdr:
        if len(cells) != len(HEADER):
            raise ValueError("column count")
        roc, sym, name, shares, _, _, hi, lo, closing, _, _ = cells
        if not re.fullmatch(r"[0-9]{7}", roc):
            raise ValueError("ROC day")
        d = date(int(roc[:3]) + 1911, int(roc[3:5]), int(roc[5:]))
        if d < date(2017, 5, 1) or d > latest or (day and d != day):
            raise ValueError("out of scope or mixed date")
        day = d
        if not re.fullmatch(r"[A-Z0-9]{4,6}", sym) or sym in seen:
            raise ValueError("missing or duplicate code")
        if not name.strip() or len(name) > 160 or any(ord(c) < 32 for c in name):
            raise ValueError("name")
        seen.add(sym)
        if shares and not re.fullmatch(r"(?:0|[1-9][0-9]{0,17})", shares):
            raise ValueError("share count")
        if closing and not (fixed(lo) <= fixed(closing) <= fixed(hi)):
            raise ValueError("outside trading range")
        kind, ccy = classify(sym)
        price = closing if closing and ccy else None
        rows.append(dict(source="twse", country="TW", venue="XTAI", symbol=sym,
                         name=name, kind=kind, isin=None, issuer_id=None, sector=None,
                         asof=d.isoformat(), currency=ccy, price=price,
                         price_kind="close" if price else "none",
                         prior=None, prior_asof=None, volume=int(shares) if shares else None,
                         close_reported=closing or None))
    if not rows:
        raise ValueError("no records")
    return rows


def encode(rows):
    return b"".join((json.dumps(r, sort_keys=True, ensure_ascii=False,
                                 allow_nan=False, separators=(",", ":")) + "\n").encode("utf-8")
                    for r in rows)


def describe(rawdir):
    req = json.loads((rawdir / "request.json").read_text(encoding="utf-8"))
    if req['source_url'] != URL:
        raise ValueError('wrong source')
    t = req["retrieved_utc"]
    local_day = datetime.fromisoformat(t).astimezone(TPE).date()
    rows, error, sha = [], None, {}
    if req['status'] == 'captured' and req['http_status'] == 200:
        body = (rawdir/'bulk.bin').read_bytes()
        if digest(body) != req["sha256"] or len(body) != req['bytes']:
            raise ValueError('raw receipt mismatch')
        sha["bulk.bin"] = digest(body)
        try:
            rows = project(body, t)
        except (ValueError, csv.Error) as exc:
            error = "rejected_payload_" + type(exc).__name__
    else:
        error = "download_unavailable"
    sha["rows.jsonl"] = digest(encode(rows))
    asof = rows[0]["asof"] if rows else None
    counts = dict(kinds=dict(Counter(r['kind'] for r in rows)),
                  closes_by_kind=dict(Counter(r['kind'] for r in rows if r["price"])),
                  reported_closes=sum(bool(r["close_reported"]) for r in rows),
                  supported_closes=sum(bool(r["price"]) for r in rows),
                  unknown_currency=sum(r["currency"] is None for r in rows),
                  missing_volume=sum(r["volume"] is None for r in rows))
    source = dict(
        source="twse", sources=[URL, META, FAQ], retrieved_utc=t, asof=asof,
        status=("unavailable" if not rows else "partial" if
                counts['supported_closes'] != len(rows) or counts['missing_volume'] else "ok"),
        rows=len(rows), counts=counts, age_calendar_days_taipei=(
            (local_day - date.fromisoformat(asof)).days if asof else None),
        scope="Taiwan Stock Exchange daily security file only, mixed instruments, TW XTAI.",
        limitations=[
            "One daily observation. Issuer domicile, ISIN, previous close and previous day are unverified.",
            "TWD is inferred for documented TWSE classes. Null currency suppresses price, including foreign ETF codes without confirmed units.",
            "close_reported is unverified in unknown currency. Never use it as price when price is null.",
            "Reported shares or units may exist even where a closing price is absent. A missing volume remains null.",
            "No Taiwan OTC market. This source supplies no US or Israeli exchange data."],
        units="TWD major units per listed share or unit where established. Volume is the reported traded share or unit count, never turnover or trade count.",
        hashes=sha,
        terms=(f"Securities and Futures Bureau, Financial Supervisory Commission, Executive Yuan, R.O.C. "
               f"({(asof or t)[:4]}). After-hours information Stock daily transaction information "
               f"(Taiwan Stock Exchange), dataset 11549, daily version {asof or 'unavailable'}. "
               f"The Open Data is available for use subject to the terms and attribution obligations of the "
               f"Open Government Data License, version 1.0. {LICENSE}"),
        license_url=LICENSE, market_timezone="Asia/Taipei", error=error)
    return rows, source


def publish(destination, rawdir):
    rows, info = describe(rawdir)
    info["capture_directory"] = rawdir.relative_to(destination).as_posix()
    with (destination/"rows.jsonl").open("xb") as f:
        f.write(encode(rows))
    cap["write_json"](destination / "source.json", info)
    return info


def collect(destination: Path):
    """One explicit public read. No retries, fallback requests, or FI replays."""
    if not isinstance(destination, Path) or not destination.is_dir() or any(destination.iterdir()):
        raise ValueError("caller must supply empty Path directory")
    rawdir = destination / "twse"
    rawdir.mkdir()
    pwsh = shutil.which("pwsh") if os.name == "nt" else None
    if pwsh:
        try:
            subprocess.run([pwsh, "-NoProfile", "-NonInteractive", "-File",
                            str(HERE / 'native.ps1'), '-Destination', str(rawdir.resolve())],
                           check=True, timeout=26, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
        except (subprocess.SubprocessError, OSError):
            if not (rawdir/'request.json').exists():
                cap["write_json"](rawdir/'request.json', dict(
                    source_url=URL, status='unavailable', error="transport_failure",
                    retrieved_utc=cap["utc"]()))
    else:
        cap["fetch"](rawdir, 'www.twse.com.tw', URL)
    return publish(destination, rawdir)
