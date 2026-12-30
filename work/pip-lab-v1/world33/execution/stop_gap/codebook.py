"""Classify existing TWSE daily-file symbols only. Never validate listing existence."""
import re

UNKNOWN = ("unknown", None)


def classify(symbol):
    """Return (kind, ISO currency or None). No trimming, case folding or numeric coercion."""
    if type(symbol) is not str or not symbol.isascii() or not 4 <= len(symbol) <= 6:
        return UNKNOWN
    if re.fullmatch(r"00[0-9]{3}[CKMSV]", symbol):
        # Special foreign-currency ETF codes do not establish the actual currency.
        return "fund", None
    if re.fullmatch(r"00(?:[0-9]{2,4}|[0-9]{3}[ABDLRTU])", symbol):
        return ("fund", "TWD") if symbol.strip("0") else UNKNOWN
    if re.fullmatch(r"01[0-9]{3}T", symbol):
        return "reit", "TWD"
    if re.fullmatch(r"02[0-9]{3}[0-9BLRS]", symbol):
        return "other", "TWD"  # TWSE ETN trading rules, Article 8, NT$ per unit.
    if re.fullmatch(r"91(?:[0-9]{2}|[0-9]{4})", symbol):
        return "other", "TWD"  # Taiwan depositary receipt, not a US ADR
    if symbol.startswith(("91", "92")):
        # Older TDR assignments/reservations overlap the four-digit pattern.
        return UNKNOWN
    if re.fullmatch(r"[1-9][0-9]{3}", symbol):
        return "common", "TWD"
    if re.fullmatch(r"[1-9][0-9]{3}(?:[A-Y]|Z[1-9]|G[A-C])", symbol):
        return "preferred", "TWD"
    return UNKNOWN


def check():
    groups = {
        ("common", "TWD"): ("1101", "2330", "3008", "9802"),
        ("preferred", "TWD"): ("1101A", "2881B", "1234X", "1234Y", "1234Z1",
                               "1234Z9", "1234GA", "1234GC"),
        ("fund", "TWD"): ("0050", "006208", "00878", "009800", "00980A", "00980D",
                          "00631L", "00632R", "00635U", "00720B", "00980T"),
        ("fund", None): ("00625K", "00720C", "00631M", "00632S", "00635V"),
        ("reit", "TWD"): ("01001T",),
        ("other", "TWD"): ("9103", "910322", "020000", "02001L", "02001R", "02001B",
                           "02001S"),
        UNKNOWN: (None, True, 2330, "", "0000", "50", "２３３０", " 2330", "2330\n",
                  "1101a", "1101Z", "1101Z0", "1101GD", "1101G2", "1101F2",
                  "11011", "110101", "9201", "9299", "03001T", "00980Q", "01001P",
                  "02001T", "A00000", "US:2330"),
    }
    for expected, examples in groups.items():
        for symbol in examples:
            assert classify(symbol) == expected, repr(symbol)
    return dict(synthetic_examples=sum(map(len, groups.values())), unknown=len(groups[UNKNOWN]),
                foreign_currency_held=len(groups[("fund", None)]))


if __name__ == "__main__":
    import json
    print(json.dumps(check(), sort_keys=True))
