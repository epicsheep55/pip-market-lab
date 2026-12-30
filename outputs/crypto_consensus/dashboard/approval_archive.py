"""Small, read-only archive of passed ballots, separate from fills and fresh votes."""
from __future__ import annotations

import json
import threading
import time
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Callable

from agents.common import number
from agents.proof import quote_problem, quoted_costs
from agents.strength import MARKET, ORIGINAL
from core.models import Candidate, Plan
from core.storage import fingerprint
from dashboard.execution_notes import linked_blocks
from dashboard.observations import _MAX_LINE, _price, _segment, _unique

_LIMIT = 32
_SEGMENTS = ("decisions.jsonl", "decisions.1.jsonl", "decisions.2.jsonl", "decisions.3.jsonl")


def _quoted_replay(row: dict) -> dict | None:
    """Reprice the recorded minimums at their own timestamp. No network or wallet."""
    try:
        plan, evidence = row["plan"], row["evidence"]
        if "gas_usd" not in plan or plan["amount"] != row.get("amount"):
            return None
        token, target = Candidate(**evidence), Plan(**plan)
        if (not number(target.gas_usd, 0, .10) or token.quote_usdc_price is None
                or quote_problem(token, target, row["at"])):
            return None
        with localcontext(prec=96):
            debit, net, fees = quoted_costs(token, target)
            gap = (debit - net) * 100 / debit
            return dict(debit_usd=float(debit / 1_000_000), net_usd=float(net / 1_000_000),
                        fees_usd=float(fees / 1_000_000), gap_pct=float(gap),
                        exceeds=net < debit * Decimal(".95"), rate=token.quote_usdc_price)
    except (ValueError, TypeError, ArithmeticError, KeyError, AttributeError, RecursionError):
        return None


def _approved(raw: bytes, project: Callable, now: float, *, capture=None) -> list[tuple]:
    # The writer commits newline-terminated JSON records. Never count a partial tail.
    found = []
    for line in reversed(raw.split(b"\n")[:-1]):
        if b"approval" not in line or len(line) > _MAX_LINE:
            continue
        try:
            row = json.loads(line, object_pairs_hook=_unique)
            if (not isinstance(row, dict) or row.get("event") != "approval"
                    or row.get("approved") is not True or row.get("entered") is not False
                    or row.get("faults") != [] or row.get("vetoes") != []
                    or row.get("roster") not in (ORIGINAL, MARKET)
                    or type(row.get("cycle")) is not int or row["cycle"] < 0
                    or row.get("reference_only") is not False):
                continue
            quote = _price(row, now, row["roster"])
            if not quote or quote.yes is None or not row.get("evidence_hash"):
                continue
            # Recount all twelve votes and apply the original strategy's rules.
            # A raw event label, a claimed score or a plausible price is insufficient.
            view = project(row)
            if (not view or view.get("approved") is not True or view.get("faults") != []
                    or view.get("vote_path", {}).get("watches_only") is not False):
                continue
            view["symbol"] = quote.symbol
            if cost := _quoted_replay(row):
                view["cost_replay"] = cost
            link = None
            if row["roster"] == MARKET:
                # Same identifier already computed in live.admission.entry_for.
                digest = fingerprint([MARKET, row["evidence_hash"], row["market_hash"], row["votes"]])
                link = (digest, row["cycle"])
            if capture is not None:
                capture(row, quote)
            found.append((link, view))
        except (ValueError, TypeError, ArithmeticError, KeyError, AttributeError, RecursionError):
            continue
        if len(found) >= _LIMIT:
            break
    return found


class ApprovalArchive:
    """One cache per dashboard. Never invoked by the wallet, scanner or status poll."""
    def __init__(self, state: Path, project: Callable):
        self.state, self.project = state, project
        self.lock = threading.Lock()
        self.cache = {}

    def rows(self) -> list[dict]:
        with self.lock:
            now = time.time()
            fresh, rows = {}, {}
            for name in _SEGMENTS:
                path = self.state / name
                try:
                    info = path.lstat()
                    if info.st_nlink != 1:
                        continue
                    stamp = (name, info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size)
                    segment = self.cache.get(stamp)
                    if segment is None:
                        raw, _ = _segment(path)
                        segment = _approved(raw, self.project, now)
                    fresh[stamp] = segment
                except OSError:
                    continue
                for link, row in segment:
                    if row["at"] <= now:
                        rows[(row["at"], row["mint"], row["cycle"], row["roster"])] = (link, row)
                if len(rows) >= _LIMIT:
                    break
            self.cache = fresh
            # Refresh diagnostics independently. A refusal can arrive after
            # the decision segment was cached, and the reference stays local.
            blocks = linked_blocks(self.state, now) if rows else {}
            result = []
            references = [item[0] for item in rows.values()]
            for link, row in sorted(rows.values(), key=lambda item: item[1]["at"], reverse=True)[:_LIMIT]:
                note = blocks.get(link)
                if note and references.count(link) == 1 and row["at"] <= note["at"] <= row["at"] + 120:
                    row = dict(row, entry_block=note)
                result.append(row)
            return result
