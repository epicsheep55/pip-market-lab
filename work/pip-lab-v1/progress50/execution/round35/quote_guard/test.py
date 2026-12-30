"""Offline synthetic decision paths. Installed source is read only as bytes."""
from hashlib import sha256
from pathlib import Path

BASE = Path(__file__).resolve().parents[6] / "outputs/crypto_consensus"
PINS = {
    "data/entry_quotes.py": "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
    "core/pipeline.py": "0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687",
    "core/models.py": "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a",
    "agents/proof.py": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
}


def static():
    for name, digest in PINS.items():
        if sha256((BASE / name).read_bytes()).hexdigest() != digest:
            raise AssertionError(name)
    lines = (BASE / "data/entry_quotes.py").read_text(encoding="utf-8-sig").splitlines()
    anchors = {
        284: 'hint = "v4" if src == USDC else "clmm"',
        321: "invalid slippage threshold", 322: "impact = _impact(data)",
        324: "_route(c, data, src, dst, raw, out)", 325: "except _BridgeMismatch",
        331: "impact > MAX_SLIPPAGE_PCT", 333: "alternate or now < pace.next_alternate",
        349: 'retry = "v4" if exc.clmm_detour else "cp"',
        351: 'retry = "clmm" if src == USDC else "v4"',
        353: "entry=entry, alternate=retry", 411: "impact > MAX_SLIPPAGE_PCT",
        413: "exit quote skipped", 415: "reverse_impact = await _leg",
        426: "impact_pct=max(impact, reverse_impact)", 427: 'quote_status="verified"',
    }
    for n, text in anchors.items():
        if text not in lines[n - 1]:
            raise AssertionError(n)
    other = [
        ("core/models.py", 21, "MAX_SLIPPAGE_PCT = 1.0"),
        ("core/pipeline.py", 523, "if fee_room("),
        ("core/pipeline.py", 526, "plan.amount == float(limits_for(book).max_entry)"),
        ("core/pipeline.py", 527, "narrow_bridge=True"),
        ("agents/proof.py", 108, "if c.impact_pct > MAX_SLIPPAGE_PCT:"),
        ("agents/proof.py", 109, "return impact_text(c.impact_pct)"),
    ]
    for file, n, text in other:
        if text not in (BASE / file).read_text(encoding="utf-8-sig").splitlines()[n - 1]:
            raise AssertionError((file, n))
    return len(anchors) + len(other)


def path(responses, *, narrow=False, spare=True):
    """Preclassified responses, either side. Spare assumes all round29 gates hold."""
    attempts = []
    for side in ("buy", "sale"):
        buy = side == "buy"
        hint = ("v4" if buy else "clmm") if narrow else "ordinary"
        while True:
            attempts.append(side + "/" + hint)
            reason, impact = responses[len(attempts) - 1]
            if reason in ("provider", "threshold", "malformed_envelope"):
                return reason, attempts
            if impact is None:
                return "impact_parse", attempts
            high = abs(impact) > 1
            if reason in ("detour", "clmm_detour"):
                if high:
                    return "detour_and_impact", attempts
                if not spare:
                    return "detour", attempts
                spare = False
                hint = "v4" if reason == "clmm_detour" else "cp"
                if narrow:
                    hint = "clmm" if buy else "v4"
                continue
            if reason != "supported":
                return reason, attempts
            if high:
                return ("skip_sale" if buy else "verified_but_risk_fails"), attempts
            break
    return "pair_present", attempts


def run():
    checks = static()
    ok, high = ("supported", -1), ("supported", 1.00001)
    detour, clmm = ("detour", .1), ("clmm_detour", 1)
    b, s = "buy/ordinary", "sale/ordinary"
    # Unused successful replies deliberately expose any attempted extra call.
    cases = [
        ([ok, ok], {}, "pair_present", [b, s]),
        ([high, ok], {}, "skip_sale", [b]),
        ([ok, high], {}, "verified_but_risk_fails", [b, s]),
        ([("wrong_pool", 1.2), ok], {}, "wrong_pool", [b]),
        ([("wrong_pool", None), ok], {}, "impact_parse", [b]),
        ([("detour", -1.01), ok], {}, "detour_and_impact", [b]),
        ([detour, ok], {"spare": False}, "detour", [b]),
        ([detour, detour, ok], {}, "detour", [b, "buy/cp"]),
        ([clmm, ok, ok], {}, "pair_present", [b, "buy/v4", s]),
        ([detour, high, ok], {}, "skip_sale", [b, "buy/cp"]),
        ([detour, ok, detour, ok], {}, "detour", [b, "buy/cp", s]),
        ([ok, detour, ok], {}, "pair_present", [b, s, "sale/cp"]),
        ([ok, ("detour", 1.001), ok], {}, "detour_and_impact", [b, s]),
        ([ok, ("wrong_pool", .1), ok], {}, "wrong_pool", [b, s]),
        ([ok, ok], {"narrow": True}, "pair_present", ["buy/v4", "sale/clmm"]),
        ([detour, ok, ok], {"narrow": True}, "pair_present", ["buy/v4", "buy/clmm", "sale/clmm"]),
        ([ok, detour, ok], {"narrow": True}, "pair_present", ["buy/v4", "sale/clmm", "sale/v4"]),
    ]
    for error in ("provider", "threshold", "malformed_envelope"):
        cases.append(([(error, None), ok], {}, error, [b]))
    for error in ("wrong_pool", "unsupported", "malformed_route", "quantity_mismatch"):
        cases.append(([(error, .1), ok], {}, error, [b]))
        cases.append(([clmm, (error, .1), ok], {}, error, [b, "buy/v4"]))
    for i, (responses, options, outcome, sequence) in enumerate(cases, 1):
        if path(responses, **options) != (outcome, sequence):
            raise AssertionError(i)
    print(f"{len(PINS)} source pins, {checks} line checks, {len(cases)} synthetic paths passed")


if __name__ == "__main__":
    run()
