"""Mainnet admission policy, shared by quote preparation and the last signing check."""
from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal, ROUND_CEILING, localcontext
from pathlib import Path
from time import time

from agents.common import fresh, number
from agents.strength import MARKET, ORIGINAL, qualified
from core.market_history import verify_history
from agents.proof import MIGRATION_TTL, QUOTE_TTL
from agents.risk import rug_issues
from agents.trade import estimated_round_trip_ok
from core.limits import BALANCE, Limits, limits_for
from core.models import AGENTS, MAX_AGE, Candidate
from core.storage import fingerprint, locked, read
from core.voting_engine import VotingEngine, tally
from core.workers import MAX_SILENCE, live_count
from live.book import TP1, TP2
from live.preflight import FEE_CAP, GAS_RESERVE, RENT_CAP
from live.rpc import TOKEN_2022, TOKEN_PROGRAM, USDC

D = Decimal
MICRO, LAMPORTS = 1_000_000, 1_000_000_000
USD_SOURCES = {"Coinbase", "Kraken"}
TTL = 30


class Blocked(RuntimeError):
    """An intentional, user-readable refusal. Do not include data supplied by feeds."""


class MonitorLost(Blocked):
    """Terminate the current signer rather than trust a replacement monitor."""

    def __init__(self, *args, category=None):
        super().__init__(*args)
        self.category = category


def require(ok, reason):
    if not ok:
        raise Blocked(reason)


@dataclass(frozen=True)
class Intent:
    mint: str
    symbol: str
    action: str
    raw: int
    price: float
    decimals: int | None
    cycle: int = 0
    run: str = ""
    observed_at: float = 0
    audited_pool: str = ""
    token_program: str = ""
    ballot_hash: str = ""

    @property
    def buy(self):
        return self.action == "BUY"

    @property
    def pair(self):
        return (USDC, self.mint) if self.buy else (self.mint, USDC)


def monitor_identity(state: Path, now: float | None = None, *, pulse=None, ages=None) -> tuple | None:
    """Bind the local authorization to one healthy monitor and scanner run.

    Unmanaged fixtures/older scanners have neither guardian metadata nor a
    guardian state file. Once present, a missing or partial pair is a fault.
    """
    pulse = read(state / "supervisor.json") if pulse is None else pulse
    path = state / "guardian.json"
    if ("guardian_pid" not in pulse and "guardian_id" not in pulse
            and not path.exists() and not (state / "guardian.lock").exists()):
        return None
    guard = read(path)
    if now is None:
        now = time()
    identity, run = guard.get("guardian_id"), pulse.get("run_id")
    pids = (guard.get("pid"), guard.get("supervisor_pid"),
            pulse.get("guardian_pid"), pulse.get("pid"))
    if not (guard.get("state") == pulse.get("state") == "running"
            and fresh(guard.get("at"), now, 10) and fresh(pulse.get("at"), now, 10)
            and all(type(p) is int and p > 0 for p in pids)
            and pids[:2] == pids[2:] and pids[0] != pids[1]
            and isinstance(identity, str) and len(identity) == 32
            and all(c in "0123456789abcdef" for c in identity)
            and identity == pulse.get("guardian_id") and isinstance(run, str) and run
            and locked(state / "guardian.lock") and locked(state / "supervisor.lock")):
        # Categorize a refusal only after the original check failed. Never
        # retry here, reuse an older pulse or include its contents in a log.
        if not guard:
            category = "guardian_read"
        elif not pulse:
            category = "supervisor_read"
        elif guard.get("state") != "running" or pulse.get("state") != "running":
            category = "state"
        elif not fresh(guard.get("at"), now, 10):
            category = "guardian_time"
        elif not fresh(pulse.get("at"), now, 10):
            category = "supervisor_time"
        else:
            category = "ownership"
        raise MonitorLost("Monitor interrupted. Restart swaps locally after the scanner recovers.",
                          category=category)
    if ages is not None:
        ages.append((guard["at"], 10))
    return identity, pids[0], pids[1], run


