"""Static PIP-429 trace. Never load or evaluate the inspected modules."""
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
ENTRY = "steps/screen/strict/data/entry_quotes.py"
FIELDS = "execution/round49/predicates.py"
ENTRY_PIN = "b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496"
FIELDS_PIN = "95bcfbd8336c8a1285976256120b398d2eae225a110b39ce8d69a658ec6285ce"


def pinned(name, digest, anchors):
    data = (ROOT / name).read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Changed source {name}")
    lines = data.decode("utf-8").splitlines()
    for number, fragment in anchors.items():
        if fragment not in lines[number - 1]:
            raise ValueError(f"Changed anchor {name} L{number}")
    return len(anchors)


def check():
    entry = pinned(ENTRY, ENTRY_PIN, {
        25: "_SLIP = 74",
        88: 'value[0] != "0" and int(value) < 2**64',
        232: "pool != c.pair",
        247: "routed != raw and asset == src",
        344: "route_preview.measure(",
        373: '"amount": str(raw)',
        380: 'data.get("swapMode") != "ExactIn"',
        382: 'data.get("inputMint") != src',
        383: 'data.get("outputMint") != dst or data.get("inAmount") != str(raw)',
        386: 'minimum = _raw(data.get("otherAmountThreshold"))',
        389: "not 0 <= bps <= 75",
        390: "abs(minimum * 10_000 - out * (10_000 - bps)) >= 10_000",
        391: "minimum * 10_000 < out * 9_925",
        395: "_route(c, data, src, dst, raw, out)",
        396: "except _BridgeMismatch",
        398: "_screen_metadata(data, src, dst, raw, out, {})",
        406: "alternate or now < pace.next_alternate",
        425: "return await _leg(client, pace, c, src, dst, raw,",
        427: "_screen_metadata(data, src, dst, raw, out, labels",
        428: "return at, minimum, impact",
        433: "quote_at=None, exit_quote_at=None, entry_quote_raw=None",
        434: "tokens_quote_raw=None, return_quote_raw=None, impact_pct=None",
        435: "quote_full=False",
        454: 'empty = clear_quote(c, "")',
        465: "units = Decimal(str(plan.amount)) * 1_000_000",
        466: "if units != int(units)",
        481: "at, tokens, impact = await _leg(client, pace, c, USDC, c.mint, int(units),",
        486: "if impact > MAX_SLIPPAGE_PCT:",
        487: "return replace(empty,",
        490: "back_at, back, reverse_impact = await _leg(client, pace, c, c.mint, USDC, tokens,",
        495: "at <= back_at <= now <= at + 12",
        500: "tokens_quote_raw=tokens, return_quote_raw=back",
        501: "impact_pct=max(impact, reverse_impact)",
        502: 'quote_status="verified", quote_full=True',
        509: "return replace(empty,",
        511: "return replace(empty,",
        513: "return replace(empty,",
    })
    fields = pinned(FIELDS, FIELDS_PIN, {
        15: ENTRY_PIN,
        61: "(376,393) if strict",
        88: 'src, dst, raw = event["src"], event["dst"], event["raw"]',
        90: "exec(fields, state)",
        92: 'if state["impact"] > 1:',
        95: 'env["_route"](c, data, src, dst, raw, out)',
        101: 'env["_screen_metadata"](data, src, dst, raw, out, {})',
        106: 'env["_screen_metadata"](data, src, dst, raw, out, labels)',
        107: 'return state["minimum"]',
    })
    return {
        "sources": {ENTRY: ENTRY_PIN, FIELDS: FIELDS_PIN},
        "line_checks": entry + fields,
        "order": "L86-90,372-395,427-428 ExactIn mints and gross input match. Returns the positive uint64 minimum. L247-258 permits a reduced first hop for exact input fees.",
        "pair": "L462-495 Whole micro-USDC buy. Sale reverses mints using the accepted buy minimum. Both finish within 12 seconds of buy start.",
        "summary": "L499-503 One lot, exit minimum, greatest impact. Excess exit impact may still be marked verified.",
        "clear": "L431-436,454-467,486-488,504-513 Invalid inputs, excessive buy impact and handled failures return cleared evidence.",
        "scope": "L334-345 Preview uses separate checks. L396-426 A gated bridge retry preserves mints and amount with fresh routing hints. Neither path is exercised here.",
        "predicate": "round49 L61-72,76-107 Checks each supplied event independently, rejects either impact above 1%, discards rejected bridge metadata. Caller must enforce direction and pair the minimum with the sale input.",
    }
