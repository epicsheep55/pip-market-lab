"""Opt-in foreground execution. No unattended authentication and no web control."""
from __future__ import annotations

import asyncio
import os
from contextlib import contextmanager, nullcontext
import sys
import time
from decimal import Decimal
from pathlib import Path

import httpx

from agents.common import fresh, number
from agents.strength import MARKET
from core.limits import BALANCE, BUDGET, FIXED, FLOOR, MAX_ENTRY, MIN_ENTRY, limits_for
from core.storage import append, exclusive, locked, read, write
from data.feeds import MarketFeeds
from live.admission import (Blocked, MonitorLost, _amount, check_scanner, entry_for, exit_for,
                            monitor_identity, require)
from live.book import Book, FRESH, INITIAL_GAS, IncompatibleBudget, STOPS
from live.exchange import check_order, measure_rent, reference_prices
from live.orders import Journal, submit
from live.preflight import PreflightError
from live.rpc import Rpc, RpcError, read_together
from live.vault import VaultError, unlock

PUBLIC_RPC = "https://api.mainnet-beta.solana.com"


_RPC_NOTICES = {
    "RPC HTTP request unsuccessful": "Solana provider unavailable",
    "RPC call failed": "Solana read failed verification",
    "RPC rate limited": "Solana provider limited requests",
    "RPC minimum slot not ready": "Solana provider is behind the required update",
    "RPC node unavailable": "Solana provider reported an unhealthy node",
    "RPC request rejected": "Solana provider rejected the request",
    "RPC read timed out": "Solana read timed out",
    "Stale RPC data": "Solana data expired",
    "Stale native balance slot": "SOL balance is out of date",
    "Inconsistent balance slots": "Balance updates are out of sync",
    "Inconsistent mint slot": "Token and wallet data are out of sync",
    "Mint data or controls unsupported": "Token settings could not be verified",
}

_PREPARATION_NOTICES = {
    "Preflight node behind": "Solana provider is behind the required update",
    "Preflight rate limited": "Solana provider limited requests",
    "Preflight RPC failure": "Solana could not confirm the transaction details",
    "Preflight timed out": "Transaction check timed out",
    "Transaction simulation failed": "The unsigned trial swap failed",
    "Insufficient SOL remaining for fees": "Too little SOL would remain for fees",
    "Inconsistent network fee": "Network fee estimates disagree",
    "Transaction exceeds the v0 packet limit": "The transaction is too large",
    "Invalid or nearly expired transaction": "The transaction is invalid or nearly expired",
    "Unexpected SOL movement": "The trial swap would move unexpected SOL",
    "Unexpected token movement or slippage": "The trial swap returned unexpected token amounts",
    "Unexpected token account rent change": "The account deposit changed",
    "Missing token account without approved setup": "A required token account is missing",
    "Token account disappeared": "A token account disappeared",
    "Native balance changed": "The SOL balance changed",
    "Token balance changed": "A token balance changed",
    "Token-2022 mint changed": "Token settings changed",
    "Unsupported pool state": "Pool details could not be verified",
    "Pool vault mismatch": "Pool accounts did not match",
    "Inactive or unready address table": "A required address list is inactive or unavailable",
    "Writable Token-2022 account refused": "The route needs unsupported token permissions",
}


def _pause_notice(exc, stage, *, pending):
    """Describe only known local state. Provider responses can contain secrets."""
    if pending:
        return "Receipt check delayed. Rechecking the original transaction. New orders are locked."
    if stage == "submit":
        return "Submission check interrupted. Verify transaction status before trying again."
    key = exc.args[0] if len(exc.args) == 1 and type(exc.args[0]) is str else ""
    if stage == "refresh":
        if isinstance(exc, RpcError):
            detail = _RPC_NOTICES.get(key, "Solana balance could not be verified")
        else:
            detail = "Wallet or market data unavailable"
        return detail + ". Swaps paused for a fresh check. No order sent on this check."
    if isinstance(exc, RpcError):
        detail = _RPC_NOTICES.get(key, "Solana data could not be verified")
    elif isinstance(exc, PreflightError):
        detail = _PREPARATION_NOTICES.get(key, "The unsigned swap could not be verified")
    elif isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        detail = "The check timed out"
    elif isinstance(exc, httpx.HTTPError):
        detail = "The data connection failed"
    else:
        detail = "The check could not be completed"
    prefix = {"entry": "Buy skipped", "exit": "Exit delayed",
              "selection": "Order selection paused"}.get(stage, "Trade check paused")
    return prefix + ". " + detail + "."