def check_scanner(state: Path, now: float | None = None, *, entry: bool, ages=None) -> dict:
    require(not (state / "STOP").exists() and not (state / "DISARM").exists(),
            "Stopped by local control")
    status, pulse = read(state / "status.json"), read(state / "supervisor.json")
    guarded = monitor_identity(state, now, pulse=pulse, ages=ages)
    if now is None:
        # Date the check after reading both files. If a heartbeat is refreshed
        # mid-read, it cannot falsely look like a clock jump into the future.
        now = time()
    require(pulse.get("state") == "running" and fresh(pulse.get("at"), now, 10)
            and status.get("run_id") and status["run_id"] == pulse.get("run_id")
            and status.get("paper") is False and status.get("mode") == "live",
            "Supervisor check failed")
    if entry:
        if guarded:
            pid = status.get("pid")
            require(type(pid) is int and pid > 0 and type(pulse.get("worker_pid")) is int
                    and pid == pulse["worker_pid"] and pid not in guarded[1:3]
                    and locked(state / "worker.lock"),
                    "Scanner ownership changed since the vote")
        require(status.get("phase") == "watching" and fresh(status.get("at"), now, TTL)
                and (not guarded or pulse.get("online") == len(AGENTS))
                and not status.get("risk_outage") and not status.get("feed_outages")
                and not status.get("fault_streak") and live_count(status.get("workers"), now) == 12
                and all(status.get("sources", {}).get(k) in USD_SOURCES for k in ("SOL", "BTC")),
                "Waiting for 12 healthy voters and fresh USD quotes")
    if ages is not None:
        ages.append((pulse["at"], 10))
        if entry:
            ages.append((status["at"], TTL))
            # A worker clock may lead us slightly. Do not extend its lifetime
            # by counting any of that permitted skew as additional time.
            ages.extend((min(now, status["workers"][name]["heartbeat"]), MAX_SILENCE)
                        for name in AGENTS)
    # Derived from the locked heartbeat pair, never from a scanner-supplied flag.
    return {**status, "_guarded": guarded is not None}


def _profile(view: dict) -> Limits:
    require(isinstance(view, dict), "Missing wallet risk profile")
    try:
        return limits_for(view)
    except (ValueError, TypeError, ArithmeticError):
        raise Blocked("Invalid wallet risk profile") from None


def _entry_rates(view: dict, usdc: float, limits: Limits) -> tuple[Decimal, Decimal, Decimal]:
    require(number(usdc, .995, 1.005), "No reliable settlement rate")
    require(number(view.get("sol_price"), .01, 100_000), "No reliable SOL fee rate")
    require(number(view.get("equity")), "Invalid managed equity")
    require(D(str(view["equity"])) >= limits.floor,
            "New entries are paused by the equity breaker")
    return D(str(view["equity"])), D(str(view["sol_price"])) / LAMPORTS, D(str(usdc))


def _amount(plan_usd: float, view: dict, usdc: float = 1., *, rent: int = RENT_CAP) -> int:
    # Always run the full reserve check first. Only a verified net-balance
    # entry can then use measured two-account rent within the same cap.
    with localcontext(prec=96):
        limits = _profile(view)
        equity, unit_fee, rate = _entry_rates(view, usdc, limits)
        require(type(rent) is int and 0 < rent <= RENT_CAP and
                (rent == RENT_CAP or limits.mode == BALANCE), "Invalid account cost estimate")
        require(number(plan_usd) and limits.min_entry <= D(str(plan_usd)) <= limits.max_entry,
                "Outside approved ticket size")
        cap = min(limits.max_entry, equity / 10)
        maximum_rate = max(D(1), rate)
        floor_units = int((limits.min_entry * MICRO / min(D(1), rate)).to_integral_value(
            rounding=ROUND_CEILING))
        require(floor_units * maximum_rate / MICRO + (FEE_CAP + RENT_CAP) * unit_fee <= cap,
                "No room for the minimum ticket and network costs")
        ceiling = int((cap - (FEE_CAP + rent) * unit_fee) * MICRO / maximum_rate)
        target = int(D(str(plan_usd)) * MICRO / rate)
        return min(ceiling, max(floor_units, target))


