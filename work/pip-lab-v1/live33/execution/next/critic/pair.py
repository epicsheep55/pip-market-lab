"""PIP-461. Synthetic EOF delays through the two archived public scanner legs."""
from decimal import Decimal, localcontext
from email.utils import parsedate_to_datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
from types import SimpleNamespace as Box


HERE = Path(__file__).resolve()
H = runpy.run_path(str(HERE.parents[2]/"header_trial.py"))
A = runpy.run_path(str(HERE.parent/"audit.py"))
P, T, NS = H["P"], H["T"], 10**9
OLD, SCANNER = H["sources"](False)
assert H["SOURCES"]/"data/market_checks.py" == A["BEFORE"]
assert sha256(A["AFTER"].read_bytes()).hexdigest() == A["NEW_PIN"]
NEW = H["extract"](A["AFTER"].read_bytes(),{"_LIMIT","_unique","_request"})
EMPTY = dict(quote_at=None,exit_quote_at=None,entry_quote_raw=None,tokens_quote_raw=None,
             return_quote_raw=None,impact_pct=None,quote_pool="",quote_mint_in_scope="",
             quote_full=False,quote_usdc_price=None)
GOOD = ("verified",2,True)
ENTRY = ("entry stale or invalid response",1,False)
EXIT = ("exit stale or invalid response",2,False)


class Client(H["Stub"]):
    def __init__(self):
        super().__init__({})
        self.starts = []

    def stream(self, *args, **kwargs):
        side = len(self.requests)
        self.starts.append(round(self.t*NS))
        packet = self.changes[side]
        response = super().stream(*args,**kwargs)
        deliver = response.aiter_bytes

        async def complete(n):
            async for body in deliver(n):
                yield body
            # No bytes are lost. The last wait only signals the end of the response.
            self.t += packet["tail"]/NS
        response.aiter_bytes = complete
        return response


class Plan:
    amount, gas_usd = .50, .02


class Error(Exception):
    pass


def experiment(reader):
    client = Client()
    scope = H["NullScope"]
    def endpoint(value):
        assert value == "order"
        return Box(scheme="https",host="api.jup.ag",userinfo="",fragment="")
    env = dict(Decimal=Decimal,localcontext=localcontext,re=re,json=json,
               parsedate_to_datetime=parsedate_to_datetime,
               time=Box(time=lambda:T+client.t,monotonic=lambda:client.t,
                        monotonic_ns=lambda:round(client.t*NS)),
               httpx=Box(URL=endpoint,HTTPError=Error,InvalidURL=Error),
               QUOTE="order",_COOL={},_PACING={},asyncio=Box(timeout=lambda _:scope(),sleep=client.advance),
               _Pace=lambda:Box(due=0,next_alternate=0,lock=scope()),
               Unavailable=H["Hold"],MAX_ENTRY=1,MAX_SLIPPAGE_PCT=1,USDC=P["USDC"],WSOL=P["SOL"],
               TOKEN_PROGRAM=object(),TOKEN_2022=object(),mint_address=P["address"],Plan=Plan,
               route_preview=Box(ImpactLimit=Error),_impact_text=lambda x:"over",
               replace=lambda v, **kw:Box(**{**vars(v),**kw}))
    for code in (reader,SCANNER):
        exec(code,env)
    candidate = H["R"]["fixture"]("buy","bridge")["c"]
    candidate.source, candidate.token_program = "live",""
    # All ten fields cleared by clear_quote start out populated.
    vars(candidate).update(quote_at=T-4,exit_quote_at=T-2,entry_quote_raw=111,tokens_quote_raw=222,
                           return_quote_raw=333,impact_pct=.7,quote_pool="previous-pool",
                           quote_mint_in_scope="previous-mint",quote_full=True,quote_usdc_price=1.0,
                           quote_status="verified")
    def refresh(first, second):
        nonlocal candidate
        client.changes = {0:first,1:second}
        client.requests.clear()
        prior = candidate
        untouched = vars(prior).copy()
        coroutine = env["enrich_quotes"](client,prior,Plan())
        try:
            coroutine.send(None)
        except StopIteration as done:
            candidate = done.value
        else:
            raise AssertionError("unexpected wait")
        assert vars(prior) == untouched
        result = candidate.quote_status,len(client.requests),candidate.quote_full
        if candidate.quote_full:
            assert result == GOOD
            assert (candidate.entry_quote_raw,candidate.tokens_quote_raw,candidate.return_quote_raw) == (
                500000,992600,486374)
            assert (candidate.quote_pool,candidate.quote_mint_in_scope) == (candidate.pair,candidate.mint)
            assert candidate.quote_usdc_price is None and candidate.impact_pct == .25
            assert (candidate.quote_at,candidate.exit_quote_at) == tuple(T+s/NS for s in client.starts[-2:])
        else:
            assert {k:getattr(candidate,k) for k in EMPTY} == EMPTY
        return result
    return refresh,client


def response(tail=NS, *, dated=False, mixed=False):
    headers = {} if dated else {"age":"7"}
    if mixed:
        headers["content-encoding"] = "Identity"
    return dict(headers=headers,age_date=7 if dated else 0,tail=tail,duration=0)


def check():
    edge = response()
    expired = response(NS+1)
    cases = [
        (edge,edge,GOOD,GOOD),
        (response(NS-1),response(NS-1),GOOD,GOOD),
        (expired,edge,GOOD,ENTRY),
        (edge,expired,GOOD,EXIT),
        (response(NS+1,dated=True),edge,GOOD,ENTRY),
        (edge,response(NS,dated=True),GOOD,EXIT),  # 0.1 s into a whole-second Date
        (response(mixed=True),edge,ENTRY,ENTRY),
        (edge,response(mixed=True),EXIT,EXIT),
    ]
    for first, second, before, after in cases:
        assert experiment(OLD)[0](first,second) == before
        assert experiment(NEW)[0](first,second) == after
    refresh, client = experiment(NEW)
    assert refresh(edge,edge) == GOOD
    assert round(client.t*NS) == 3_100_000_000
    # Prior successful pair, then failed entry, failed replacement exit, fresh replacement.
    assert refresh(expired,edge) == ENTRY
    assert refresh(edge,expired) == EXIT
    assert refresh(edge,edge) == GOOD
    assert client.starts == [i*2_100_000_000 for i in range(7)]
    return dict(paired_cases=len(cases),fresh_preserved=2,first_expired_held=2,
                second_expired_held=2,encoding_refusals_preserved=2,fields_cleared=len(EMPTY),
                consecutive_refreshes=4,synthetic_requests_in_sequence=len(client.starts),
                buy_age_at_own_eof_ns=8*NS,buy_age_at_sale_eof_ns=10_100_000_000,
                limit="Each response is checked at its own EOF. No joint eight-second age guarantee.",
                network_calls=0,approval_granted=False)


if __name__ == "__main__":
    print(json.dumps(check(),sort_keys=True))
