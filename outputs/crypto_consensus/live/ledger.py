"""Durable, private receipts for the local mainnet journal.

Only Journal.reconcile supplies authenticated events. No key material, signed
payloads, wallet addresses or arbitrary token metadata are accepted for export.
The CSV is a point-in-time worksheet, not an account statement or tax return.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import sqlite3
import stat
import tempfile
import time
import uuid
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal, localcontext
from pathlib import Path

from live.tokens import PROGRAMS, TOKEN_PROGRAM, USDC

_DB = "receipts-v1.sqlite3"
_ARCHIVE = "trade-archive"
_MARKER = "trade-archive.created"
_ACTIONS = ("BUY", "TAKE_PROFIT_1", "TAKE_PROFIT_2", "HARD_STOP", "TRAILING_STOP")
_MAX_RAW = 2**64 - 1
_ERROR = "Invalid or conflicting receipt archive. Keep orders paused and reconcile."
# Do not export a symbol or other untrusted text. A token mint identifies the asset.
_IDENTIFIERS = (
    "network", "signature", "slot", "block_utc", "reserved_utc", "recorded_utc",
    "outcome", "requested_action", "halted_stop", "mint", "token_program", "usdc_mint",
)
_QUANTITIES = (
    "token_decimals", "token_delta_atomic", "token_delta", "usdc_delta_atomic", "usdc_delta",
    "sol_delta_lamports", "sol_delta", "fee_lamports", "fee_sol", "rent_debit_lamports",
    "rent_debit_sol",
)
_ESTIMATES = (
    "usd_per_usdc_mark", "usd_per_sol_mark", "gross_usd_estimate",
    "token_price_usd_estimate", "fee_usd_estimate", "book_exit_pnl_usd",
)
_FIELDS = _IDENTIFIERS + _QUANTITIES + _ESTIMATES
_WORKSHEET = ("ils_per_usd", "fx_source", "gross_ils", "fee_ils", "tax_cost_basis_ils")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
_NUM = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")
_UTC = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z")
# Local recovery can observe a later time or mark, or a provider may omit
# blockTime. Compare immutable reservation and chain facts on retries.
_CORE = tuple(k for k in _IDENTIFIERS if k not in ("recorded_utc", "block_utc")) + _QUANTITIES


def _require(condition):
    if not condition:
        raise ValueError(_ERROR)


def _id(value):
    _require(isinstance(value, str) and _ID.fullmatch(value))
    return value


def _integer(value, low=0, high=_MAX_RAW):
    _require(type(value) is int and low <= value <= high)
    return value


def _utc(stamp):
    _require(type(stamp) in (int, float) and 0 <= stamp < 10**11)
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _mark(value, *, signed=False):
    if value is None:
        return ""
    _require(type(value) in (int, float) and -1e50 <= value <= 1e50
             and (signed or value >= 1e-30))
    return format(Decimal(str(value)), "f")


def _fixed(raw, decimals):
    return format(Decimal(raw).scaleb(-decimals), "f")


def _row(owner, pending, receipt, snapshot):
    order = pending["intent"]
    signature = _id(pending["signature"])
    mint = _id(order["mint"])
    action = order["action"]
    ok = receipt["success"]
    _require(type(ok) is bool and action in _ACTIONS and mint != USDC and mint != owner)
    _require(receipt.get("owner", owner) == owner and receipt.get("signature", signature) == signature)
    slot = _integer(receipt["slot"], 1)
    fee = _integer(receipt["fee"], 1)
    native = _integer(receipt["lamports_delta"], -_MAX_RAW)
    rent = -native - fee
    decimals = _integer(pending["decimals"], 0, 18)
    halted_stop = pending.get("halted_stop", False)
    _require(type(halted_stop) is bool and (not halted_stop or action in _ACTIONS[-2:]))
    _require(slot >= _integer(pending["slot"], 1) and fee == _integer(pending["fee"], 1))
    delta = receipt["deltas"]
    _require(type(delta) is dict)
    changed = {m for m, qty in delta.items() if _integer(qty, -_MAX_RAW)}
    usdc, tokens = delta.get(USDC, 0), delta.get(mint, 0)
    programs = receipt.get("programs", {})
    program = pending.get("token_program", TOKEN_PROGRAM)
    _require(program in PROGRAMS and programs.get(USDC, TOKEN_PROGRAM) == TOKEN_PROGRAM
             and programs.get(mint, TOKEN_PROGRAM if ok else program) == program)
    if ok:
        source, dest = (usdc, tokens) if action == "BUY" else (tokens, usdc)
        _require(changed == {USDC, mint} and source == -_integer(order["raw"], 1)
                 and dest >= _integer(pending["minimum"], 1)
                 and _integer(receipt["decimals"][mint]) == decimals
                 and _integer(receipt["decimals"][USDC]) == 6
                 and rent == _integer(pending["rent"], -_MAX_RAW))
    else:
        _require(not changed and rent == 0)
    # Never copy the pending object, provider response or complete book.
    entry = next((r for r in reversed(snapshot.get("history", []))
                  if r.get("signature") == signature), {}) if ok else {}
    if entry:
        _require(entry["mint"] == mint and entry["action"] == action)
    booked_at = _utc(entry.get("at", time.time()))
    block_time = receipt.get("blockTime")
    block = _utc(_integer(block_time)) if block_time is not None else ""
    usd_usdc = _mark(entry.get("usdc_price", snapshot.get("usdc_price")))
    usd_sol = _mark(snapshot.get("sol_price"))
    gross = price = fee_usd = pnl = ""
    if ok and usd_usdc:
        amount = Decimal(abs(usdc)).scaleb(-6) * Decimal(usd_usdc)
        gross = format(amount, "f")
        with localcontext(prec=32):
            price = format(amount / Decimal(abs(tokens)).scaleb(-decimals), "f")
    if usd_sol:
        fee_usd = format(Decimal(fee).scaleb(-9) * Decimal(usd_sol), "f")
    if ok and action != "BUY":
        pnl = _mark(entry.get("pnl"), signed=True)
    return dict(
        network="solana-mainnet", signature=signature, slot=str(slot), block_utc=block,
        reserved_utc=_utc(pending["at"]), recorded_utc=booked_at,
        outcome="finalized" if ok else "failed", requested_action=action,
        halted_stop="yes" if halted_stop else "no", mint=mint, token_program=program, usdc_mint=USDC,
        token_decimals=str(decimals), token_delta_atomic=str(tokens), token_delta=_fixed(tokens, decimals),
        usdc_delta_atomic=str(usdc), usdc_delta=_fixed(usdc, 6),
        sol_delta_lamports=str(native), sol_delta=_fixed(native, 9),
        fee_lamports=str(fee), fee_sol=_fixed(fee, 9),
        rent_debit_lamports=str(rent), rent_debit_sol=_fixed(rent, 9),
        usd_per_usdc_mark=usd_usdc, usd_per_sol_mark=usd_sol, gross_usd_estimate=gross,
        token_price_usd_estimate=price, fee_usd_estimate=fee_usd, book_exit_pnl_usd=pnl,
    )


def _validate(row):
    _require(isinstance(row, dict) and row.keys() == set(_FIELDS))
    _require(row["network"] == "solana-mainnet" and row["usdc_mint"] == USDC
             and row["outcome"] in ("finalized", "failed")
             and row["requested_action"] in _ACTIONS and row["halted_stop"] in ("yes", "no"))
    _require(row["token_program"] in PROGRAMS)
    for field in ("signature", "mint"):
        _id(row[field])
    for field in ("reserved_utc", "recorded_utc", "block_utc"):
        value = row[field]
        _require(isinstance(value, str) and (field == "block_utc" and not value or _UTC.fullmatch(value)))
    # Only fixed-format decimal values can begin with a minus sign in the CSV.
    for field in ("slot", *_QUANTITIES, *_ESTIMATES):
        value = row[field]
        _require(isinstance(value, str) and len(value) <= 160
                 and (field in _ESTIMATES and not value or _NUM.fullmatch(value)))


def _hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _folder(root: Path, name: str, *, create=False):
    # Keep operational records out of source trees, downloads and scanner state.
    root = Path(root)
    project = Path(__file__).resolve().parents[1]
    workspace = project.parent.parent if project.parent.name == "outputs" else project
    _require(root.is_absolute() and not root.resolve().is_relative_to(workspace))
    folder = root / name
    for directory in (root, folder):
        _require(not directory.is_symlink() and not getattr(directory, "is_junction", lambda: False)())
        if create:
            directory.mkdir(mode=0o700, exist_ok=True)
        _require(not directory.exists() or directory.is_dir())
    _require(folder.resolve().parent == root.resolve())
    return folder


def _database(root: Path, *, create=False):
    folder = _folder(root, _ARCHIVE, create=create)
    path = folder / _DB
    marker = root / _MARKER
    _require(not marker.is_symlink())
    if marker.exists():
        # Never initialize over a previously established archive that disappeared.
        _require(marker.is_file() and path.is_file() and path.stat().st_size > 0)
    for suffix in ("", "-wal", "-shm", "-journal"):
        candidate = folder / (_DB + suffix)
        _require(not candidate.is_symlink() and not getattr(candidate, "is_junction", lambda: False)())
        if candidate.exists():
            info = candidate.stat()
            _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    return path


def _unpack(values):
    key, text, checksum = values
    _require(isinstance(text, str) and len(text) <= 8192 and _hash(text) == checksum)
    row = json.loads(text)
    _validate(row)
    _require(row["signature"] == key)
    return row


def archive_receipt(directory: Path, owner: str, pending: dict, receipt: dict, snapshot: dict) -> None:
    """Called under the wallet lock *before* clearing a pending reservation.

    A crash can occur after this commit and before the journal clears. The same
    signature and outcome are safe to retry. Conflicts must keep the order pending.
    """
    try:
        identity = _hash(_id(owner))
        with localcontext(prec=96):
            row = _row(owner, pending, receipt, snapshot)
        _validate(row)
        payload = json.dumps(row, separators=(",", ":"), sort_keys=True, allow_nan=False)
        path = _database(directory, create=True)
        if not path.exists():
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        with closing(sqlite3.connect(path, timeout=2)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA synchronous=FULL")
            with db:
                db.execute("BEGIN IMMEDIATE")
                if not (directory / _MARKER).exists():
                    db.execute("CREATE TABLE IF NOT EXISTS identity (id INTEGER PRIMARY KEY, owner TEXT NOT NULL)")
                    db.execute("CREATE TABLE IF NOT EXISTS receipts ("
                               "n INTEGER PRIMARY KEY, signature TEXT UNIQUE NOT NULL,"
                               "payload TEXT NOT NULL, checksum TEXT NOT NULL)")
                    db.execute("INSERT OR IGNORE INTO identity VALUES(1,?)", (identity,))
                _require(db.execute("SELECT * FROM identity").fetchall() == [(1, identity)])
                stored = db.execute("SELECT signature,payload,checksum FROM receipts WHERE signature=?",
                                    (row["signature"],)).fetchone()
                if stored:
                    previous = _unpack(stored)
                    _require(all(previous[k] == row[k] for k in _CORE))
                    if previous["block_utc"] and row["block_utc"]:
                        _require(previous["block_utc"] == row["block_utc"])
                else:
                    db.execute("INSERT INTO receipts(signature,payload,checksum) VALUES(?,?,?)",
                               (row["signature"], payload, _hash(payload)))
        marker = directory / _MARKER
        if not marker.exists():
            marker.touch(mode=0o600, exist_ok=False)
    except (sqlite3.Error, ArithmeticError, KeyError, TypeError, AttributeError, OSError,
            RecursionError, ValueError):
        raise ValueError(_ERROR) from None


def _rows(db, count):
    # Hold no long-lived reader lock while the user exports a large history.
    n = 0
    while n < count:
        batch = db.execute("SELECT n,signature,payload,checksum FROM receipts "
                           "WHERE n>? AND n<=? ORDER BY n LIMIT 256", (n, count)).fetchall()
        _require(batch)
        for sequence, *values in batch:
            _require(sequence == n + 1)
            yield _unpack(values)
            n = sequence


def export_receipts(directory: Path) -> tuple[Path | None, int]:
    """Export an immutable snapshot of existing finalized records, fully offline."""
    tmp = None
    try:
        path = _database(directory)
        if not path.exists():
            return None, 0
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            count, last = db.execute("SELECT COUNT(*),MAX(n) FROM receipts").fetchone()
            _require(count == last and count > 0)
            out = _folder(directory, "exports", create=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%SZ")
            target = out / ("pip-" + stamp + "-" + uuid.uuid4().hex[:12] + ".csv")
            with tempfile.NamedTemporaryFile("w", dir=out, delete=False, encoding="utf-8-sig",
                                             newline="", prefix=".pip-", suffix=".tmp") as f:
                tmp = Path(f.name)
                writer = csv.DictWriter(f, fieldnames=_FIELDS + _WORKSHEET)
                writer.writeheader()
                writer.writerows(_rows(db, count))
                f.flush()
                os.fsync(f.fileno())
            _require(not target.exists() and not target.is_symlink())
            os.replace(tmp, target)
            return target, count
    except (sqlite3.Error, ArithmeticError, KeyError, TypeError, AttributeError, OSError,
            RecursionError, ValueError, csv.Error):
        raise ValueError(_ERROR) from None
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def export_command() -> int:
    """No wallet unlock, configuration, RPC or automatic uploads."""
    from live.session import local_folder
    try:
        target, count = export_receipts(local_folder())
    except (ValueError, OSError, KeyError):
        print("Export stopped. Check local archive integrity and disk access. Keep the original records.")
        return 1
    if target:
        print(f"Exported {count} confirmed Solana receipts to {target}")
        print("Keep this file private. Check transfers, missing times, costs and ILS values separately.")
    else:
        print("No archived Solana receipts. No file was created.")
    return 0