def _close_notice(exc, *, enabled, pending):
    if isinstance(exc, MonitorLost):
        # Log only fixed categories. Exception strings, IDs, timestamps
        # and provider data never become part of a session notice.
        code = getattr(exc, "category", None)
        reason = {
            "guardian_read": "Scanner guardian status was missing or unreadable.",
            "supervisor_read": "Scanner supervisor status was missing or unreadable.",
            "state": "Scanner monitoring was not in the running state.",
            "guardian_time": "Scanner guardian heartbeat was stale or had an invalid time.",
            "supervisor_time": "Scanner supervisor heartbeat was stale or had an invalid time.",
            "ownership": "Scanner identity or process locks could not be verified.",
            "restart": "Scanner identity changed during this session.",
        }.get(code if type(code) is str else None, "Scanner connection changed or was lost.")
    elif isinstance(exc, (KeyboardInterrupt, EOFError, asyncio.CancelledError)):
        reason = "Console interrupted."
    elif not enabled:
        reason = "Authorization did not complete."
    elif exc is None:
        reason = "Local stop requested."
    elif isinstance(exc, Blocked):
        reason = "A wallet safety check stopped the session."
    else:
        reason = "Session interrupted by an error."
    warning = " A previous transaction still needs confirmation." if pending else ""
    return "Session closed. " + reason + " No further swaps will be submitted." + warning


def local_folder():
    # Keep one wallet and order lock per user, outside source trees and archives.
    base = Path(os.environ["LOCALAPPDATA"]) if os.name == "nt" else Path.home() / ".local" / "share"
    return base / "PipMarketLab"


def disarm(state: Path):
    state.mkdir(exist_ok=True, parents=True)
    (state / "DISARM").touch()
    root = local_folder()
    if (root / "wallet.json").is_file() and locked(root / "session.lock"):
        (root / "DISARM").touch()
    print("Swap stop requested. Already submitted transactions may still settle.")


def stop_requested(state):
    return (state / "STOP").exists() or (state / "DISARM").exists()


def _retire_prior_stop(folder: Path):
    flag = folder / "DISARM"
    if flag.exists():
        flag.replace(folder / "DISARM.previous")


@contextmanager
def _arm_window(state: Path, root: Path):
    """Hold both local locks first. Never retire a stop arriving during unlock."""
    try:
        _retire_prior_stop(state)
        _retire_prior_stop(root)
        require(not (state / "STOP").exists() and not (root / "STOP").exists(),
                "Open Pip before starting automatic swaps")
        identity = monitor_identity(state)
        require(identity is not None, "Start the supervised Pip scanner before authorizing swaps")
        require(not stop_requested(state) and not stop_requested(root),
                "Stop signal received before authorization")
        yield identity
    finally:
        # A keyboard interrupt, network failure, failed login or deliberate
        # close must all leave the local scanner in the same watch-only state.
        (state / "DISARM").touch()


def _mark_prices(batch, now):
    if batch.source != "live":
        return {}
    return {m: p for m, p in batch.marks.items()
            if fresh(batch.quote_times.get(m), now, 30) and number(p, 1e-20)
            and number(batch.depths.get(m), 1)}


def _summary(wallet, balances, sol, usdc):
    value = balances["usdc"] / 1_000_000 * usdc + balances["lamports"] / 1_000_000_000 * sol
    print("Verified Solana address", wallet)
    print(f"Finalized balances   {balances['usdc']/1_000_000:.6f} USDC   "
          f"{balances['lamports']/1_000_000_000:.9f} SOL")
    print(f"USDC and SOL value   approximately ${value:,.2f} before any managed positions.")


def _managed_summary(view, balances):
    print(f"Managed balances     {view['usdc_raw']/1_000_000:.6f} USDC   "
          f"{view['lamports']/1_000_000_000:.9f} SOL")
    print(f"Managed equity       ${view['equity']:,.2f} including marked positions.")
    extra = balances["usdc"] - view["usdc_raw"], balances["lamports"] - view["lamports"]
    if any(extra):
        print(f"Outside budget       {extra[0]/1_000_000:.6f} USDC   {extra[1]/1_000_000_000:.9f} SOL")
        print("The wallet key can still spend assets above the software limit.")
    if view["external_debits_usd"]:
        print(f"External reductions  ${view['external_debits_usd']:,.2f} at observed prices, excluded from trading PnL.")
        print("Verify these changes against your wallet history before authorizing.")
    if view["stale"]:
        print("Some position prices are stale. New purchases are blocked.")
    if view["halt_until"]:
        print("The 24-hour drawdown pause is already in effect.")