async def entry_for(state: Path, book, mint: str, enabled_at: float, now: float | None = None,
                    usdc: float = 1., *, rent_for=None, ages=None, market=False) -> Intent:
    status = check_scanner(state, now, entry=True, ages=ages)
    signals = read(state / "signals.json")
    if now is None:
        now = time()
    require(status["at"] >= enabled_at and status["run_id"] == signals.get("run_id")
            and signals.get("cycle") == status.get("cycle") and fresh(signals.get("at"), now, TTL),
            "Waiting for a vote from this wallet session")
    wallet = status.get("portfolio")
    require(isinstance(wallet, dict) and wallet.get("armed") is True and wallet.get("wallet") == book.owner
            and fresh(wallet.get("as_of"), now, TTL), "Wallet session changed")
    # Never use scanner-supplied sizing authority. Different opening balances
    # can round to the same cent limits, so bind the exact funded amount too.
    view = book.snapshot()
    limits = _profile(view)
    require(_profile(wallet) == limits and view.get("wallet", book.owner) == book.owner
            and wallet.get("funded") is view.get("funded")
            and wallet.get("capital") == view.get("capital")
            and wallet.get("budget") == view.get("budget")
            and (limits.mode != BALANCE or wallet.get("capital_exact") == view.get("capital_exact")),
            "Wallet risk profile changed since the vote")
    rows = [s for s in status["scans"] if s["mint"] == mint]
    tokens = [c for c in signals["candidates"] if c["mint"] == mint]
    require(len(rows) == len(tokens) == 1, "Missing or ambiguous token record")
    scan, data = rows[0], tokens[0]
    # The session chooses this roster locally. A scanner cannot switch it.
    target = MARKET if market else ORIGINAL
    require(type(market) is bool and all(x.get("roster", ORIGINAL) == target for x in (status, signals, scan))
            and wallet.get("entry_strategy", ORIGINAL) == target, "Wallet and scanner strategies differ")
    if market:
        require(limits.mode == BALANCE and wallet.get("authorized") is True and wallet.get("pending") is False
                and wallet.get("funded") is True and fresh(scan.get("market_at"), now, TTL)
                and scan["market_at"] >= enabled_at and scan.get("reference_only") is False,
                "Market roster requires this active funded session")
    require(fingerprint(data) == scan.get("evidence_hash"), "Changed market evidence")
    require(set(data) == set(Candidate.__dataclass_fields__), "Invalid evidence record")
    data["notes"], data["closes"] = tuple(data["notes"]), tuple(data["closes"])
    c = Candidate(**data)
    if status["_guarded"]:
        require((c.token_program == TOKEN_PROGRAM and c.mint_check == "verified")
                or (c.token_program == TOKEN_2022 and c.mint_check == "verified · restricted routes"),
                "A verified token program and finalized mint check are required")
    require(c.source == scan["source"] == "live" and c.mint != USDC
            and c.token_program in ("", TOKEN_PROGRAM, TOKEN_2022)
            and isinstance(c.pair, str) and c.pair
            and c.symbol == scan["symbol"] and c.symbol.isprintable() and c.price == scan["price"]
            and number(c.price, 1e-20) and number(scan["price"], 1e-20) and scan["cycle"] == status["cycle"]
            and fresh(c.observed_at, now, 90) and fresh(c.audit_at, now, 120)
            and fresh(c.macro_at, now, 600) and fresh(scan["at"], now, TTL)
            and enabled_at <= scan["at"] and not rug_issues(c, now),
            "Invalid or expired market evidence")
    require(scan["approved"] is True and scan["entered"] is False and scan["faults"] == []
            and scan["vetoes"] == [] and scan["action"] == "Awaiting wallet checks"
            and len(scan["votes"]) == len(AGENTS), "No eligible approval")
    decision = tally(scan["votes"])
    require(decision.approved and decision.yes == scan["yes"], "Ballot check failed")
    # Recompute independently using the actual wallet. The optional Grok review
    # can only downgrade a ballot and is never called again at the signing stage.
    ballot_hash = ""
    extra = {}
    if market:
        require(qualified(decision), "A required market vote is missing")
        try:
            window = verify_history(state, c, scan, now)
        except (OSError, KeyError, TypeError, ValueError, ArithmeticError, RecursionError):
            raise Blocked("Could not independently verify market history") from None
        extra["market"] = window
        ballot_hash = fingerprint([MARKET, scan["evidence_hash"], scan["market_hash"], scan["votes"]])
    verified, plan = await VotingEngine().evaluate(c, view, now, **extra)
    require(verified.approved and number(scan.get("amount")) and plan.amount == scan["amount"]
            and all(x["vote"] == y["vote"] for x, y in zip(decision.votes, verified.votes)),
            "Market or sizing changed since the vote")
    require(estimated_round_trip_ok(plan, min_entry=limits.min_entry, max_entry=limits.max_entry),
            "Estimated round trip would return less than 95% after fees")
    debit = _amount(plan.amount, view, usdc)
    # Consider a measured reserve only when overhead would truncate an
    # already approved target. Never raise a target to make a route fit.
    if (limits.mode == BALANCE and rent_for is not None
            and D(str(plan.amount)) * MICRO >= (debit + 1) * D(str(usdc))):
        reservation = await rent_for(status["run_id"], scan["cycle"], mint, c.token_program)
        debit = _amount(plan.amount, view, usdc, rent=reservation)
    principal = D(debit) * min(D(1), D(str(usdc))) / MICRO
    require(estimated_round_trip_ok(replace(plan, amount=float(principal)),
                                    min_entry=limits.min_entry, max_entry=limits.max_entry),
            "Smaller ticket would return less than 95% after estimated fees")
    require(book.can_enter(mint, debit / MICRO, now) and not book.exits(now),
            "Entry blocked by account limits or a pending exit")
    if ages is not None:
        # Keep timestamps for this exact ballot in memory only. Optional NO
        # votes cannot make absent social or creator data mandatory.
        ages.extend(((signals["at"], TTL), (wallet["as_of"], TTL), (scan["at"], TTL),
                     (c.observed_at, 90), (c.audit_at, 120), (c.macro_at, 600),
                     (c.flow_at, MAX_AGE), (c.sale_at, MAX_AGE),
                     (c.quote_at, QUOTE_TTL), (c.exit_quote_at, QUOTE_TTL)))
        if c.migration_verified is True:
            ages.append((c.migration_at, MIGRATION_TTL))
        yes = {vote["agent"] for vote in verified.votes if vote["vote"] == "YES"}
        if market:
            # Historical observations were verified at their receipt times.
            # Only the latest live data and this decision can age in flight.
            ages.append((scan["market_at"], TTL))
        else:
            for name, stamp in (("DEV_WATCHER", c.dev_at), ("X_SENTIMENT", c.x_at), ("TG_SCANNER", c.tg_at)):
                if name in yes:
                    ages.append((stamp, MAX_AGE))
    return Intent(mint, c.symbol, "BUY", debit, c.price, None, scan["cycle"],
                  status["run_id"], c.observed_at, audited_pool=c.pair,
                  token_program=c.token_program, ballot_hash=ballot_hash)


