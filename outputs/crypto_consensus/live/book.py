"""Owner-bound mainnet ledger. Only finalized receipts move a managed lot.

The caller owns the account lock and verifies RPC ownership, signatures and
order/receipt correspondence. Reconcile any pending receipt before observing
post-trade balances. Supply only fresh spot prices. No network or signing here.
"""
from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager
from copy import deepcopy
from decimal import Decimal, ROUND_CEILING, localcontext
from os import fsync
from pathlib import Path

from core.limits import BALANCE, BUDGET, FIXED, FLOOR, MAX_ENTRY, MIN_ENTRY, balance_limits
from core.storage import write
from live.rpc import TOKEN_2022, TOKEN_PROGRAM, USDC

MICRO, LAMPORTS = 1_000_000, 1_000_000_000
FRESH = 30
DAY, COOLDOWN, MAX_OPEN = 86_400, 300, 3
# Additional bounds for the two permitted associated account creations and
# the network fee. The execution layer checks the exact expected native delta.
MAX_FEE, MAX_RENT = 1_000_000, 5_000_000
INITIAL_GAS, MAX_GAS = 10_000_000, 30_000_000
TP1, TP2 = "TAKE_PROFIT_1", "TAKE_PROFIT_2"
STOPS = ("HARD_STOP", "TRAILING_STOP")
D = Decimal
U64 = (1 << 64) - 1
_DEBITS = {"external_debits_usd": "0", "external_usdc_raw": 0,
           "external_lamports": 0, "last_external_debit": None}


class IncompatibleBudget(ValueError):
    """The original funding of this wallet is outside the installed limits."""


@contextmanager
def _precise():
    with localcontext(prec=96):
        yield


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _uint(value, maximum=U64):
    _require(type(value) is int and 0 <= value <= maximum, "Invalid raw amount or slot")
    return value


def _name(value):
    return isinstance(value, str) and 0 < len(value) <= 128 and value.isprintable() and bool(value.strip())


def _positive(value):
    return type(value) in (float, int) and 1e-30 <= value <= 1e30


def _time(value):
    return type(value) in (float, int) and 0 <= value <= 1e11


def _digest(data):
    payload = json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _economic_receipt(receipt):
    # An RPC may omit optional block time. Original SPL-only releases had
    # implicit token program IDs. Neither changes the economic transaction.
    normalized = dict(receipt)
    normalized.pop("blockTime", None)
    if all(p == TOKEN_PROGRAM for p in normalized.get("programs", {}).values()):
        normalized.pop("programs", None)
    return normalized


def _initial(owner):
    return {
        "version": 3, "owner": owner, "chain": "solana-mainnet", "funded": False, "risk_mode": FIXED,
        "capital": "0", "usdc": 0, "lamports": 0, "sol_price": "0", "at": 0, "slot": 0, "slot_at": 0,
        "usdc_price": "1", "gas_allowance": 0, "retired_usdc": 0, "last_gas": None,
        "realized": "0", "halt_until": 0, "lots": {}, "cooldown": {}, "receipts": {},
        "history": [], "equity_curve": [], "quoted": None, **_DEBITS,
    }


def _cost(lot):
    return D(lot["basis"]) * lot["raw"] / lot["original"]


def _value(lot):
    return D(lot["price"]) * lot["raw"] / (10 ** lot["decimals"])


def _signal(lot):
    value, cost = _value(lot), _cost(lot)
    if value <= cost * D(".85"):
        return "HARD_STOP"
    if lot["tier"] and D(lot["price"]) <= D(lot["high"]) * D(".9"):
        return "TRAILING_STOP"
    if not lot["tier"] and value >= cost * D("1.2"):
        return TP1
    if lot["tier"] == 1 and value >= cost * D("1.4"):
        return TP2
    return None