def _entry_notice(order) -> dict:
    """Only identify an admitted market ballot, never a wallet or transaction."""
    digest = getattr(order, "ballot_hash", None)
    cycle = getattr(order, "cycle", None)
    if (order.buy is True and type(cycle) is int and cycle > 0
            and type(digest) is str and len(digest) == 64
            and all(c in "0123456789abcdef" for c in digest)):
        return {"blocked_ballot": digest, "blocked_cycle": cycle}
    return {}


class Session:
    def __init__(self, state, root, signer, rpc, feeds):
        self.state = state
        self.root = root
        self.signer = signer
        self.owner = str(signer.pubkey())
        self.rpc, self.feeds = rpc, feeds
        self.book = Book(root / "book.json", self.owner)
        self.journal = Journal(root, self.owner)
        self.enabled_at = None
        self.market = False
        self.monitor = None
        self.last_scan = None
        self._reservation = None
        self.balances = None
        self.usdc = None
        self.observed = 0
        self._preview_slot = None
        self._preview_at = 0
        self.last_message = None
        self._tried_exits = set()
        self._recent_exits = []
        self._pending_clock = None
        self.quote_times = {}

    def _check_session(self):
        require(self.enabled_at is not None, "Explicit local authorization required")
        require(not stop_requested(self.root) and not stop_requested(self.state),
                "Stopped by local control")
        if monitor_identity(self.state) != self.monitor:
            raise MonitorLost("Scanner restarted. A fresh local authorization is required.", category="restart")

    def publish(self, message, *, available=False):
        view = self.book.snapshot()
        if not view["at"]:
            view.update(equity=None, cash=None, realized=None, unrealized=None, trading_pnl=None)
        authorized = (self.enabled_at is not None and not stop_requested(self.state)
                      and not stop_requested(self.root))
        ready = (available and authorized and not self.journal.pending
                 and fresh(self.observed, time.time(), 30))
        enabled = ready and not view["halt_until"] and not view["stale"]
        no_pause = view.get("risk_mode") == BALANCE
        opted_in = not no_pause and self.book.protective_stops is True and authorized
        protective = bool(ready and view["halt_until"] and opted_in)
        view.update(wallet=self.owner, provider="Solana", message=message, armed=bool(enabled),
                    halt_policy="no_pause" if no_pause else "protective_stops" if opted_in else "freeze_all",
                    protective_stops_active=protective,
                    pending=bool(self.journal.pending), authorized=authorized, as_of=self.observed or view["at"])
        if authorized and self.market is True:
            view["entry_strategy"] = MARKET
        write(self.state / "account-view.json", view)
        if self.last_message != message:
            print(time.strftime("%H:%M:%S"), message, flush=True)
            # Only a refusal during entry checks can carry a correlation key.
            # Never attach one during selection, submission, exits or reconciliation.
            link = (getattr(self, "_notice_link", {}) if authorized and not available
                    and not self.journal.pending and getattr(self, "_notice_stage", "") == "entry"
                    else {})
            append(self.state / "execution.jsonl", {"at": time.time(), "armed": bool(enabled),
                                                  "pending": bool(self.journal.pending), "message": message,
                                                  "halt_policy": view["halt_policy"],
                                                  "risk_mode": view.get("risk_mode", FIXED),
                                                  "protective_stops_active": protective, **link})
            self.last_message = message

    async def observe(self, *, preview_initial=False, expected=None, funding_mode=None, reviewed=None):
        require(not self.journal.pending, "Pending receipt must be checked first")
        held = self.book.held()
        async with asyncio.timeout(16):
            start = time.time()
            market, b, quotes = await read_together(
                reference_prices(self.rpc.client), self.rpc.balances(self.owner),
                self.feeds.reprice(held) if held else asyncio.sleep(0, result=None))
        now = time.time()
        prices = _mark_prices(quotes, now) if quotes else {}
        sol, usdc = market
        if expected is not None:
            require((b["usdc"], b["lamports"]) == expected,
                    "Wallet funding changed. Review the new amounts before authorizing.")
            require(not stop_requested(self.root) and not stop_requested(self.state),
                    "Stop received during wallet verification")
        initial = not self.book.snapshot()["funded"]
        if initial and expected is not None:
            # An uncommitted preview is absent from the persistent book. Bind
            # the confirmation to a finalized slot at least as recent as it.
            slot = b.get("slot")
            require(type(slot) is int and self._preview_slot is not None
                    and now >= self._preview_at and slot >= self._preview_slot
                    and (slot > self._preview_slot or fresh(self._preview_at, now, 30)),
                    "Wallet data did not advance. Review the finalized balance again.")
        if initial:
            require(b["lamports"] >= INITIAL_GAS,
                    "Initial funding needs at least 0.01 SOL for fees and account creation")
            cash = Decimal(b["usdc"]) / 1_000_000
            reserve = Decimal(b["lamports"]) * Decimal(str(sol)) / 1_000_000_000
            require(max(cash, cash * Decimal(str(usdc))) + reserve <= BUDGET,
                    f"Initial SOL and USDC exceed the ${BUDGET:.2f} total budget")
        if funding_mode == BALANCE and not preview_initial:
            require(initial and expected is not None and reviewed is not None,
                    "Review the full balance and loss controls before funding")
            current = self.book.observe(b, prices, now, sol_price=sol, usdc_price=usdc,
                                        preview_initial=True, funding_mode=BALANCE)
            require(_balance_terms(current) == reviewed,
                    "Starting value or size limits changed. Review the wallet again.")
        if initial and expected is not None:
            require(self.monitor is not None and monitor_identity(self.state) == self.monitor
                    and locked(self.state / "active.lock") and locked(self.state / "execution.lock")
                    and not stop_requested(self.root) and not stop_requested(self.state),
                    "Authorization interrupted before funding")
        view = self.book.observe(b, prices, now, sol_price=sol, usdc_price=usdc,
                                 preview_initial=preview_initial, funding_mode=funding_mode)
        if preview_initial:
            self.balances, self.usdc = b, usdc
            if funding_mode == BALANCE:
                _balance_terms(view)
            self._preview_slot, self._preview_at = b["slot"], start
            return view
        self.observed = start
        self.quote_times = dict(quotes.quote_times) if quotes else {}
        self.balances, self.usdc = b, usdc
        return view

    async def _quote_rent(self, run, cycle, mint, program):
        self._check_session()
        started = time.time()
        reserve = await measure_rent(self.rpc, program)
        self._check_session()
        require((run, cycle) == self.last_scan and fresh(self.observed, time.time(), 30),
                "Wallet or vote changed during account cost check")
        self._reservation = (run, cycle, mint, program), started, reserve
        return reserve

    async def _checked_rent(self, run, cycle, mint, program):
        # Never fetch a new size between transaction preparation and signing.
        require(self._reservation is not None and self._reservation[0] == (run, cycle, mint, program)
                and fresh(self._reservation[1], time.time(), 30),
                "Missing or expired token account cost")
        return self._reservation[2]

    async def recheck(self, order):
        self._check_session()
        require(fresh(self.observed, time.time(), 30), "Wallet refresh required")
        ages = [(self.observed, 30), (self.book.slot_at, FRESH)]
        if order.buy:
            require(not self.book.snapshot()["halt_until"], "New entries are paused by account drawdown")
            actual = await entry_for(self.state, self.book, order.mint, self.enabled_at,
                                     usdc=self.usdc, rent_for=self._checked_rent, ages=ages,
                                     **({"market": True} if self.market else {}))
            if self._reservation is not None:
                ages.append((self._reservation[1], 30))
        else:
            check_scanner(self.state, entry=False, ages=ages)
            actual = exit_for(self.book, {"mint": order.mint, "raw": order.raw, "action": order.action},
                              time.time())
        require(actual == order, "Order eligibility changed")
        self._check_session()
        # A mark can already be close to its expiry when the RPC calls finish.
        # Validate the source timestamps again after the asynchronous vote
        # checks. Exit quotes are independently checked at submission time.
        now = time.time()
        if order.buy:
            held = [(self.quote_times.get(m), 30) for m in self.book.held()]
            require(all(fresh(stamp, now, limit) for stamp, limit in held),
                    "An open position needs a fresh market price before another buy")
            ages.extend(held)
        else:
            require(fresh(self.quote_times.get(order.mint), now, 30),
                    "The original exit price expired before submission")
            ages.append((self.quote_times[order.mint], 30))
        require(all(fresh(stamp, now, limit) for stamp, limit in ages),
                "Order evidence expired during recheck")
        return tuple(ages)

    async def next_order(self, now):
        check_scanner(self.state, entry=False)
        exits = self.book.exits(now)
        if exits:
            # Preserve attempts as other signals appear and disappear. Book
            # puts stops first, so every untried stop precedes profit-taking.
            batch = {(e["mint"], e["action"], e["raw"]): e for e in exits}
            if self._tried_exits.issuperset(batch):
                self._tried_exits.clear()
            # Retain recency across rounds. If only A is visible on alternate
            # ticks, a returning pair B/C must each get a chance before retry.
            rank = {key: i for i, key in enumerate(self._recent_exits)}
            key = min((k for k in batch if k not in self._tried_exits),
                      key=lambda k: (k[1] not in STOPS, rank.get(k, -1)))
            self._tried_exits.add(key)
            if key in rank:
                self._recent_exits.remove(key)
            self._recent_exits.append(key)
            return exit_for(self.book, batch[key], now)
        self._tried_exits.clear()
        if self.book.snapshot()["halt_until"]:
            return None
        status = read(self.state / "status.json")
        batch = status.get("run_id"), status.get("cycle")
        if batch == self.last_scan or status.get("phase") != "watching":
            return None
        self.last_scan = batch
        if not fresh(status.get("at"), now, 30) or status["at"] < self.enabled_at:
            return None
        rejected = None
        for row in sorted(status.get("scans", []), key=lambda r: -r["yes"]):
            if row.get("approved") is not True:
                continue
            try:
                self._reservation = None
                return await entry_for(self.state, self.book, row["mint"], self.enabled_at,
                                       usdc=self.usdc, rent_for=self._quote_rent,
                                       **({"market": True} if self.market else {}))
            except MonitorLost:
                raise
            except Blocked as exc:
                rejected = exc
        if rejected:
            raise rejected
        return None

    def _pending_recent(self):
        """A frozen or backward wall clock must not extend receipt polling."""
        pending = self.journal.pending
        now = time.time()
        if not pending or not fresh(pending.get("at"), now, 180):
            return False
        key = (pending.get("signature"), pending["at"])
        elapsed = time.monotonic()
        if self._pending_clock is None or self._pending_clock[0] != key:
            self._pending_clock = key, elapsed + (180 - (now - pending["at"]))
        return elapsed <= self._pending_clock[1]

    async def tick(self):
        self._notice_link = {}
        self._notice_stage = "check"
        self._check_session()
        if self.journal.pending:
            self.publish("Waiting for the finalized receipt. Further orders are locked.")
            settled_mint = self.journal.pending.get("intent", {}).get("mint")
            outcome = await self.journal.reconcile(self.rpc, self.book)
            if outcome == "pending":
                if not self._pending_recent():
                    raise Blocked("Unresolved transaction. Review it with the local recovery command.")
                return
            if outcome == "failed":
                raise Blocked("Swap failed on chain. Review the network fee before restarting.")
            self._tried_exits.clear()
            # A fill changes only this lot. Retain the relative order of the
            # other holdings even if one of their market feeds is intermittent.
            self._recent_exits = [key for key in self._recent_exits if key[0] != settled_mint]
            self.publish("Finalized swap recorded. Refreshing balances.")
        self._notice_stage = "refresh"
        view = await self.observe()
        self._notice_stage = "check"
        self._check_session()
        require(view["funded"], "Initial funding is outside the permitted range")
        if view["halt_until"]:
            if self.book.protective_stops is not True:
                self.publish("24-hour equity freeze. No buys or sells.", available=True)
                return
            self.publish("Equity halt. Only hard stops and trailing stops are authorized.", available=True)
        else:
            self.publish("Market strategy enabled. Monitoring positions and 12 votes." if self.market else
                         "Automatic swaps enabled. Monitoring positions and votes.", available=True)
        self._notice_stage = "selection"
        order = await self.next_order(time.time())
        if order is None:
            return
        self._notice_stage = "entry" if order.buy else "exit"
        self._notice_link = _entry_notice(order) if self.market and order.buy else {}
        self.journal.available(order)
        checked = await check_order(self.rpc.client, self.rpc, self.feeds, self.book,
                                    order, self.balances, self.usdc)
        if order.buy and self._reservation is not None:
            reserve = await self._checked_rent(order.run, order.cycle, order.mint, order.token_program)
            require(checked.prepared.rent <= reserve, "Account cost exceeded the verified estimate")
        if not order.buy:
            request = {"mint": order.mint, "raw": order.raw, "action": order.action}
            require(checked.reference_at >= self.quote_times[order.mint],
                    "Exit reference is older than the trigger")
            require(self.book.exit_still_valid(request, checked.reference_usd,
                    checked.minimum, checked.prepared.fee + checked.prepared.rent, time.time()),
                    "Exit price changed. Rechecking the trigger.")
        self._notice_stage = "submit"
        self._notice_link = {}
        await submit(self.rpc, self.book, self.journal, self.signer, order, checked,
                     self.balances, self.recheck)
        self.publish("Submitted. New orders paused until final confirmation.")

    async def run(self):
        require(self.enabled_at is not None, "Explicit local authorization required")
        while not stop_requested(self.state) and not stop_requested(self.root):
            start = time.monotonic()
            try:
                await self.tick()
            except MonitorLost:
                raise
            except Blocked as exc:
                if self._pending_recent():
                    self.publish("Submission unconfirmed. Checking the original signature.")
                elif self.journal.pending or str(exc).startswith(("Swap failed", "Initial funding")):
                    raise
                else:
                    self.publish(str(exc))
            except (ValueError, RuntimeError, TimeoutError, httpx.HTTPError) as exc:
                if isinstance(exc, ValueError) and self.journal.pending:
                    raise Blocked("Unresolved receipt mismatch. Review the ledger before restarting.") from None
                if self.journal.pending and not self._pending_recent():
                    raise Blocked("Unresolved transaction. Review it with the local recovery command.") from None
                self.publish(_pause_notice(exc, getattr(self, "_notice_stage", "check"),
                                           pending=bool(self.journal.pending)))
            finally:
                self._notice_link = {}
            deadline = start + (4 if self.journal.pending else 10)
            while (not stop_requested(self.state) and not stop_requested(self.root)
                   and time.monotonic() < deadline):
                await asyncio.sleep(.25)


