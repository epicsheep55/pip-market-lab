"""One outstanding mainnet order per wallet, never blindly replayed.

A signed transaction is never written to disk. Persist its PUBLIC signature and
bounds before the only broadcast attempt. Do not confuse acceptance with a fill.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import time
import uuid
from dataclasses import asdict
from pathlib import Path

import httpx
from solders.transaction import VersionedTransaction

from agents.common import fresh, number
from core.storage import append, fingerprint, read, write
from live.admission import Blocked, Intent, check_debit, require
from live.book import STOPS, TP1, TP2
from live.exchange import Checked
from live.ledger import archive_receipt
from live.rpc import TOKEN_PROGRAM, TOKEN_2022, USDC


def _program_binding(order: Intent, checked: Checked, balances: dict):
    """Enforce the audited denomination again at reservation and signing."""
    program = checked.token_program
    quarantine = balances.get("quarantined", {})
    require(isinstance(quarantine, dict) and order.mint not in quarantine.values(),
            "Token balance is quarantined")
    require(checked.order == order and order.action in ("BUY", TP1, TP2, *STOPS)
            and program in (TOKEN_PROGRAM, TOKEN_2022)
            and (order.token_program == program or (order.token_program == "" and program == TOKEN_PROGRAM))
            and type(checked.decimals) is int and 0 <= checked.decimals <= 18
            and type(order.raw) is int and 0 < order.raw < 2**64
            and type(checked.minimum) is int and 0 < checked.minimum < 2**64,
            "Invalid prepared swap or token program")
    row = balances["tokens"].get(order.mint)
    if row is not None:
        require(type(row.get("raw")) is int and row["raw"] >= 0
                and row.get("program", TOKEN_PROGRAM) == program
                and row.get("decimals") == checked.decimals, "Token account identity changed")
    if order.buy:
        require(row is None or not row["raw"], "Wallet already holds this token")
    else:
        require(row is not None and row["raw"] >= order.raw
                and order.decimals == checked.decimals
                and (order.action not in STOPS or row["raw"] == order.raw),
                "Exit amount or token account changed")
    return program


def _check_halt(book, order: Intent):
    """Only a newly validated protective sale can pass during the drawdown lock."""
    halted = bool(book.snapshot()["halt_until"])
    if halted:
        req = dict(mint=order.mint, raw=order.raw, action=order.action)
        require(book.protective_stops is True and order.action in STOPS
                and req in book.exits(time.time()), "Order blocked by account drawdown")
    return halted


class Journal:
    """The execution process owns the lock for this wallet for its whole session."""
    def __init__(self, directory: Path, owner: str):
        self.path = directory / "orders.json"
        self.log = directory / "receipts.jsonl"
        self.marker = directory / "orders.created"
        self.owner = owner
        self._check_paths()
        if self.marker.exists() or self.path.exists() or self.log.exists():
            require(self.marker.exists() and read(self.marker) == {"owner": owner},
                    "Unrecognized order history")
            self.data = self._load()
        else:
            write(self.marker, {"owner": owner})
            self.data = {"owner": owner, "pending": None, "attempt": "", "last": None}
            self._write(self.data)

    def _check_paths(self):
        require(not any(p.is_symlink() for p in (self.path, self.log, self.marker)),
                "Order history links refused")

    def _load(self):
        self._check_paths()
        require(read(self.marker) == {"owner": self.owner}, "Order history marker missing or damaged")
        doc = read(self.path)
        data = doc.get("data")
        require(isinstance(data, dict) and data.get("owner") == self.owner
                and set(data) == {"owner", "pending", "attempt", "last"}
                and doc.get("checksum") == fingerprint(data), "Order history missing or damaged")
        return data

    def _write(self, data):
        self._check_paths()
        write(self.path, {"data": data, "checksum": fingerprint(data)})
        # Flush the reservation before any network call that could submit a swap.
        with self.path.open("r+b") as f:
            os.fsync(f.fileno())
        self.data = data

    @property
    def pending(self):
        return self.data["pending"]

    def available(self, order: Intent):
        require(self.data == self._load() and self.pending is None,
                "Reconcile the outstanding order first")
        if order.buy:
            require(order.run and order.cycle and self.data["attempt"] != f"{order.run}:{order.cycle}",
                    "Batch already attempted")

    def reserve(self, order: Intent, checked: Checked, signature: str, balances: dict, *,
                halted_stop=False):
        self.available(order)
        program = _program_binding(order, checked, balances)
        require(type(halted_stop) is bool and (not halted_stop or order.action in STOPS),
                "Invalid drawdown order reservation")
        p = checked.prepared
        entry = {"at": time.time(), "signature": signature, "intent": asdict(order),
                 "minimum": checked.minimum, "decimals": checked.decimals, "fee": p.fee,
                 "token_program": program, "halted_stop": halted_stop,
                 "rent": p.rent, "last_height": p.last_height, "slot": p.slot,
                 "prior_usdc": balances["usdc"], "prior_sol": balances["lamports"],
                 "prior_raw": balances["tokens"].get(order.mint, {}).get("raw", 0)}
        if order.action in (TP1, TP2):
            require(number(checked.reference_usd, 1e-20), "Missing verified profit-sale price")
            entry["verified_exit_usd"] = checked.reference_usd
        attempt = f"{order.run}:{order.cycle}" if order.buy else self.data["attempt"]
        self._write({**self.data, "attempt": attempt, "pending": entry})
        require(self._load() == self.data, "Could not verify order reservation")

    def _finish(self, event: str, **details):
        require(self._load() == self.data and self.pending is not None,
                "Order history changed before finalization")
        record = {"at": time.time(), "event": event, "signature": self.pending["signature"],
                  "cycle": self.pending["intent"]["cycle"], "run_id": self.pending["intent"]["run"],
                  "mint": self.pending["intent"]["mint"], "action": self.pending["intent"]["action"],
                  **details}
        previous = {}
        if self.log.exists():
            with self.log.open("rb") as f:
                f.seek(max(0, f.seek(0, os.SEEK_END) - 4096))
                lines = f.read().splitlines()
            if lines:
                previous = json.loads(lines[-1])
        if previous.get("signature") != record["signature"]:
            append(self.log, record)
        else:
            require(previous.get("event") == event, "Conflicting receipt record")
        self._write({**self.data, "pending": None, "last": record})
        return event

    async def reconcile(self, rpc, book):
        require(self._load() == self.data and book.owner == self.owner,
                "Wallet or order record changed")
        pending = self.pending
        if not pending:
            return "clear"
        signature = pending["signature"]
        order = Intent(**pending["intent"])
        mark = {}
        if "verified_exit_usd" in pending:
            require(order.action in (TP1, TP2) and number(pending["verified_exit_usd"], 1e-20),
                    "Invalid profit-sale reference")
            mark["verified_exit_usd"] = pending["verified_exit_usd"]
        receipt = await rpc.receipt(signature, self.owner)
        if receipt is None:
            return "pending"
        require(self._load() == self.data and self.pending == pending,
                "Order history changed during receipt lookup")
        require(isinstance(receipt, dict) and type(receipt.get("slot")) is int
                and receipt["slot"] >= pending["slot"]
                and type(receipt.get("fee")) is int and receipt["fee"] == pending["fee"]
                and receipt.get("signature", signature) == signature
                and receipt.get("owner", self.owner) == self.owner
                and isinstance(receipt.get("deltas"), dict)
                and type(receipt.get("lamports_delta")) is int,
                "Receipt identity, fee or slot mismatch")
        halted = pending.get("halted_stop", False)
        program = pending.get("token_program", TOKEN_PROGRAM)
        programs = receipt.get("programs", {})
        require(program in (TOKEN_PROGRAM, TOKEN_2022) and isinstance(programs, dict)
                and (order.token_program == program or (order.token_program == "" and program == TOKEN_PROGRAM))
                and programs.get(USDC, TOKEN_PROGRAM) == TOKEN_PROGRAM
                and programs.get(order.mint, program) == program
                and type(halted) is bool and (not halted or order.action in STOPS),
                "Unexpected receipt program or drawdown policy")
        if receipt.get("success") is False:
            require(not any(receipt["deltas"].values()) and receipt["lamports_delta"] == -receipt["fee"],
                    "Unexpected failed swap balance changes")
            book.apply_failed_fee(signature, receipt, time.time())
            book.sync()
            archive_receipt(self.path.parent, self.owner, pending, receipt, book.snapshot())
            return self._finish("failed", slot=receipt["slot"], fee_lamports=receipt["fee"])
        src, dst = order.pair
        require(receipt.get("success") is True and receipt["deltas"].get(src) == -order.raw
                and type(receipt["deltas"].get(dst)) is int
                and receipt["deltas"][dst] >= pending["minimum"]
                and programs.get(order.mint, TOKEN_PROGRAM) == program
                and isinstance(receipt.get("decimals"), dict)
                and receipt["decimals"].get(order.mint) == pending["decimals"]
                and receipt["lamports_delta"] == -pending["fee"] - pending["rent"],
                "Receipt differs from the verified swap")
        # Idempotent even after power loss between the ledger write and _finish.
        book.apply(signature, order.mint, order.symbol, order.action, receipt, time.time(),
                   halted_stop=halted, **mark)
        book.sync()
        archive_receipt(self.path.parent, self.owner, pending, receipt, book.snapshot())
        return self._finish("finalized", slot=receipt["slot"], halted_stop=halted,
                            token_program=program)

    async def resolve_expired(self, rpc):
        """Only available through a deliberate local recovery command. Never resends."""
        require(self._load() == self.data and self.pending is not None, "No unresolved order")
        p = self.pending
        require(time.time() - p["at"] > 180, "Order may still land")
        # Height and slot must come from the same finalized bank. A later RPC
        # request can hit an older replica even if the HTTP response is fresh.
        bank = await rpc.call("getEpochInfo", [{"commitment": "finalized", "minContextSlot": p["slot"]}])
        require(isinstance(bank, dict), "Missing finalized block height and slot")
        height, floor = bank.get("blockHeight"), bank.get("absoluteSlot")
        # At submission at least twelve blocks remained. One slot cannot
        # advance block height by more than one, even without skipped slots.
        require(type(height) is int and p["last_height"] + 32 < height < 2**64
                and type(floor) is int and height <= floor < 2**64
                and floor - p["slot"] >= height - (p["last_height"] - 12),
                "Blockhash expiry is not established")
        status = await rpc.call("getSignatureStatuses", [[p["signature"]], {"searchTransactionHistory": True}])
        require(isinstance(status, dict) and status.get("value") == [None]
                and isinstance(status.get("context"), dict)
                and type(status["context"].get("slot")) is int
                and floor <= status["context"]["slot"] < 2**64
                and await rpc.receipt(p["signature"], self.owner) is None,
                "An existing transaction needs reconciliation")
        b = await rpc.balances(self.owner, min_slot=floor)
        prior = b["tokens"].get(p["intent"]["mint"])
        quarantine = b.get("quarantined", {})
        require(type(b["slot"]) is int and b["slot"] >= floor and b["usdc"] == p["prior_usdc"]
                and b["lamports"] == p["prior_sol"]
                and isinstance(quarantine, dict) and p["intent"]["mint"] not in quarantine.values()
                and ((prior is None and p["prior_raw"] == 0)
                     or (prior is not None and prior.get("raw") == p["prior_raw"]
                         and prior.get("decimals") == p["decimals"]
                         and prior.get("program", TOKEN_PROGRAM) == p.get("token_program", TOKEN_PROGRAM))),
                "Wallet changed since the attempted order")
        return self._finish("expired")


async def _broadcast(rpc, payload: bytes, expected: str, min_slot: int):
    request_id = uuid.uuid4().hex
    body = {"jsonrpc": "2.0", "id": request_id, "method": "sendTransaction",
            "params": [base64.b64encode(payload).decode("ascii"), {
                "encoding": "base64", "skipPreflight": False, "maxRetries": 0,
                "preflightCommitment": "confirmed", "minContextSlot": min_slot}]}
    try:
        async with asyncio.timeout(7):
            async with rpc.client.stream("POST", rpc._url, json=body, timeout=6, follow_redirects=False,
                                         headers={"Accept-Encoding": "identity"}) as reply:
                require(reply.status_code == 200, "Submission outcome unknown")
                data = bytearray()
                async for chunk in reply.aiter_bytes(4096):
                    data.extend(chunk)
                    require(len(data) <= 16384, "Submission outcome unknown")
        record = json.loads(data)
        require(record.get("id") == request_id and record.get("jsonrpc") == "2.0"
                and record.get("result") == expected and "error" not in record, "Submission outcome unknown")
    except (TimeoutError, httpx.HTTPError, ValueError, OSError, AttributeError, RecursionError):
        raise Blocked("Submission outcome unknown. Waiting for the public receipt.") from None


async def submit(rpc, book, journal: Journal, signer, order: Intent, checked: Checked,
                 balances: dict, recheck):
    """Only the foreground, locally unlocked session calls this function."""
    journal.available(order)
    require(checked.order == order, "Prepared order does not match this request")
    _program_binding(order, checked, balances)
    halted = _check_halt(book, order)
    p = checked.prepared
    require(book.owner == journal.owner == str(signer.pubkey()) == str(p.message.account_keys[0])
            and p.message.header.num_required_signatures == 1, "Signing wallet mismatch")

    def verify_debit():
        # A recheck may refresh prices and balances. Validate the exact same
        # reverse quote and network costs against the latest account snapshot.
        check_debit(book, order, checked.decimals, checked.minimum, p.fee, p.rent,
                    usdc=book.snapshot()["usdc_price"], reverse_minimum=checked.reverse_minimum)

    def verify_times(ages, phase):
        # The vote, debit and on-disk reservation checks may consume the last
        # fraction of an evidence window. No new API call or quote is needed.
        now = time.time()
        require(fresh(checked.started, now, 20), "Stale swap " + phase)
        require(fresh(checked.reference_at, now, 30), "Independent price expired " + phase)
        require(fresh(order.observed_at, now, 90 if order.buy else 30)
                and type(ages) is tuple and ages
                and all(fresh(stamp, now, limit) for stamp, limit in ages),
                "Order evidence expired " + phase)

    verify_debit()
    height = await rpc.call("getBlockHeight", [{"commitment": "confirmed", "minContextSlot": p.slot}])
    require(type(height) is int and p.last_height - 180 <= height <= p.last_height - 12,
            "Transaction lifetime check failed")
    # Recovery of an ambiguous submission needs the exact pre-order lot,
    # risk state and observed trigger even after abrupt process loss.
    book.sync()
    ages = await recheck(order)
    require(_check_halt(book, order) == halted, "Drawdown state changed before signing")
    verify_debit()
    verify_times(ages, "at signing")
    transaction = VersionedTransaction(p.message, [signer])
    transaction.sanitize()
    transaction.verify_and_hash_message()
    raw = bytes(transaction)
    require(0 < len(raw) <= 1232, "Transaction too large")
    signature = str(transaction.signatures[0])
    journal.reserve(order, checked, signature, balances, halted_stop=halted)
    # Stop signals and limits may change during disk sync. A reserved but
    # unsent order is resolved like any other unknown result, never re-sent.
    ages = await recheck(order)
    require(_check_halt(book, order) == halted, "Drawdown state changed before submission")
    verify_debit()
    require(journal._load() == journal.data and journal.pending
            and journal.pending.get("signature") == signature, "Order reservation changed")
    verify_times(ages, "before broadcast")
    await _broadcast(rpc, raw, signature, p.slot)
    return signature