def exit_for(book, req: dict, now: float) -> Intent:
    require(isinstance(req, dict) and type(req.get("raw")) is int
            and req in book.exits(now), "No active exit signal")
    trade = next(p for p in book.snapshot()["positions"] if p["mint"] == req["mint"])
    require(fresh(trade["quote_at"], now, TTL) and not trade["stale"], "Exit quote expired")
    return Intent(req["mint"], trade["symbol"], req["action"], req["raw"],
                  trade["price"], trade["decimals"], observed_at=trade["quote_at"],
                  token_program=trade.get("program", ""))


def validate_route_price(order: Intent, decimals: int, minimum: int,
                         quoted: int, reference_usd: float, *, usdc: float = 1.,
                         checking_exit: bool = False):
    require(type(decimals) is int and 0 <= decimals <= 18
            and type(order.raw) is int and 0 < order.raw < 2**64
            and type(minimum) is int and type(quoted) is int
            and 0 < minimum <= quoted < 2**64 and number(reference_usd, 1e-20)
            and number(usdc, .995, 1.005),
            "Invalid quote precision")
    with localcontext(prec=96):
        # Price drift is USD against USD. Convert only the route's settlement
        # units, comparing products so rounding never enlarges the 3% band.
        spot, rate = D(str(reference_usd)), D(str(usdc))
        units = D(10) ** decimals
        if order.buy:
            require(number(order.price, 1e-20)
                    and D(str(order.price)) * D(".97") <= spot <= D(str(order.price)) * D("1.03"),
                    "Entry price moved after voting")
            numerator, denominator = order.raw * rate * units, 1_000_000 * spot
        else:
            numerator, denominator = order.raw * spot * 1_000_000, units * rate
        subject = ("Buy blocked. Exit quote" if checking_exit else
                   "Buy quote" if order.buy else "Sell quote")
        require(numerator * D(".97") <= minimum * denominator
                and quoted * denominator <= numerator * D("1.03"),
                subject + " outside the 3% limit for the market quote.")