def _balance_terms(view: dict) -> tuple[str, Decimal, Decimal]:
    """Check a new wallet against the same minimum quote and reserve as a real entry."""
    limits = limits_for(view)
    require(limits.mode == BALANCE and view.get("preview") is True,
            "The initial balance has not been reviewed")
    raw = _amount(float(limits.min_entry), view, view["usdc_price"])
    require(type(view.get("usdc_raw")) is int and view["usdc_raw"] >= raw,
            "Insufficient USDC after fees for one minimum trade")
    return f'{Decimal(view["capital_exact"]):.2f}', limits.min_entry, limits.max_entry


def balance_consent(owner, state, view, *, market=False) -> None:
    """Always confirm this higher-risk choice in the foreground, including on relaunch."""
    require(all(x and x.isatty() for x in (sys.stdin, sys.stdout, sys.stderr)),
            "Open a local terminal to authorize a wallet session")
    limits = limits_for(view)
    require(limits.mode == BALANCE and not stop_requested(state),
            "Missing balance profile or stop requested")
    capital = f'{Decimal(view["capital_exact"]):.2f}'
    print("\nREAL SOLANA SWAPS. NO ACCOUNT-WIDE LOSS PAUSE.")
    print("Repeated losses can consume your entire wallet. No profit is guaranteed.")
    print(f"Starting capital about ${capital} including SOL. First funding cannot exceed ${BUDGET:.2f}.")
    print("Only funds in this separate wallet can be managed. No automatic Binance transfers.")
    print("The first approval fixes this profile and starting amount. Later deposits stay outside it.")
    print(f"Minimum purchase ${limits.min_entry:.2f}. Maximum total cost ${limits.max_entry:.2f}")
    print("or 10% of current equity, whichever is lower. Fees and account rent count.")
    print("At most three positions. Each buy needs 10 votes and both risk approvals.")
    print("Individual 15% stops remain. Liquidity, gaps or failed transactions can prevent a sale.")
    print("This enables many swaps until stopped. Keep this window open for entries and exits.")
    print("Ctrl+C stops new submissions and leaves open positions in your wallet.")
    if market:
        print("EXPERIMENTAL MARKET STRATEGY. Price strength, pool and holder stability")
        print("replace X, Telegram and Dev Check. Holder stability cannot verify creator history.")
        print("Known issuer warnings block entries. This strategy has no proven profit after costs.")
    phrase = ("ARM MARKET NO PAUSE " if market else "ARM NO PAUSE ") + owner[-6:] + " " + capital
    print("To accept these terms for this session, type the line below exactly.")
    print(phrase)
    try:
        answer = input("Press Enter to cancel > ")
        require(answer == phrase, "Cancelled. No automatic swaps authorized.")
        require(not stop_requested(state), "Stop signal received during authorization")
    except BaseException:
        (state / "DISARM").touch()
        raise


