"""Compare only the two published October-event tables, never a trade ledger."""
from decimal import Decimal
from hashlib import sha256
from pathlib import Path


LAB = Path(__file__).resolve().parents[3]
SOURCES = {
    "live33/ideas/Review.md": "087c8d2f99a69464d54e81d1cd4d3f414e8aa1205d0e7e19a966aba19b2c3236",
    "live33/challenge/next/Review.md": "704b5e51bcf82306d95ed25ed9ee1ca8facf2ec3cf3fd0a08a84e95f78cb1762",
}


def table(name, heading):
    raw = (LAB / name).read_bytes()
    if sha256(raw).hexdigest() != SOURCES[name]:
        raise ValueError("Published table changed")
    block = raw.decode("utf-8-sig").split(heading, 1)[1].split("\n\n", 1)[0]
    rows = [line.strip("| ").split(" | ") for line in block.splitlines() if line.startswith("| ")]
    result = {(feed, fee): values for feed, fee, *values in rows}
    if len(rows) != 4 or set(result) != {(f, c) for f in ("KuCoin", "Binance") for c in ("Base", "Extra")}:
        raise ValueError("Expected four distinct signed comparisons")
    return result


def proof():
    booked = table("live33/ideas/Review.md", "| Signal | Fee | Full gap | ZEC difference | Share | Remaining gap |")
    replay = table("live33/challenge/next/Review.md", "| Signal | Fee | Original | Subtract booked sale | Replay with purchase skipped | Gap reduction |")
    for key, values in replay.items():
        raw, subtraction, chronological = map(Decimal, values[:3])
        old = booked[key]
        if (format(raw, ".6f") != old[0] or format(subtraction, ".6f") != old[3]
                or chronological - subtraction != Decimal("0.000134336700")
                or not 0 < subtraction < chronological < raw):
            raise AssertionError(key)
    return dict(checks=4, published_gap_change_usd="0.000134336700",
                decision="Reuse the booked subtraction once. Chronological omission answers a different question.",
                disproof="The original and booked gaps match the earlier table at its six-decimal precision. Freeing the position admits the October 9 purchase and raises all four signed gaps slightly. The four blank reviews were later.",
                limit="The change describes the KuCoin-minus-Binance execution gap. It cannot measure a single account's gain.",
                fresh_trades=0, live_authority=False)
