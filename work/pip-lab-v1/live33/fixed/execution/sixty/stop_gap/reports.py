"""Offline adverse-report controls. No provider, history lookup, quote or authority."""
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import time

import httpx
from agents.proof import dev_complete
from agents.strength import warning
from data.evidence import _history
from data.feeds import _audit

ROOT = Path(__file__).resolve().parents[3]
TRIAL = ROOT / "operator/trial03"


def _pinned(path, digest):
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise AssertionError("staged source changed")
    return path


for fn, name, pin in (
    (_history, "data/evidence.py", "3bcaf8eabb82ac15178cbd616a6b300d02aee6adf16ed8da49e578bc3903f40b"),
    (_audit, "data/feeds.py", "0d1c448dc3fc08cda11ae348a62c313fdb02c5df9d76a1cced68a4cbf4bfaf03"),
    (warning, "agents/strength.py", "47e51f3f76c1b10b28ac01be78a84bf2c99ee498df4fb03c94319d52c2a43036"),
):
    assert Path(fn.__code__.co_filename).resolve() == _pinned(TRIAL / name, pin)

_BASE = run_path(str(_pinned(ROOT / "execution/screen/stop_gap/fixtures.py",
    "2b9298d7fc037e6cdcb228664ba2a7a2adf7ea8bfe7b61eb0d6efe46dc25d317")))
_WARN = run_path(str(_pinned(ROOT / "validation/eight/issuer.py",
    "2767d2e1f95068a4f9d6ba022761798112fe6c6ee37fc2518bd2127bf26bf4f7")))["report_warnings"]


def candidate(now):
    return replace(_BASE["candidate"](now), liquidity_usd=60_000., macro_at=None,
                   btc_change_pct=None, sol_change_pct=None, volatility_pct=None,
                   social_at=None, x_at=None, tg_at=None)


def make_report(case="clean"):
    data = _BASE["risk_fixture"]()
    addr = _BASE["address"]
    other = dict(mint=addr(184), creator=data["creator"], rugged=False, dumped=False)
    if case == "clean":
        pass
    elif case == "clean_sibling":
        data["creatorTokens"] = [other]
    elif case in ("sibling_rug", "sibling_dump", "sibling_both"):
        data["creatorTokens"] = [dict(other, rugged=case != "sibling_dump", dumped=case != "sibling_rug")]
    elif case == "partial_warning":
        data["creatorTokens"] = [None, dict(mint=other["mint"], rugged=True)]
    elif case == "conflicting_sibling":
        data["creatorTokens"] = [dict(other, dumped=True), other]
    elif case == "unrelated_creator":
        data["creatorTokens"] = [dict(other, creator=addr(185), rugged=True, dumped=True)]
    elif case == "current_mint":
        data["creatorTokens"] = [dict(other, mint=data["mint"], rugged=True, dumped=True)]
    elif case == "malformed_list":
        data["creatorTokens"] = dict(other)
    elif case == "malformed_identity":
        data["creatorTokens"] = [dict(other, mint="invalid", rugged=True)]
    elif case == "wrong_mint":
        data.update(mint=addr(186), dumped=True)
    elif case == "missing_creator":
        del data["creator"]
    elif case == "self_creator":
        data["creator"] = data["mint"]
    elif case == "malformed_report":
        return [data]
    elif case == "malformed_json":
        return None
    elif case == "ambiguous_dump":
        data["dumped"] = "false"
    elif case == "top_rug":
        data["rugged"] = True
    elif case == "top_dump":
        data["dumped"] = True
    else:
        raise ValueError("unknown synthetic report")
    return data


class Reports:
    """Strict four-path MockTransport responder. Only the synthetic risk reply varies."""
    def __init__(self, case="clean"):
        self.case = case
        self.base = _BASE["Fixture"]()
        self.calls = self.base.calls

    def __call__(self, request):
        response = self.base(request)
        if self.calls[-1] != "rug":
            return response
        data = make_report(self.case)
        raw = b'{"mint":' if self.case == "malformed_json" else json.dumps(data).encode()
        return httpx.Response(200, content=raw, headers={
            "date": response.headers["date"], "age": "0", "content-type": "application/json"})


async def probe(api, case, *, warnings=None, position=1, token=None):
    handler = Reports(case)
    if warnings is None:
        warnings = {}
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler), trust_env=False,
                                 headers={"Accept-Encoding": "identity"}) as client:
        one, = await api.screen(client, [token or candidate(time.time())], cycle_started=time.monotonic(),
                                position=position, warnings=warnings)
    assert one.index == 0 and one.position == position and not one.flags["creator_history"]
    if one.candidate is not None:
        c = one.candidate
        assert c.dev_at is None and c.dev_prior_launches is None and not dev_complete(c, time.time())
        assert all(x is None or (type(x) is int and x > 0) for x in (c.dev_rugs, c.dev_dumps))
    return one, handler.calls


async def check(api):
    """Test the new in-memory screen and require old warnings to survive a clean reply."""
    if not __debug__:
        raise RuntimeError("assertions required")
    ready = ("clean", "clean_sibling", "unrelated_creator")
    adverse = {"sibling_rug": (True, False), "sibling_dump": (False, True),
               "sibling_both": (True, True), "partial_warning": (True, False),
               "conflicting_sibling": (False, True), "top_dump": (False, True),
               "top_rug": (True, False)}
    unknown = ("current_mint", "wrong_mint", "missing_creator", "self_creator",
               "malformed_report", "malformed_json", "ambiguous_dump",
               "malformed_list", "malformed_identity")
    expected = dict(current_mint="issuer_warning", wrong_mint="report_missing",
                    malformed_report="report_missing", malformed_json="report_missing",
                    malformed_list="issuer_scope_unknown", malformed_identity="issuer_scope_unknown")
    outcomes, repeats, requests = {}, 0, 0
    for case in (*ready, *adverse, *unknown):
        bucket = {}
        row, calls = await probe(api, case, warnings=bucket)
        outcomes[case] = row.reason
        requests += len(calls)
        if case in expected:
            assert row.reason == expected[case], (case, row.reason)
        if case in ready:
            assert row.reason == "ready" and row.proof is not None, (case, row.reason)
            assert calls[0] == "rug" and sorted(calls[1:]) == ["migration", "mint", "price"]
            assert not row.flags["adverse"] and not row.flags["recent_sale"]
            assert row.candidate.dev_rugs is None and row.candidate.dev_dumps is None
            continue
        assert row.reason != "ready" and row.proof is None and calls == ["rug"], (case, row.reason)
        if case in adverse:
            now = time.time()
            data = make_report(case)
            audited = _audit(candidate(now), data, now)
            bound = _WARN(audited, data, now, history=_history, warning=warning)
            assert bound and bound["hold"] and (bound["rug"], bound["sold"]) == adverse[case]
            retained = bucket[audited.mint]
            assert (retained.rugs, retained.sales) == tuple(map(int, adverse[case])), case
            repeat, after = await probe(api, "clean", position=2, warnings=bucket)
            assert repeat.reason != "ready" and repeat.proof is None and not after, case
            repeats += 1
        else:
            assert all(not w.rugs and not w.sales for w in bucket.values()), case
            assert not row.flags["adverse"], case
    prior = replace(candidate(time.time()), dev_status="creator sold")
    assert warning(prior)
    before, calls = await probe(api, "clean", token=prior)
    assert before.reason != "ready" and before.proof is None and not calls
    return dict(cases=len(outcomes), reasons=outcomes, ready=len(ready), retained=repeats,
                prior_text_held=before.reason, mock_requests=requests, history_complete=False,
                external_requests=0)