def local_consent(owner, state) -> bool:
    require(all(x and x.isatty() for x in (sys.stdin, sys.stdout, sys.stderr)),
            "Open a local terminal to authorize a wallet session")
    print("\nREAL SOLANA MAINNET. Automatic swaps can permanently lose your entire balance.")
    print(f"Initial budget up to ${BUDGET:.2f} total, including at least 0.01 SOL for fees and rent.")
    print("One session only, no transfers or leverage. New buys require 10 of 12 votes,")
    print("both risk approvals and at most three open positions.")
    print(f"Minimum purchase ${MIN_ENTRY:.2f}. Total cost including fees and account rent cannot exceed")
    print(f"${MAX_ENTRY:.2f} or 10% of managed equity, whichever is lower.")
    print("Stops depend on available quotes and liquidity. Fees can apply even on failure.")
    print(f"Below ${FLOOR:.2f} all swaps pause for at least 24 hours by default.")
    print("You can allow hard and trailing stops to sell during a drawdown for this")
    print("session only. Buys and take-profits stay blocked until the pause ends.")
    print("Withdrawals reduce managed equity and can trigger the pause.")
    print("Later deposits cannot raise the budget or clear a drawdown.")
    print("Stay online and keep this window open for exits. Ctrl+C stops NEW submissions.")
    print("Closing this window does not close positions. Use a dedicated wallet only.")
    flag = state / "DISARM"
    require(not stop_requested(state), "Stop signal received before authorization")
    phrase, stops = "ARM " + owner[-6:], "ARM STOPS " + owner[-6:]
    try:
        print("To authorize automatic swaps with the full pause, type")
        print(phrase)
        print("To authorize automatic swaps with protective stops during the pause, type")
        print(stops)
        answer = input("Enter your chosen ARM phrase exactly or press Enter to cancel > ")
        require(answer in (phrase, stops), "Cancelled. No automatic swaps authorized.")
        require(not stop_requested(state), "Stop signal received during authorization")
        return answer == stops
    except BaseException:
        flag.touch()
        raise


