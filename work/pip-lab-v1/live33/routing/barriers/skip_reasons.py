"""PIP-465. First applicable quote gate on a pair of synthetic snapshots.

No installed modules are imported. Quote-order inputs, sale evidence and
account flags are fixed. Reaching planning never counts as a provider call.
"""

import ast
from collections import Counter
import json
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace


P = run_path(str(Path(__file__).with_name("slow_sibling.py")))
source, definition, require = (P[k] for k in ("source", "definition", "require"))
recent_sale, fresh, MAX_AGE = (P[k] for k in ("recent_sale", "fresh", "MAX_AGE"))
REQUIRED = {"SNIPER_EXEC"}
ENTRY_READY = "ready"


def market_session(book):
    return book["market"]


def trigger(token):
    return token.chart


def rug_issues(token, now):
    return token.risk


def chart_blocks_entry(token, book):
    return ("SNIPER_EXEC" in REQUIRED and token.source == "live"
            and market_session(book) and book.get("mode") == "live"
            and book.get("connected") is True and book.get("armed") is True
            and book.get("pending") is False and book.get("positions") == []
            and not book.get("reference_only") and not book.get("stale")
            and not book.get("halt_until") and token.migration_verified is True
            and trigger(token) != ENTRY_READY)


def first(self, client, token, book, defer, time):
    if token.source == "mock" and self.mode == "mock":
        return "mock"
    if client is None or token.source != "live":
        return "bypass"
    if rug_issues(token, time.time()) or token.migration_verified is False:
        return "safety"
    elif not recent_sale(token, time.time()):
        return "sale"
    elif book.get("halt_until") or book.get("stale") or len(book.get("positions", ())) >= 3:
        return "account"
    elif chart_blocks_entry(token, book):
        return "chart"
    elif defer:
        return "low_vote"
    return "eligible_for_planning"


def verify():
    P["verify_projection"]()
    local = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    pipeline = source("core/pipeline.py")
    cls = definition(pipeline, "Pipeline")

    def tests(fn):
        # Stop before route construction. No plan, parser or price logic.
        for n in fn.body:
            while isinstance(n, ast.If):
                yield ast.dump(n.test)
                n = n.orelse[0] if n.orelse else None

    require(list(tests(definition(cls, "_routes"))) == list(tests(definition(local, "first"))),
            "First applicable quote gates changed")
    require(ast.dump(definition(pipeline, "chart_blocks_entry").body[-1]) ==
            ast.dump(definition(local, "chart_blocks_entry").body[-1]), "Changed chart gate")
    strength = source("agents/strength.py")
    required = P["one"]((s.value for s in strength.body if isinstance(s, ast.Assign)
                         and ast.unparse(s.targets[0]) == "REQUIRED"), "required agents")
    require("SNIPER_EXEC" in ast.literal_eval(required.args[0]), "Chart voter requirement changed")
    assignments = {ast.unparse(n.targets[0]): n.value for n in definition(cls, "process").body
                   if isinstance(n, ast.Assign)}
    require(P["same"](assignments["market"], 'self.watching and self.mode == "live" and market_session(book)')
            and P["same"](assignments["deferred"],
                          "set() if market else deferred_quotes(tokens, book, self.cycle, quote_time)"),
            "Roster deferral branch changed")


def scenario(name, expected, *, market=True, sale=35, flow=0, risk=False, migration=True,
             positions=0, stale=False, chart=True, low=False, client=True, source_type="live"):
    start, end = 1000.0, 1004.125
    token = SimpleNamespace(source=source_type, migration_verified=migration, risk=risk,
                            mint="synthetic", pair="synthetic-pool", creator="synthetic-issuer",
                            seller_wallets=1, flow_at=start-flow,
                            sale_at=None if sale is None else start-sale,
                            chart=ENTRY_READY if chart else "not ready")
    book = dict(mode="live", connected=True, armed=True, pending=False,
                positions=[None] * positions, stale=stale, market=market)
    watcher = SimpleNamespace(mode="live", watching=True)

    def gate(at):
        # low describes an applicable outside-market deferral, after any probe
        # exceptions, on an ordinary non-sampling cycle. No ballots are modeled.
        defer = (not market and low and not risk and migration is not False
                 and recent_sale(token, at))
        return first(watcher, True if client else None, token, book, defer,
                     SimpleNamespace(time=lambda: at))

    before, after = gate(start), gate(end)
    reason = after
    if after == "sale":
        if token.sale_at is None:
            reason = "missing_sale"
        elif not fresh(token.sale_at, start, MAX_AGE):
            reason = "already_stale_sale"
        elif not fresh(token.flow_at, end, MAX_AGE):
            reason = "stale_flow_and_sale"
        elif recent_sale(token, start) and not fresh(token.sale_at, end, MAX_AGE):
            reason = "newly_expired_sale"
        else:
            reason = "other_sale_evidence"
    require((before, reason) == expected, f"{name} observed {(before, reason)}")
    return dict(case=name, market=market, before=before, after=after, detail=reason)


def check():
    verify()
    ready = "eligible_for_planning"
    rows = [
        scenario("ready", (ready, ready)),
        scenario("age_crosses", (ready, "newly_expired_sale"), sale=116),
        scenario("absent", ("sale", "missing_sale"), sale=None),
        scenario("already_old", ("sale", "already_stale_sale"), sale=121),
        scenario("both_age", (ready, "stale_flow_and_sale"), sale=116, flow=116),
        scenario("sale_after_flow", ("sale", "other_sale_evidence"), sale=33, flow=34),
        scenario("risk_and_missing", ("safety", "safety"), risk=True, sale=None, stale=True),
        scenario("migration_and_old", ("safety", "safety"), migration=False, sale=121),
        scenario("sale_and_full", ("sale", "already_stale_sale"), sale=121, positions=3),
        scenario("full_and_low", ("account", "account"), positions=3, market=False, low=True),
        scenario("stale_and_chart", ("account", "account"), stale=True, chart=False),
        scenario("chart_and_low", ("chart", "chart"), chart=False, low=True),
        scenario("chart_with_position", (ready, ready), chart=False, positions=1),
        scenario("outside_market", ("low_vote", "low_vote"), market=False, chart=False, low=True),
        scenario("market_low", (ready, ready), low=True),
        scenario("aging_after_chart", ("chart", "newly_expired_sale"), chart=False, sale=116),
        scenario("aging_after_low", ("low_vote", "newly_expired_sale"), market=False, low=True, sale=116),
        scenario("missing_client", ("bypass", "bypass"), client=False, risk=True),
        scenario("not_live", ("bypass", "bypass"), source_type="mock", risk=True),
    ]
    # A changing first refusal is not necessarily a lost opportunity. Count
    # only those that could have reached planning at the initial snapshot.
    lost = [r["case"] for r in rows if r["before"] == ready and r["detail"] == "newly_expired_sale"]
    require(lost == ["age_crosses"], "Misattributed eligibility loss")
    return dict(cases=len(rows), first_reasons=dict(Counter(r["after"] for r in rows)),
                isolated_sale_losses=lost, matrix=rows)


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
