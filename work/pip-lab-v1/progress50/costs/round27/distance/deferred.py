"""Synthetic only. A January sale with two February deposit returns."""
from copy import deepcopy


def example(sample):
    """Invented UTC seconds, amounts and expected return date, with no real claim."""
    packet = deepcopy(sample())
    if packet["synthetic"] is not True or packet["rule"]["venue"] != "synthetic only":
        raise ValueError("synthetic sample required")
    buy, sale, template = packet["events"]
    february = 1_769_904_000  # 2026-02-01 00:00:00 UTC
    sale["at"] = february - 1
    buy["at"] = sale["at"] - 86_400
    packet["signal"]["at"] = buy["at"] - 60
    packet["events"] = [
        buy, sale,
        dict(template, id="r1", amount=40_000, at=february),
        dict(template, id="r2", amount=77_999, at=february + 129_600),
    ]
    packet["as_of"] = february + 129_601
    packet["due_at"] = february + 172_800  # Illustrative expectation, never a cash event.
    return packet


def verify(adapt, sample):
    """Check one month boundary without moving later returns into January."""
    packet = example(sample)
    saved = deepcopy(packet)
    result = adapt(packet)
    envelope = result["envelope"]
    case = envelope["case"]
    row, = case["rows"]
    claim, = envelope["claims"]
    first, second = envelope["refunds"]
    buy, sale = packet["events"][:2]
    raw = (buy["principal"], sum(buy["fees"].values()), buy["rent"],
           sale["minimum"], sum(sale["fees"].values()))
    balances = (row["before"], row["after_entry"], row["after"], result["cash"],
                result["returned"], result["reserved"], result["net"])
    checks = {
        "source preserved": packet == saved and case["rule"] == sample()["rule"],
        "raw micro amounts": raw == (500_000, 2_001, 117_999, 495_001, 502)
                             and all(type(n) is int for n in raw),
        "January purchase": case["rule"]["start"] < row["signal"] == "2026-01-30T23:58:59Z"
                            and row["entry"] == "2026-01-30T23:59:59Z",
        "January exit": row["exit"] == "2026-01-31T23:59:59Z"
                        and sale["at"] - buy["at"] == case["rule"]["hold_seconds"] == 86_400,
        "first February return": (first["sequence"], first["at"], first["amount"])
                                 == (2, "2026-02-01T00:00:00Z", 40_000),
        "second February return": (second["sequence"], second["at"], second["amount"])
                                  == (3, "2026-02-02T12:00:00Z", 77_999),
        "future expectation": claim["refundable_setup"] == 117_999
                              and case["as_of"] == "2026-02-02T12:00:01Z"
                              and claim["due_at"] == "2026-02-03T00:00:00Z",
        "cash and net": balances == (8_000_000, 7_380_000, 7_874_499, 7_992_498,
                                     117_999, 0, -7_502)
                        and all(type(n) is int for n in balances),
        "timed spendable cash": row["after"] + first["amount"] == 7_914_499
                                and 7_914_499 + second["amount"] == result["cash"],
    }
    for label, passed in checks.items():
        if not passed:
            raise AssertionError(label)
    return len(checks)