def check_debit(book, order: Intent, decimals: int, minimum: int, fee: int, rent: int,
                usdc: float = 1., *, reverse_minimum: int | None = None):
    view = book.snapshot()
    require(type(fee) is int and type(rent) is int and 0 < fee <= FEE_CAP and 0 <= rent <= RENT_CAP
            and type(view.get("lamports")) is int and view["lamports"] - fee - rent >= GAS_RESERVE,
            "Network cost or SOL reserve check failed")
    if order.action in (TP1, TP2):
        # Discretionary sales can create a new wrapped SOL account. Leave room
        # for each unfilled profit tier and a protective exit on every lot.
        # A lot with fewer raw units cannot need more sales than units.
        slots = 0
        matched = False
        for lot in view["positions"]:
            units, tier = lot["raw"], lot["tier"]
            if lot["mint"] == order.mint:
                require(not matched and tier == (0 if order.action == TP1 else 1)
                        and order.raw == max(1, units // 2), "Profit sale changed")
                matched = True
                units -= order.raw
                tier += 1
            slots += min(units, 3 - tier)
        require(matched and view["lamports"] - fee - rent >= GAS_RESERVE + FEE_CAP * slots,
                "Profit sale would use reserved exit fees")
    if order.buy:
        limits = _profile(view)
        require(not view.get("halt_until"), "New entries are paused by the equity breaker")
        # A buy cannot consume the last network fees needed for two profit
        # tiers and a final protective sale of each lot. Unanticipated rent,
        # failures and network outages can still prevent an actual exit.
        count = len(view.get("positions", [])) + 1
        require(count <= 3, "All three position slots are occupied")
        require(view["lamports"] - fee - rent >= GAS_RESERVE + 3 * FEE_CAP * count,
                "New entry would use reserved exit fees")
        require(type(order.raw) is int and limits.min_entry * MICRO <= order.raw <= limits.max_entry * MICRO,
                "Outside approved ticket size")
        require(type(decimals) is int and 0 <= decimals <= 18 and number(order.price, 1e-20)
                and type(minimum) is int and 0 < minimum < 2**64, "Invalid minimum entry output")
        require(type(reverse_minimum) is int and 0 < reverse_minimum < 2**64,
                "Missing minimum output for the immediate return route")
        with localcontext(prec=96):
            equity, unit_fee, rate = _entry_rates(view, usdc, limits)
            principal = D(order.raw) / MICRO
            require(principal * rate >= limits.min_entry, "USD notional below minimum")
            debit = principal * max(D(1), rate)
            cost = debit + (fee + rent) * unit_fee
            require(cost <= min(limits.max_entry, equity / 10), "Entry and fees exceed size limits")

            # Jupiter's reverse route starts at the minimum buy output. Charge
            # the full permitted fee for an immediate sale. Never assume that
            # account rent is recovered, even for an otherwise profitable swap.
            proceeds = D(reverse_minimum) * min(D(1), rate) / MICRO
            require(proceeds - (fee + FEE_CAP) * unit_fee >= debit * D(".95"),
                    "Return route would recover less than 95% after network fees")
            worst = D(minimum) * D(str(order.price)) / D(10)**decimals
            max_mark = principal * min(D(1), rate) * D(".97")
            net_exit = min(worst, max_mark, proceeds) - FEE_CAP * unit_fee
            require(net_exit > cost * D(".85"),
                    "Rent and fees could immediately trigger the 15% hard stop")
            require(equity - cost + net_exit >= limits.floor,
                    "Entry could immediately trip the equity breaker")
