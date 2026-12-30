"""Trial02 post-reader labels. Recognition is never proof of a dispatch or a quote."""
import ast
from decimal import Decimal
from pathlib import Path
import re


TRIAL = Path(__file__).resolve().parents[2] / "operator" / "trial02"
EXACT = {}


def add(kind, side, *values):
    for value in values:
        if value in EXACT:
            raise ValueError("ambiguous status")
        EXACT[value] = (kind, side)


add("setup", "none", "missing live token or pool", "unsupported venue or quote asset",
    "invalid screening amount", "invalid USDC precision")
add("setup", "entry", "entry unverified route preview market", "entry public preview unavailable")
add("reader_unknown", "none", "Indicative route unavailable")
add("missing", "none", "Missing full entry and exit quotes")
add("receipt", "none", "Token or pool differs from the quote", "Entry and exit quotes do not belong to one check",
    "Missing quantity for a full sale", "Quoted size changed", "Unknown price impact",
    "Invalid USDC price for this quote", "USDC price changed during voting. Fresh quotes needed")
add("expired_or_missing", "entry", "Entry quote expired or missing")
add("expired_or_missing", "exit", "Exit quote expired or missing")
add("expired_pair", "exit", "exit expired round trip")
add("reader_flag", "none", "verified")
add("coverage_label", "none", "Two-way quote checked")
for side in ("entry", "exit"):
    for kind, messages in {
        "setup": ("requires public market client", "invalid endpoint"),
        "units_or_prices": ("preview missing verified units or USD prices",),
        "cooldown": ("on cooldown",),
        "timeout": ("quote timed out",),
        "reader_unknown": ("unavailable", "malformed quote"),
        "http": ("no public Jupiter quote (HTTP 400)", "rate limited"),
        "response": ("stale or invalid response", "oversized response", "invalid response"),
        "impact_unknown": ("missing price impact", "invalid price impact"),
        "expired_market": ("expired market evidence",),
        "route": ("invalid quote amount", "missing or unsupported route", "invalid platform fee",
                  "unsupported intermediate asset", "unsupported route split", "route misses audited pool",
                  "unsupported SOL bridge", "partial or inconsistent route", "inconsistent route output",
                  "unexpected transaction or account", "no supported Jupiter route", "wrong asset or amount",
                  "invalid slippage threshold", "invalid route preview", "unsupported or inconsistent route preview",
                  "expected a direct USDC route", "preview outside the 3% market price limit"),
    }.items():
        add(kind, side, *(f"{side} {message}" for message in messages))


VALUE = r"Impact ([1-9][0-9]{0,2}\.[0-9]{2,120})% exceeds the 1% cap"
PATTERNS = (
    r"(entry|exit) HTTP ((?!200|400|429)[1-5][0-9]{2})",
    r"(?:Jupiter estimate · )?" + VALUE + r" on entry · exit quote skipped",
    r"Jupiter estimate · " + VALUE + r" on exit",
    r"(entry|exit) (?:unsupported intermediate asset|unsupported SOL bridge) · " + VALUE,
    r"(entry|exit) " + VALUE,
)


def classify(text):
    if type(text) is str and 0 < len(text) <= 128:
        if text in EXACT:
            return EXACT[text]
        for index, pattern in enumerate(PATTERNS):
            match = re.fullmatch(pattern, text)
            if match is None:
                continue
            if index == 0:
                return "http", match[1]
            value = match.groups()[-1]
            amount = Decimal(value)
            if not 1 < amount <= 100:
                break
            fractional = value.split(".")[1]
            if index == 4:
                if float(amount) != 1:
                    break
            elif text.startswith("Jupiter estimate · "):
                # Decimal ratio has at most 34 fractional places. Multiplication by
                # the integer 100 leaves two trailing zeroes if rounding hid a breach.
                if len(fractional) != 2 and (amount > Decimal("1.005") or
                        len(fractional) > 34 or not value.endswith("00")):
                    break
            else:
                numeric = float(amount)
                shown = f"{numeric:.2f}" if round(numeric, 2) > 1 else str(numeric)
                if numeric <= 1 or shown != value:
                    break
            if index in (1, 2):
                return "impact_limit", ("entry" if index == 1 else "exit")
            return ("bridge_and_impact" if index == 3 else "impact_limit"), match[1]
    return "unknown", "none"


def check():
    # Verify the literal-only decisions against trial02 without importing application code.
    literals = set()
    for path in ("data/entry_quotes.py", "data/market_checks.py", "data/route_preview.py",
                 "agents/proof.py", "core/pipeline.py", "core/evidence_status.py"):
        tree = ast.parse((TRIAL / path).read_text(encoding="utf-8-sig"))
        literals.update(n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and type(n.value) is str)
    for text in EXACT:
        suffix = re.sub(r"^(?:entry|exit) ", "", text)
        if text not in literals and suffix not in literals and (" " + suffix) not in literals:
            raise ValueError(("unverified literal", text))
    examples = {
        "entry HTTP 403": ("http", "entry"),
        "exit HTTP 503": ("http", "exit"),
        "Impact 1.01% exceeds the 1% cap on entry · exit quote skipped": ("impact_limit", "entry"),
        "Jupiter estimate · Impact 1.00400% exceeds the 1% cap on exit": ("impact_limit", "exit"),
        "Jupiter estimate · Impact 1.50% exceeds the 1% cap on entry · exit quote skipped": ("impact_limit", "entry"),
        "entry unsupported SOL bridge · Impact 1.02% exceeds the 1% cap": ("bridge_and_impact", "entry"),
        "exit unsupported intermediate asset · Impact 2.00% exceeds the 1% cap": ("bridge_and_impact", "exit"),
        "exit Impact 1.00000000000000001% exceeds the 1% cap": ("impact_limit", "exit"),
    }
    hostile = [
        None, True, 1, [], {}, "", " ", "not checked", "ENTRY HTTP 503", "entry HTTP 200", "exit HTTP 400",
        "entry HTTP 429", "entry HTTP 999", "exit HTTP ５０３", "exit HTTP 503\n", "entry on cooldown ",
        "entry expired round trip", "entry unavailable · verified", "Two-way quote checked\x00",
        "Impact 1.01% exceeds the 1% cap on exit", "exit Impact 1.20% exceeds the 1% cap",
        "Impact 1.00% exceeds the 1% cap on entry · exit quote skipped",
        "Jupiter estimate · Impact 101.00% exceeds the 1% cap on exit",
        "Jupiter estimate · Impact 1e2% exceeds the 1% cap on exit",
        "Jupiter estimate · Impact 1.25% exceeds the 1% cap on exit approved",
        "Jupiter estimate · Impact 1.004% exceeds the 1% cap on exit",
        "Impact 1.0040% exceeds the 1% cap on entry · exit quote skipped",
        "Impact 1.00000000000000001% exceeds the 1% cap on entry · exit quote skipped",
        "entry unsupported SOL bridge · Impact 1.00000000000000001% exceeds the 1% cap",
        "Jupiter estimate · Impact 1." + "0" * 32 + "100% exceeds the 1% cap on exit",
    ]
    for text, expected in {**EXACT, **examples}.items():
        if classify(text) != expected:
            raise ValueError(("missed label", text))
    if any(classify(value) != ("unknown", "none") for value in hostile):
        raise ValueError("unsafe label accepted")
    return dict(exact=dict(EXACT), patterns=list(PATTERNS), examples=examples, hostile=hostile)


if __name__ == "__main__":
    print({name: len(items) for name, items in check().items()})