def _exit_units(lot, action):
    return lot["raw"] if action in STOPS else max(1, lot["raw"] // 2)


def _cash_value(state):
    return D(state["usdc"]) * D(state["usdc_price"]) / MICRO


def _equity(state):
    reserve = D(state["sol_price"]) * state["lamports"] / LAMPORTS
    return _cash_value(state) + reserve + sum(map(_value, state["lots"].values()))


def _limits(state):
    """Only the confirmed initial principal determines the account's limits."""
    if state["risk_mode"] == BALANCE:
        limits = balance_limits(state["capital"])
        return limits.floor, limits.min_entry, limits.max_entry
    _require(state["risk_mode"] == FIXED, "Invalid account risk mode")
    return FLOOR, MIN_ENTRY, MAX_ENTRY


def _funding_view(state):
    return {"funded": state["funded"], "risk_mode": state["risk_mode"],
            "capital": float(state["capital"]), "capital_exact": state["capital"]}


def _ticket(state, debit, fees=D(0)):
    # Both the actual USD value and the nominal USDC number must be in bounds.
    _, minimum, maximum = _limits(state)
    usd = debit * D(state["usdc_price"])
    total = max(debit, usd) + fees
    return (min(debit, usd) >= minimum and fees >= 0
            and total <= maximum and total * 10 <= _equity(state)
            and debit * MICRO <= state["usdc"] and debit * MICRO == int(debit * MICRO))


def _breaker(state, now, fresh):
    if not state["funded"] or now < state["halt_until"]:
        return
    if state["risk_mode"] == BALANCE:
        # A prior pause is never cleared by changing a profile.
        _require(state["halt_until"] == 0, "Unexpected account pause")
        return
    if _equity(state) < FLOOR:
        state["halt_until"] = now + DAY
    elif fresh:
        state["halt_until"] = 0


def _totals(state):
    equity = _equity(state)
    debits = D(state["external_debits_usd"])
    pnl = equity + debits - D(state["capital"]) if state["funded"] else D(0)
    return {"equity": float(equity), "realized": float(state["realized"]),
            "external_debits_usd": float(debits), "trading_pnl": float(pnl),
            "unrealized": float(pnl - D(state["realized"]))}


def _track_outflow(state, usdc, lamports, now):
    """Separate unexplained reductions from trades after receipt reconciliation.

    Net withdrawals above the managed balance are invisible to this book, as
    are deposits. Only the portion that reduces tracked units is marked here.
    A change between observations is not proof of a particular transfer.
    """
    cash = max(0, state["usdc"] - usdc)
    sol = max(0, state["lamports"] - lamports)
    if cash or sol:
        amount = D(state["usdc_price"]) * cash / MICRO + D(state["sol_price"]) * sol / LAMPORTS
        state["external_debits_usd"] = str(D(state["external_debits_usd"]) + amount)
        state["external_usdc_raw"] += cash
        state["external_lamports"] += sol
        state["last_external_debit"] = dict(at=now, usd=float(amount), usdc_raw=cash, lamports=sol)


def _validate(state, owner):
    _require(isinstance(state, dict) and state.keys() == _initial(owner).keys()
             and type(state["version"]) is int and state["version"] == 3 and state["owner"] == owner
             and state["chain"] == "solana-mainnet", "Invalid owner or ledger format")
    for key in ("slot", "usdc", "lamports", "retired_usdc"):
        _uint(state[key])
    _uint(state["gas_allowance"], MAX_GAS)
    _require(D(".995") <= D(state["usdc_price"]) <= D("1.005"), "Invalid settlement price")
    _require(type(state["funded"]) is bool and _time(state["at"]) and _time(state["halt_until"])
             and _time(state["slot_at"]) and state["slot_at"] <= state["at"]
             and 0 < D(state["sol_price"]) <= D("1e30") and D(state["realized"]).is_finite()
             and state["risk_mode"] in (FIXED, BALANCE)
             and type(state["capital"]) is str and 0 < len(state["capital"]) <= 128
             and D(state["capital"]).is_finite() and str(D(state["capital"])) == state["capital"],
             "Invalid account values")
    if not state["funded"]:
        # A never-funded book may contain observed balances, never prior trading activity.
        _require(state["risk_mode"] == FIXED and state["capital"] == "0" and D(state["realized"]) == 0
                 and not any(state[k] for k in ("lots", "history", "receipts", "cooldown", "equity_curve",
                                                "halt_until", "gas_allowance", "last_gas", "retired_usdc")),
                 "Inconsistent unfunded account")
    elif state["risk_mode"] == BALANCE:
        _require(0 < D(state["capital"]) <= BUDGET and state["halt_until"] == 0
                 and state["gas_allowance"] >= INITIAL_GAS, "Invalid balance-based account")
    else:
        _require(FLOOR <= D(state["capital"]) <= BUDGET, "Invalid fixed account")
    _, minimum, maximum = _limits(state)
    cash = _uint(state["external_usdc_raw"], U64**2)
    sol = _uint(state["external_lamports"], U64**2)
    last = state["last_external_debit"]
    total = state["external_debits_usd"]
    _require(isinstance(total, str) and 0 <= D(total) <= D("1e70"), "Invalid external debit total")
    if cash or sol:
        _require(state["funded"] and isinstance(last, dict)
                 and set(last) == {"at", "usd", "usdc_raw", "lamports"}
                 and _time(last["at"]) and last["at"] <= state["at"]
                 and type(last["usd"]) in (float, int) and 0 < last["usd"] <= float(total)
                 and _uint(last["usdc_raw"]) <= cash and _uint(last["lamports"]) <= sol
                 and last["usdc_raw"] + last["lamports"] > 0, "Invalid external debit")
    else:
        _require(last is None and D(total) == 0, "External debits do not balance")
    _require(isinstance(state["lots"], dict) and len(state["lots"]) <= MAX_OPEN
             and isinstance(state["receipts"], dict) and isinstance(state["cooldown"], dict)
             and all(_time(t) for t in state["cooldown"].values())
             and all(isinstance(state[k], list) and len(state[k]) <= 256
                     for k in ("history", "equity_curve")), "Invalid saved ledger")
    quoted = state["quoted"]
    _require(quoted is None or (isinstance(quoted, list) and len(quoted) <= MAX_OPEN
                               and set(quoted) <= state["lots"].keys()), "Invalid saved mark set")
    for mint, lot in state["lots"].items():
        _require(_name(mint) and mint != USDC and _name(lot["symbol"])
                 and lot.get("program", TOKEN_PROGRAM) in (TOKEN_PROGRAM, TOKEN_2022)
                 and 0 < _uint(lot["raw"]) <= _uint(lot["original"])
                 and D(lot["high"]) >= D(lot["price"]) > 0
                 and D(lot["entry"]) > 0 and minimum <= D(lot["basis"]) <= maximum
                 and _time(lot["quote_at"]), "Invalid position")
        _uint(lot["decimals"], 18)
        _uint(lot["rent"])
        _uint(lot["tier"], 2)


class Book:
    """One strategy on one dedicated account. Restart requires fresh observations."""

    def __init__(self, path: Path, owner: str):
        _require(_name(owner), "Missing wallet owner")
        self.path, self.owner = Path(path), owner
        self._marker = self.path.with_name(self.path.name + ".created")
        self._identity = {"version": 1, "chain": "solana-mainnet", "owner": owner}
        self._state, self._version = _initial(owner), None
        self._occupied = set()
        # Authority exists only in a locally unlocked foreground session. It
        # is never restored from the ledger, a dashboard snapshot or an env var.
        self.protective_stops = False
        self._invalidate()
        if self._established():
            state = self._load()
            self._state, self._version = state, _digest(state)

    def _invalidate(self):
        self._observed = None
        self._fresh = set()
        self._balance_digest = None

    def _established(self):
        _require(not self.path.is_symlink() and not self._marker.is_symlink(), "Ledger links refused")
        present = self.path.exists()
        _require(self._marker.exists() == present, "Established account or identity marker missing")
        return present

    def _expected_marker(self, state):
        # Existing fixed accounts always keep the original owner-only marker.
        # A separately confirmed balance account binds its initial principal
        # to both records, so replacing either record alone fails closed.
        if state["risk_mode"] == BALANCE:
            return {**self._identity, "version": 2, "risk_mode": BALANCE, "capital": state["capital"]}
        return self._identity

    def _assert_current(self):
        version = _digest(self._load()) if self._established() else None
        _require(version == self._version, "Account changed on disk. Reconcile before trading.")

    def sync(self):
        """Persist and re-read the owner and ledger at order boundaries."""
        _require(self._version is not None, "No established account to sync")
        self._assert_current()
        for path in (self._marker, self.path):
            with path.open("r+b") as handle:
                fsync(handle.fileno())
        self._assert_current()

    def _load(self):
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            _require(isinstance(payload, dict) and payload.keys() == {"state", "checksum"},
                     "Damaged account file")
            state = payload["state"]
            _require(isinstance(state, dict) and _digest(state) == payload["checksum"]
                     and type(state.get("version")) is int, "Damaged account file")
            # Authenticate the exact original schema first. No earlier version
            # allowed opting out of the account pause. Migrate only in memory.
            if state["version"] in (1, 2):
                keys = _initial(self.owner).keys() - {"risk_mode"}
                if state["version"] == 1:
                    # No historical attribution for external transfers.
                    keys -= _DEBITS.keys()
                _require(state.keys() == keys, "Invalid prior account format")
                if state["version"] == 1:
                    state.update(_DEBITS)
                state.update(version=3, risk_mode=FIXED)
            # Never resize a previously funded ledger, even after a withdrawal.
            # Preserve all receipts and the original ownership marker for review.
            if (state["funded"] is True and state["risk_mode"] == FIXED
                    and not FLOOR <= D(state["capital"]) <= BUDGET):
                raise IncompatibleBudget(
                    f"Existing account was funded outside ${FLOOR:.2f}–${BUDGET:.2f}. "
                    "Trading is disabled. Keep its ledger and reconcile the account.")
            _validate(state, self.owner)
            marker = json.loads(self._marker.read_text(encoding="utf-8"))
            _require(isinstance(marker, dict) and type(marker.get("version")) is int
                     and marker == self._expected_marker(state), "Mainnet account marker mismatch")
            return state
        except IncompatibleBudget:
            raise
        except (ArithmeticError, ValueError, KeyError, TypeError, OverflowError, RecursionError) as exc:
            raise ValueError("Damaged or mismatched mainnet ledger. Reconcile before trading.") from exc

    def _commit(self, state, now):
        if self._state["funded"]:
            _require(state["funded"] and state["risk_mode"] == self._state["risk_mode"]
                     and state["capital"] == self._state["capital"], "Initial funding cannot be changed")
        state["at"] = now
        if state["funded"]:
            state["equity_curve"].append({"at": now, **_totals(state)})
            del state["equity_curve"][:-256]
        _validate(state, self.owner)
        self._assert_current()
        checksum = _digest(state)
        first_funding = state["funded"] and not self._state["funded"]
        sync_risk = (self._version is None or first_funding or state["halt_until"] != self._state["halt_until"]
                     or state["external_debits_usd"] != self._state["external_debits_usd"]
                     or state["last_gas"] != self._state["last_gas"])
        if self._version is None or (first_funding and state["risk_mode"] == BALANCE):
            # On interrupted initialization fail closed, never silently create
            # a second account from a wallet missing its original trade history.
            write(self._marker, self._expected_marker(state))
        write(self.path, {"state": state, "checksum": checksum})
        self._state, self._version = state, checksum
        if sync_risk:
            self.sync()

    @property
    def slot_at(self):
        """Time the wallet last advanced to a new verified slot."""
        return self._state["slot_at"]

    def held(self) -> list[str]:
        return list(self._state["lots"])

    @_precise()
    def snapshot(self) -> dict:
        s = self._state
        positions = []
        for mint, lot in s["lots"].items():
            value, cost = _value(lot), _cost(lot)
            positions.append({
                "mint": mint, "symbol": lot["symbol"], "raw": lot["raw"], "decimals": lot["decimals"],
                "program": lot.get("program", TOKEN_PROGRAM),
                "qty": float(D(lot["raw"]) / 10 ** lot["decimals"]), "cost": float(cost),
                "entry": float(lot["entry"]), "price": float(lot["price"]), "high": float(lot["high"]),
                "value": float(value), "pnl": float(value - cost), "tier": lot["tier"],
                "quote_at": lot["quote_at"], "stale": mint not in self._fresh,
            })
        return {
            "mode": "live", "execution": "real", "budget": float(BUDGET),
            **_funding_view(s),
            "at": s["at"], "slot": s["slot"], "cash": float(D(s["usdc"]) / MICRO), "usdc_raw": s["usdc"],
            "cash_usd": float(_cash_value(s)), "usdc_price": float(s["usdc_price"]),
            "gas_allowance": s["gas_allowance"], "retired_usdc_raw": s["retired_usdc"],
            "last_gas": deepcopy(s["last_gas"]),
            "external_usdc_raw": s["external_usdc_raw"], "external_lamports": s["external_lamports"],
            "last_external_debit": deepcopy(s["last_external_debit"]),
            "lamports": s["lamports"], "sol_price": float(s["sol_price"]), "positions": positions,
            **_totals(s), "halt_until": s["halt_until"], "history": deepcopy(s["history"]),
            "equity_curve": deepcopy(s["equity_curve"]), "stale": [p["mint"] for p in positions if p["stale"]],
        }

    @_precise()
    def observe(self, balances: dict, prices: dict[str, float], now: float, *,
                sol_price: float, usdc_price: float = 1.0, preview_initial: bool = False,
                funding_mode: str | None = None) -> dict:
        """Choose risk controls only during the first local funding review.

        A preview never establishes an account. The caller must explicitly
        repeat the reviewed mode on first commit, then omit it forever.
        """
        self._invalidate()
        _require(type(preview_initial) is bool, "Invalid funding preview")
        if funding_mode is not None:
            _require(type(funding_mode) is str and funding_mode in (FIXED, BALANCE),
                     "Invalid funding mode")
            _require(not self._state["funded"], "Initial funding has already been recorded")
        if preview_initial:
            _require(not self._state["funded"], "Initial funding has already been recorded")
        s = deepcopy(self._state)
        _require(_time(now) and now >= s["at"] and _positive(sol_price), "Clock or SOL mark unavailable")
        _require(_positive(usdc_price) and .995 <= usdc_price <= 1.005, "Unreliable USDC/USD mark")
        _require(isinstance(balances, dict) and isinstance(prices, dict)
                 and balances.get("owner", self.owner) == self.owner, "Unexpected account")
        slot, usdc, lamports = (_uint(balances.get(k)) for k in ("slot", "usdc", "lamports"))
        tokens = balances.get("tokens")
        _require(slot > 0 and slot >= s["slot"] and isinstance(tokens, dict), "Stale or incomplete balances")
        if slot > s["slot"]:
            s["slot_at"] = now
        _require(now - s["slot_at"] <= FRESH, "RPC balance slot is not advancing")
        _require(all(_name(m) and isinstance(t, dict) for m, t in tokens.items()), "Malformed token balances")
        quarantined = balances.get("quarantined", {})
        _require(isinstance(quarantined, dict)
                 and all(_name(a) and _name(m) for a, m in quarantined.items())
                 and not set(quarantined.values()).intersection({USDC, *s["lots"]}),
                 "Unexpected or quarantined managed balance")
        occupied = {mint for mint, row in tokens.items() if _uint(row.get("raw"))}
        occupied.update(quarantined.values())
        if USDC in tokens:
            row = tokens[USDC]
            _require(row["raw"] == usdc and _uint(row.get("decimals")) == 6
                     and row.get("program", TOKEN_PROGRAM) == TOKEN_PROGRAM, "Inconsistent USDC account")
        balance_digest = _digest(balances)
        s.update(slot=slot, sol_price=str(sol_price), usdc_price=str(usdc_price))
        if not s["funded"]:
            s.update(usdc=usdc, lamports=lamports)
            initial = _equity(s)
            nominal = D(usdc) / MICRO + D(str(sol_price)) * lamports / LAMPORTS
            _require(max(initial, nominal) <= BUDGET,
                     f"Initial funding including SOL exceeds ${BUDGET:.2f}")
            if funding_mode == BALANCE:
                _require(s["halt_until"] == 0, "Existing account pause")
                if lamports < INITIAL_GAS:
                    raise IncompatibleBudget("Initial funding needs at least 0.01 SOL")
                try:
                    limits = balance_limits(initial)
                except ValueError as exc:
                    raise IncompatibleBudget("No valid purchase size for this starting value") from exc
                if min(_cash_value(s), D(usdc) / MICRO) < limits.min_entry:
                    raise IncompatibleBudget(
                        f"Insufficient USDC. The first purchase needs at least ${limits.min_entry:.2f} "
                        "in USDC at both face value and market price.")
                s.update(funded=True, capital=str(initial), risk_mode=BALANCE,
                         gas_allowance=min(lamports, MAX_GAS))
            elif (min(initial, nominal) >= FLOOR and min(_cash_value(s), D(usdc) / MICRO) >= MIN_ENTRY
                  and lamports >= INITIAL_GAS):
                s.update(funded=True, capital=str(initial), gas_allowance=min(lamports, MAX_GAS))
        else:
            # Received transfers cannot manufacture profit, restore a loss, or
            # clear a drawdown. External debits reduce actual spendable equity.
            _track_outflow(s, usdc, lamports, now)
            s.update(usdc=min(usdc, s["usdc"]), lamports=min(lamports, s["lamports"]))
            # USDC excluded for restored fees is never credited on a refresh.
            s["retired_usdc"] = min(s["retired_usdc"], usdc - s["usdc"])
        fresh = set()
        for mint, lot in s["lots"].items():
            token = tokens.get(mint)
            _require(isinstance(token, dict) and _uint(token.get("raw")) == lot["raw"]
                     and token.get("program", TOKEN_PROGRAM) == lot.get("program", TOKEN_PROGRAM)
                     and _uint(token.get("decimals"), 18) == lot["decimals"], "Managed balance mismatch")
            price = prices.get(mint)
            if _positive(price):
                fresh.add(mint)
                lot.update(price=str(price), high=str(max(D(lot["high"]), D(str(price)))), quote_at=now)
        s["cooldown"] = {m: until for m, until in s["cooldown"].items() if until > now}
        # Persist the pre-order trigger set for delayed or restarted receipt
        # reconciliation. It never substitutes for fresh marks on a new order.
        s["quoted"] = sorted(fresh)
        _breaker(s, now, fresh == s["lots"].keys())
        if preview_initial:
            # Confirm eligibility without establishing a ledger, refreshing
            # trading authority or latching a partial first deposit on cancel.
            return {**_funding_view(s), "budget": float(BUDGET), "halt_until": s["halt_until"],
                    "lamports": lamports, "sol_price": sol_price, "usdc_price": usdc_price,
                    "cash": float(D(usdc) / MICRO), "usdc_raw": usdc, "cash_usd": float(_cash_value(s)),
                    "equity": float(_equity(s)), "preview": True}
        self._commit(s, now)
        self._observed, self._occupied, self._fresh = now, occupied, fresh
        self._balance_digest = balance_digest
        return self.snapshot()

    @_precise()
    def reallocate_gas(self, balances: dict, sol_price: float, now: float) -> dict:
        """Manual accounting only, never a transfer. The caller holds the order lock.

        Observe current balances and rates first and resolve pending orders.
        An external SOL payment becomes spendable only by removing at least its
        USD value from the USDC budget. The removed cash stays outside trading.
        """
        s = deepcopy(self._state)
        floor, _, _ = _limits(s)
        _require(s["funded"] and not s["halt_until"] and _equity(s) >= floor
                 and _time(now) and self._observed is not None and 0 <= now - self._observed <= FRESH
                 and now - s["slot_at"] <= FRESH and self._fresh == s["lots"].keys(),
                 "Fresh funded and unfrozen account required")
        _require(_positive(sol_price) and D(str(sol_price)) == D(s["sol_price"])
                 and isinstance(balances, dict) and balances.get("owner", self.owner) == self.owner
                 and _uint(balances.get("slot")) == s["slot"]
                 and _uint(balances.get("usdc")) == s["usdc"] + s["retired_usdc"]
                 and _digest(balances) == self._balance_digest,
                 "Account, token balances or SOL price changed")
        target = _uint(balances.get("lamports"))
        _require(s["lamports"] < target <= s["gas_allowance"] <= MAX_GAS,
                 "Only a positive restoration within the original SOL allowance is permitted")
        extra = target - s["lamports"]
        value = D(extra) * D(s["sol_price"]) / LAMPORTS
        rate = min(D(1), D(s["usdc_price"]))
        debit = int((value * MICRO / rate).to_integral_value(rounding=ROUND_CEILING))
        _require(0 < debit <= s["usdc"], "Insufficient managed USDC for the restored gas")
        before = _equity(s)
        s.update(lamports=target, usdc=s["usdc"] - debit, retired_usdc=s["retired_usdc"] + debit,
                 quoted=None, last_gas={"at": now, "added_lamports": extra, "retired_usdc_raw": debit})
        _require(floor <= _equity(s) <= before, "Allocation would change the risk budget")
        self._invalidate()
        self._commit(s, now)
        return self.snapshot()

    def _ready(self, now, *, for_exit=False):
        s = self._state
        floor, _, _ = _limits(s)
        if not (_time(now) and self._observed is not None and 0 <= now - self._observed <= FRESH
                and now - s["slot_at"] <= FRESH and s["funded"] and s["lamports"] > 0
                and ((not s["halt_until"] and _equity(s) >= floor) or
                     (s["halt_until"] and for_exit and self.protective_stops is True))):
            return False
        self._assert_current()
        return True

    @_precise()
    def can_enter(self, mint: str, amount: float, now: float) -> bool:
        s = self._state
        if not (self._ready(now) and _positive(amount) and _name(mint)
                and mint not in (USDC, self.owner) and mint not in self._occupied
                and mint not in s["lots"] and now >= s["cooldown"].get(mint, 0)
                and len(s["lots"]) < MAX_OPEN and self._fresh == s["lots"].keys()):
            return False
        return _ticket(s, D(str(amount)))

    @_precise()
    def exits(self, now: float) -> list[dict]:
        if not self._ready(now, for_exit=True):
            return []
        orders = []
        for mint, lot in self._state["lots"].items():
            if mint not in self._fresh:
                continue
            action = _signal(lot)
            if action and (not self._state["halt_until"] or action in STOPS):
                orders.append({"mint": mint, "raw": _exit_units(lot, action), "action": action})
        return sorted(orders, key=lambda order: order["action"] not in STOPS)

    @_precise()
    def exit_still_valid(self, req: dict, mark: float, minimum_usdc: int,
                         fee_lamports: int, now: float) -> bool:
        """Recheck an exit and persist any new account drawdown immediately."""
        if (not isinstance(req, dict) or type(req.get("raw")) is not int or not _positive(mark)
                or req not in self.exits(now)):
            return False
        s = self._state
        old = s["lots"][req["mint"]]
        if now <= old["quote_at"]:
            return False
        lot = {**old, "price": str(mark), "high": str(max(D(str(mark)), D(old["high"])))}
        floor, _, _ = _limits(s)
        if not s["halt_until"] and _equity(s) - _value(old) + _value(lot) < floor:
            # This second mark is a real observation. A rebound during the
            # next polling interval must not silently cancel the 24-hour halt.
            halted = deepcopy(s)
            halted["lots"][req["mint"]] = {**lot, "quote_at": now}
            _breaker(halted, now, False)
            self._commit(halted, now)
            self._invalidate()
            return False
        action = _signal(lot)
        if action != req["action"] or _exit_units(lot, action) != req["raw"]:
            return False
        if (type(minimum_usdc) is not int or not 0 < minimum_usdc <= U64
                or type(fee_lamports) is not int or not 0 <= fee_lamports <= s["lamports"]):
            return False
        if action in STOPS:
            # The independent transaction preflight enforces fee and slippage
            # caps. A protective exit is never contingent on profit.
            return True
        proceeds = D(minimum_usdc) * D(s["usdc_price"]) / MICRO
        net = proceeds - D(fee_lamports) * D(s["sol_price"]) / LAMPORTS
        multiple = D("1.2") if action == TP1 else D("1.4")
        return net * lot["original"] >= D(lot["basis"]) * req["raw"] * multiple

    @_precise()
    def apply_failed_fee(self, signature: str, receipt: dict, now: float) -> bool:
        """A finalized failed swap can spend SOL. Never create a buy or sale."""
        self._invalidate()
        _require(_name(signature) and isinstance(receipt, dict) and receipt.get("success") is False
                 and receipt.get("owner", self.owner) == self.owner
                 and receipt.get("signature", signature) == signature
                 and isinstance(receipt.get("deltas"), dict)
                 and all(type(q) is int and q == 0 for q in receipt["deltas"].values())
                 and isinstance(receipt.get("programs", {}), dict), "Unexpected failed swap")
        fee = _uint(receipt.get("fee"), MAX_FEE)
        _require(fee > 0 and type(receipt.get("lamports_delta")) is int
                 and receipt["lamports_delta"] == -fee, "Unexpected failed swap fee")
        fingerprint = _digest(["failed_fee", _economic_receipt(receipt)])
        s = deepcopy(self._state)
        if signature in s["receipts"]:
            _require(s["receipts"][signature] == fingerprint, "Conflicting duplicate receipt")
            self._assert_current()
            return False
        _require(s["funded"] and s["lamports"] >= fee and s["quoted"] is not None
                 and _time(now) and now >= s["at"] and _uint(receipt.get("slot")) >= s["slot"],
                 "Unfunded, unmarked or stale failed receipt")
        if receipt["slot"] > s["slot"]:
            s["slot_at"] = now
        fee_usd = D(fee) * D(s["sol_price"]) / LAMPORTS
        s.update(lamports=s["lamports"] - fee, slot=receipt["slot"], quoted=None,
                 realized=str(D(s["realized"]) - fee_usd))
        s["receipts"][signature] = fingerprint
        _breaker(s, now, False)
        self._commit(s, now)
        return True

    @_precise()
    def apply(self, signature: str, mint: str, symbol: str, action: str,
              receipt: dict, now: float, *, halted_stop=False, verified_exit_usd=None) -> bool:
        """Record an authenticated, finalized swap once. No price-based fills."""
        self._invalidate()
        _require(_name(signature) and _name(mint) and mint not in (USDC, self.owner) and _name(symbol)
                 and action in ("BUY", TP1, TP2, *STOPS) and isinstance(receipt, dict)
                 and receipt.get("owner", self.owner) == self.owner and receipt.get("signature", signature) == signature
                 and receipt.get("success") is True, "Invalid finalized swap")
        # This is evidence about a specific already-signed receipt. A restart
        # can reconcile it without enabling future trades under that policy.
        _require(type(halted_stop) is bool and (not halted_stop or action in STOPS),
                 "Invalid drawdown receipt policy")
        _require(verified_exit_usd is None or
                 (action in (TP1, TP2) and _positive(verified_exit_usd)),
                 "Unexpected exit reference")
        programs = receipt.get("programs", {})
        _require(isinstance(programs, dict) and programs.get(USDC, TOKEN_PROGRAM) == TOKEN_PROGRAM
                 and programs.get(mint, TOKEN_PROGRAM) in (TOKEN_PROGRAM, TOKEN_2022),
                 "Unexpected token program")
        program = programs.get(mint, TOKEN_PROGRAM)
        fingerprint = _digest([mint, symbol, action, _economic_receipt(receipt)]
                              + (["halted_stop"] if halted_stop else []))
        s = deepcopy(self._state)
        if signature in s["receipts"]:
            _require(s["receipts"][signature] == fingerprint, "Conflicting duplicate receipt")
            self._assert_current()
            return False
        _require(s["funded"] and bool(s["halt_until"]) == halted_stop and s["quoted"] is not None
                 and _time(now) and now >= s["at"] and _uint(receipt.get("slot")) >= s["slot"],
                 "Unfunded, unmarked or frozen account, or stale receipt")
        deltas, decimals = receipt.get("deltas"), receipt.get("decimals")
        _require(isinstance(deltas, dict) and isinstance(decimals, dict)
                 and all(type(q) is int and abs(q) <= U64 for q in deltas.values())
                 and {m for m, q in deltas.items() if q} == {USDC, mint}
                 and _uint(decimals.get(USDC)) == 6, "Unexpected token transfers")
        native, fee = receipt.get("lamports_delta"), _uint(receipt.get("fee"), MAX_FEE)
        _require(type(native) is int and 0 <= s["lamports"] + native <= U64, "Invalid SOL debit")
        rent = -native - fee
        _require(-MAX_RENT <= rent <= MAX_RENT, "Unexpected account rent or SOL transfer")
        n, cash, units = _uint(decimals.get(mint), 18), deltas[USDC], deltas[mint]
        usdc, sol_delta = D(abs(cash)) / MICRO, D(native) * D(s["sol_price"]) / LAMPORTS
        amount = usdc * D(s["usdc_price"])
        price = amount * (10 ** n) / abs(units)
        pnl = D(0)
        if action == "BUY":
            _require(mint not in s["lots"] and mint not in self._occupied and len(s["lots"]) < MAX_OPEN
                     and units > 0 and cash < 0 and _ticket(s, usdc, -sol_delta)
                     and rent >= 0 and s["lamports"] > 0
                     and set(s["quoted"]) == s["lots"].keys()
                     and now >= s["cooldown"].get(mint, 0), "Unexpected entry")
            s["lots"][mint] = {
                "symbol": symbol, "raw": units, "original": units, "decimals": n, "tier": 0,
                "program": program,
                "basis": str(amount - sol_delta), "rent": rent, "entry": str(price),
                "price": str(price), "high": str(price), "quote_at": now,
            }
        else:
            lot = s["lots"].get(mint)
            _require(lot and lot["decimals"] == n and lot["symbol"] == symbol and cash > 0 and units < 0
                     and lot.get("program", TOKEN_PROGRAM) == program,
                     "Unknown exit")
            _require(mint in s["quoted"] and _signal(lot) == action, "Saved mark does not authorize exit")
            expected = _exit_units(lot, action)
            _require(-units == expected and (rent >= 0 or (-rent <= lot["rent"] and -units == lot["raw"])),
                     "Unexpected exit quantity or SOL refund")
            before = _cost(lot)
            lot["raw"] += units
            pnl = amount + sol_delta - (before - _cost(lot))
            s["realized"] = str(D(s["realized"]) + pnl)
            if lot["raw"]:
                lot["tier"] += 1
                lot["rent"] += rent
                # The preflight price can exceed the original profit trigger.
                # Preserve that observation only after the receipt matches,
                # without advancing the mark time, changing cost or treating
                # this historical peak as a fresh executable price.
                if verified_exit_usd is not None:
                    lot["high"] = str(max(D(lot["high"]), D(str(verified_exit_usd))))
            else:
                del s["lots"][mint]
                s["cooldown"][mint] = now + COOLDOWN
        if receipt["slot"] > s["slot"]:
            s["slot_at"] = now
        s.update(usdc=s["usdc"] + cash, lamports=s["lamports"] + native, slot=receipt["slot"], quoted=None)
        s["receipts"][signature] = fingerprint
        s["history"].append({
            "at": now, "mint": mint, "symbol": symbol, "action": action, "price": float(price),
            "amount": float(amount), "pnl": float(pnl), "signature": signature, "raw": abs(units),
            "usdc_raw": abs(cash), "usdc_price": float(s["usdc_price"]),
            "fee_lamports": fee, "lamports_delta": native, "slot": receipt["slot"],
            "program": program, "halted_stop": halted_stop,
        })
        del s["history"][:-256]
        _breaker(s, now, False)
        self._commit(s, now)
        return True
