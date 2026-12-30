"""Read the execution session's public account view. Never manufacture a balance."""
from __future__ import annotations

import time
from pathlib import Path

from agents.common import number
from agents.strength import MARKET
from core.limits import BALANCE, BUDGET, FLOOR, limits_for
from core.storage import read, locked, encode


def _valid(data):
    try:
        encode(data)  # Reject NaN or infinite values, including in nested data.
        limits = limits_for(data)
        # Only published principal is capped. Marked positions can appreciate.
        return (isinstance(data, dict) and data.get("budget") == float(BUDGET)
                and (limits.mode == BALANCE or data.get("funded") is not True
                     or number(data.get("capital"), float(FLOOR), float(BUDGET)))
                and isinstance(data.get("wallet"), str) and 1 <= len(data["wallet"]) <= 64
                and number(data.get("cash")) and number(data.get("equity"))
                and number(data.get("halt_until", 0)) and isinstance(data.get("positions"), list)
                and len(data["positions"]) <= 3
                and all(isinstance(p, dict) and isinstance(p.get("mint"), str) and p["mint"]
                        for p in data["positions"])
                and all(isinstance(data.get(k, []), list) for k in ("stale", "history", "equity_curve"))
                and all(isinstance(f, dict) and isinstance(f.get("action"), str)
                        for f in data.get("history", [])))
    except (ArithmeticError, TypeError, ValueError, RecursionError):
        return False


class WatchAccount:
    def __init__(self, state: Path):
        self.state = state

    def held(self):
        # The separate execution session fetches and verifies its own exit quotes.
        return []

    def snapshot(self):
        data = read(self.state / "account-view.json")
        if not _valid(data):
            data = {}
        limits = limits_for(data)
        now = time.time()
        seen = data.get("as_of")
        fresh = type(seen) in (float, int) and -5 <= now - seen <= 30
        current = fresh and locked(self.state / "execution.lock")
        authorized = bool(data.get("authorized") is True and locked(self.state / "execution.lock")
                          and locked(self.state / "active.lock")
                          and not any((self.state / name).exists() for name in ("STOP", "DISARM")))
        active = bool(current and authorized and data.get("armed") is True
                      and data.get("funded") is True and data.get("pending") is False
                      and data["equity"] >= (0 if limits.mode == BALANCE else float(FLOOR))
                      and not data.get("halt_until") and not data.get("stale"))
        view = dict(mode="live", execution="real", equity=None, cash=None, budget=float(BUDGET),
                    realized=None, unrealized=None, positions=[], history=[], halt_until=0,
                    equity_curve=[], stale=[], wallet="", message="Wallet not connected")
        for k in (*view, "as_of", "capital", "capital_exact", "lamports", "funded", "provider", "pending",
                  "cash_usd", "usdc_price", "sol_price", "trading_pnl", "external_debits_usd",
                  "last_external_debit", "external_usdc_raw", "external_lamports"):
            if k in data and k not in ("mode", "execution", "budget"):
                view[k] = data[k]
        if not current and data:
            view["message"] = ("Swaps authorized but balances delayed. Rechecking." if authorized
                               else "Session offline. Last known balances only.")
            view["stale"] = [p["mint"] for p in view["positions"]]
        stops = bool(current and authorized and data.get("halt_policy") == "protective_stops")
        view.update(authorized=authorized, armed=active, connected=current, risk_mode=limits.mode,
                    halt_policy="no_pause" if limits.mode == BALANCE else "protective_stops" if stops else "freeze_all",
                    protective_stops_active=bool(stops and data.get("protective_stops_active") is True
                        and data.get("halt_until") and data.get("funded") is True
                        and data.get("pending") is False and not active))
        if authorized and data.get("entry_strategy") == MARKET and limits.mode == BALANCE:
            view["entry_strategy"] = MARKET
        return view

    def voting_snapshot(self):
        view = self.snapshot()
        if not view["armed"] or view["equity"] is None or view["cash"] is None:
            # This is a maximum notional for screening. It is never a balance or fill.
            view.update(equity=float(BUDGET), cash=float(BUDGET), reference_only=True)
        return view