async def operate(state: Path, command: str):
    market = command == "arm-market"
    balance_mode = market or command == "arm-balance"
    if balance_mode:
        command = "arm"
    root = local_folder()
    state.mkdir(exist_ok=True, parents=True)
    require(command in ("arm", "balance", "reconcile", "gas"), "Unknown wallet command")
    require((root / "wallet.json").is_file(), "No wallet. Run Wallet Setup first.")
    lock = nullcontext() if command == "balance" else exclusive(state / "execution.lock")
    window = _arm_window(state, root) if command == "arm" else nullcontext()
    with exclusive(root / "session.lock"), lock, window as monitor:
        signer = unlock(root)
        owner = str(signer.pubkey())
        async with httpx.AsyncClient(timeout=7, follow_redirects=False, trust_env=False) as client:
            rpc = Rpc(client, os.getenv("SOLANA_RPC_URL", "").strip() or PUBLIC_RPC)
            require(await rpc.mainnet(), "The RPC provider did not verify Solana mainnet")
            if command == "balance":
                b, rates = await read_together(rpc.balances(owner), reference_prices(client))
                _summary(owner, b, *rates)
                return
            async with MarketFeeds() as feeds:
                session = Session(state, root, signer, rpc, feeds)
                if session.journal.pending:
                    status = await session.journal.reconcile(rpc, session.book)
                    if status == "pending" and command == "reconcile":
                        print("Unresolved transaction", session.journal.pending["signature"])
                        if input("After checking the signature, type CHECK EXPIRY to verify an expired order > ") == "CHECK EXPIRY":
                            status = await session.journal.resolve_expired(rpc)
                    print("Receipt status", status)
                    require(status != "pending", "Receipt not finalized. Further orders are locked.")
                    if command == "reconcile" or status == "failed":
                        session.publish("Receipt checked. Automatic swaps are off.")
                        return
                if command == "reconcile":
                    print("No outstanding transaction.")
                    return
                if command == "gas":
                    require(session.book.snapshot()["funded"], "There is no established gas reserve yet")
                    view = await session.observe()
                    print("Cover restored SOL fees by setting aside an equal USD amount of trading cash.")
                    print("No swap or transfer will occur. This accounting adjustment is permanent.")
                    require(input("Type REALLOCATE to continue > ") == "REALLOCATE", "Cancelled")
                    view = await session.observe()
                    view = session.book.reallocate_gas(session.balances, view["sol_price"], time.time())
                    print("Updated spendable USDC", view["cash"])
                    session.publish("Gas reserve updated. Swaps remain off.")
                    return
                require(locked(state / "supervisor.lock"), "Open Pip before starting automatic swaps")
                try:
                    prior = session.book.snapshot()
                    first = not prior["funded"]
                    require(not market or not first, "Market strategy requires an existing funded balance profile.")
                    chosen = BALANCE if balance_mode else FIXED
                    require(first or prior.get("risk_mode", FIXED) == chosen,
                            "This wallet already has a different profile. Use its original choice.")
                    initial_mode = BALANCE if first and balance_mode else None
                    view = await session.observe(preview_initial=first, funding_mode=initial_mode)
                    reviewed = _balance_terms(view) if initial_mode == BALANCE else None
                    expected = session.balances["usdc"], session.balances["lamports"]
                    _summary(owner, session.balances, view["sol_price"], session.usdc)
                    if not first:
                        _managed_summary(view, session.balances)
                        session.publish("Wallet verified. Automatic swaps are off.")
                    require(view["funded"], "The net balance is ineligible for a minimum purchase."
                            if balance_mode else
                            f"Initial USDC and SOL must total ${FLOOR:.2f} to ${BUDGET:.2f} "
                            f"with at least ${MIN_ENTRY:.2f} in USDC and 0.01 SOL.")
                    require(view["lamports"] >= 1_050_000, "Insufficient managed SOL for network fees.")
                    require(not stop_requested(root) and not stop_requested(state),
                            "Stop signal received during wallet verification")
                    session.monitor = monitor
                    if monitor != monitor_identity(state):
                        raise MonitorLost("Scanner restarted during wallet verification", category="restart")
                    if balance_mode:
                        if market:
                            balance_consent(owner, state, view, market=True)
                            session.market = True
                        else:
                            balance_consent(owner, state, view)
                        session.book.protective_stops = False
                    else:
                        session.book.protective_stops = local_consent(owner, state) is True
                    require(not stop_requested(root), "New stop received")
                    with exclusive(state / "active.lock"):
                        check_scanner(state, entry=False)
                        if session.monitor != monitor_identity(state):
                            raise MonitorLost("Scanner restarted during authorization", category="restart")
                        # A deposit or withdrawal while the prompt was open
                        # always requires a new review, including on restart.
                        view = await session.observe(expected=expected, funding_mode=initial_mode,
                                                     reviewed=reviewed)
                        require(view["funded"] and view.get("risk_mode", FIXED) == chosen,
                                "Initial funding is outside the permitted profile")
                        session.enabled_at = time.time()
                        session._check_session()
                        await session.run()
                finally:
                    enabled = session.enabled_at is not None
                    session.enabled_at = None
                    session.book.protective_stops = False
                    session.publish(_close_notice(sys.exc_info()[1], enabled=enabled,
                                                  pending=bool(session.journal.pending)))


def wallet_command(state: Path, command: str) -> int:
    """Only this foreground CLI can create, unlock or authorize a wallet."""
    from live import vault
    offline = {"setup-wallet": vault.setup, "backup": vault.backup,
               "verify-backup": vault.verify_backup, "restore-wallet": vault.restore}
    try:
        if command in offline:
            offline[command](local_folder())
        elif command == "disarm":
            disarm(state)
        else:
            asyncio.run(operate(state, command))
        return 0
    except (EOFError, KeyboardInterrupt):
        print("Stopped. A submitted transaction can still settle.")
    except (Blocked, VaultError, IncompatibleBudget) as exc:
        print(str(exc))
    except Exception as exc:
        # Avoid printing RPC URLs or stack frames in a signing session.
        print("Wallet session stopped. Check the local account, order record and RPC.",
              type(exc).__name__)
    return 1
