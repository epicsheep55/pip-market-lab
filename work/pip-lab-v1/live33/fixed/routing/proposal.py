"""In-memory proposal for trial02. No import or execution of the application."""
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRIAL = HERE.parents[1] / "operator/trial02/core/pipeline.py"
PIN = "bdf598b311fb890a9286806c7ff1e0c8b6c8b68cf95a4e6c2e81a6e9041870f1"


def original():
    source = TRIAL.read_bytes()
    if sha256(source).hexdigest() != PIN:
        raise ValueError("trial02 source changed")
    return source.decode("utf-8-sig").replace("\r\n", "\n")


def staged():
    text = original()

    def edit(before, after):
        nonlocal text
        if text.count(before) != 1:
            raise ValueError("ambiguous insertion in frozen source")
        text = text.replace(before, after)

    edit("from data.route_preview import eligible as preview_market",
         """from data.route_preview import eligible as preview_market, priced as preview_priced
from data.reference_rate import reference_usdc
from data.select_preview import disconnected, reference_options
from data.recheck import bind_pair, recheck""")
    edit("    async def _routes(self, client, token: Candidate, book: dict, *, defer=False) -> Candidate:",
         '''    def _reference_window(self, view, cycle, stopped, *, collecting=False):
        """Only this scanner's reserved, stopped-safe and disconnected reference review."""
        try:
            if not disconnected(view, self.mode, self.watching):
                return False
            status = self.status
            return (type(self.run_id) is str and bool(self.run_id) and status.get("run_id") == self.run_id
                    and type(cycle) is int and 0 < cycle < 2**53
                    and type(self.cycle) is int and self.cycle + int(collecting) == cycle
                    and type(status.get("cycle")) is int and status["cycle"] + 1 == cycle
                    and type(status.get("reserved_cycle")) is int and status["reserved_cycle"] == cycle
                    and status.get("phase") == "scanning" and stopped() is False
                    and (collecting or view.get("reference_only") is True)
                    and _idle_status(self.dir / "status.json", status))
        except Exception:
            return False

    async def _routes(self, client, token: Candidate, book: dict, *, defer=False, reference=None) -> Candidate:''')
    edit("                return await check()\n            except Exception:",
         '''                if reference is not None:
                    cycle, proof, disarmed, selected = reference
                    options = reference_options(
                        book, token, plan.amount, mode=self.mode, watching=self.watching,
                        disarmed=disarmed, cycle=cycle, proof=proof,
                        clock=lambda: (time.time(), time.monotonic_ns()),
                        reference_usdc=reference_usdc, eligible=preview_market,
                        priced=preview_priced, on_selected=selected)
                    if options is not None:
                        return await check(**options)
                return await check()
            except Exception:''')
    edit("                      stopped=lambda: False, telegram_pool=(), resting_pools=()):",
         """                      stopped=lambda: False, telegram_pool=(), resting_pools=(),
                      reference_inputs=()):""")
    edit("""        routed = await asyncio.gather(*(self._routes(client, tokens[i], book, defer=i in deferred)
                                        for i in order))
        for i, token in zip(order, routed):
            tokens[i] = token""",
         '''        reference_checks = [None] * len(tokens)
        reference_cycle = self.cycle
        reference_run = self.run_id

        def disarmed():
            if self.run_id != reference_run or self.cycle != reference_cycle:
                return False
            return self._reference_window(self.account.voting_snapshot(), reference_cycle, stopped)

        def route_args(i):
            if (type(reference_inputs) is not tuple or len(reference_inputs) != len(tokens)
                    or reference_inputs[i] is None):
                return {}

            def selected(guard):
                reference_checks[i] = guard

            return {"reference": (reference_cycle, reference_inputs[i], disarmed, selected)}

        routed = await asyncio.gather(*(self._routes(client, tokens[i], book, defer=i in deferred,
                                                     **route_args(i)) for i in order))
        for i, token in zip(order, routed):
            tokens[i] = token
            if reference_checks[i] is not None:
                reference_checks[i] = bind_pair(reference_checks[i], token)''')
    edit("        async def ballot(token):", "        async def ballot(index, token):")
    edit("            if (decision.approved and client is not None and not preview and not stopped()",
         '''            # A selected fixed reference can never request external approval.
            if reference_checks[index] is not None and decision.approved:
                decision = replace(decision, approved=False)
            if (decision.approved and client is not None and not preview and not stopped()''')
    edit("*(ballot(t) for t in tokens)", "*(ballot(i, t) for i, t in enumerate(tokens))")
    edit("            at = clock()\n            for name in AGENTS:",
         '''            at = clock()
            if reference_checks[index] is not None:
                token = recheck(token, plan, reference_checks[index], at, time.monotonic_ns(),
                                clear_quote=clear_quote, quote_problem=quote_problem)
                tokens[index] = token
            for name in AGENTS:''')
    edit("""        if self.watching and batch.source == "live" and not stopped():
            try:
                async with asyncio.timeout(14):
                    candidates, checks = await screen(
                        feeds.client, batch.candidates, self.cycle,
                        bool(self.account.snapshot().get("authorized")), True)
            except Exception:""",
         '''        reference_inputs = ()
        if self.watching and batch.source == "live" and not stopped():
            try:
                async with asyncio.timeout(14):
                    view = self.account.snapshot()
                    active = bool(view.get("authorized"))
                    if self._reference_window(view, self.cycle + 1, stopped, collecting=True):
                        candidates, checks, reference_inputs = await screen(
                            feeds.client, batch.candidates, self.cycle, active, True,
                            include_inputs=True)
                    else:
                        candidates, checks = await screen(
                            feeds.client, batch.candidates, self.cycle, active, True)
            except Exception:
                reference_inputs = ()''')
    edit("""        await self.process(batch, client=feeds.client, stopped=stopped,
                           telegram_pool=telegram_pool, resting_pools=resting_pools)""",
         '''        inputs = {"reference_inputs": reference_inputs} if reference_inputs else {}
        await self.process(batch, client=feeds.client, stopped=stopped,
                           telegram_pool=telegram_pool, resting_pools=resting_pools, **inputs)''')
    compile(text, "<unapplied pipeline>", "exec")
    return text


def diff():
    return "".join(unified_diff(original().splitlines(True), staged().splitlines(True),
                                fromfile="a/core/pipeline.py", tofile="b/core/pipeline.py"))
