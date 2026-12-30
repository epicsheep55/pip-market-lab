"""Daily matched review schedules. No strategy execution or sale reconstruction.

The lookback is the scheduled history, not independent proof of the availability
of price bars. Eligible means the recorded status reached sizing. Busy and
refusal flags are checked for consistency, not rebuilt from a trade ledger.
"""
from collections import Counter
import csv
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import BytesIO, TextIOWrapper
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "source/Plan.md": "c7cee948f3e265dfe054a42bddf22443416b5a0db95fb82217003c1384435420",
    "source/pick.py": "1d87c403dff561b1ddb3b8e71caac6c682ac234a78213a6f35b515b1ba1eb911",
    "source/Inputs.json": "070cabc6bff8b91dbaf97763def0e49643f445677d8b850a6ce951f1e0d86f30",
    "source/Choices.json": "ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c",
    "source/Picks.csv": "25300349d5f50a91ab4ef2e4db39c98424e913425439aa3331cd031a665ed993",
    "source/Cost-inputs.json": "5f88e41b15d5321b4c6a43a018d9d8ce05b6acef86850dfb3ab9340afa9ecf01",
    "source/costs.py": "96ab04fb305a6a9e2889271acafbe25ceca13dfa20f12a98c9547971d6eb316f",
    "source/Receipt.json": "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9",
    "source/Reviews.csv": "cf2169dc75f7ba50698b8811225885250b23887f4e8ff1d3a504226461dadc79",
}
STARTS = {"full": datetime(2025, 8, 1, tzinfo=UTC), "restart": datetime(2026, 8, 1, tzinfo=UTC)}
END = datetime(2026, 12, 1, tzinfo=UTC)
CLOCK = timedelta(hours=6)
PRIOR = timedelta(hours=168)
FEEDS = ("kucoin", "binance")
SYMBOLS = {"", "BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"}
CASES = [(w, f, m) for w in STARTS for f in FEEDS for m in ("0", "200")]
PICK_HEADER = ["decision", *FEEDS]
REVIEW_HEADER = "window signal execution mode micro decision symbol status used".split()


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _load():
    data = {}
    for name, pin in SOURCES.items():
        path = ROOT / name
        _require(path.resolve() == path and path.is_relative_to(ROOT), "unexpected source path")
        raw = path.read_bytes()
        _require(sha256(raw).hexdigest() == pin, "source changed " + name)
        data[path.name] = json.loads(raw) if name.endswith(".json") else raw
    return data


def _chain(data):
    inputs, choices = data["Inputs.json"], data["Choices.json"]
    costs, receipt = data["Cost-inputs.json"], data["Receipt.json"]
    _require(inputs["study"] == SOURCES["source/Plan.md"]
             and inputs["program"] == SOURCES["source/pick.py"]
             and choices["inputs"] == SOURCES["source/Inputs.json"]
             and choices["files"]["Picks.csv"] == SOURCES["source/Picks.csv"]
             and costs["source/Choices.json"] == SOURCES["source/Choices.json"]
             and costs["source/costs.py"] == SOURCES["source/costs.py"]
             and receipt["inputs"] == SOURCES["source/Cost-inputs.json"]
             and receipt["files"]["Reviews.csv"] == SOURCES["source/Reviews.csv"],
             "review and nomination receipts do not link")
    # Inspect source bytes only. Binance uses the prior closes, KuCoin is reused.
    _require(b"168 completed hours of history before each six-hour review" in data["Plan.md"]
             and b"range(d-168*v.H,d,v.H)" in data["pick.py"]
             and b"range(L,U,6*v.H)" in data["pick.py"]
             and b"kucoin=existing['later',d],binance=decided" in data["pick.py"],
             "scheduled lookback or choice provenance changed")


def _rows(raw, header):
    with TextIOWrapper(BytesIO(raw), encoding="ascii", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        _require(next(reader, None) == header, "unexpected columns")
        for row in reader:
            _require(len(row) == len(header), "malformed row")
            yield row


def _stamp(instant):
    return instant.strftime("%Y-%m-%dT%H:%MZ")


def _picks(rows, start, end):
    picks = {}
    expected = start
    for at, left, right in rows:
        _require(expected < end and at == _stamp(expected) and at not in picks,
                 "duplicate, missing or out-of-order pick")
        _require(left in SYMBOLS and right in SYMBOLS, "unknown nomination")
        picks[at] = dict(zip(FEEDS, (left, right)))
        expected += CLOCK
    _require(expected == end, "incomplete pick calendar")
    return picks


def _overlap(picks, start):
    first = _stamp(start)
    events = Counter()
    for at, pair in picks.items():
        if at < first:
            continue
        a, b = pair["kucoin"], pair["binance"]
        if a and b:
            events["same" if a == b else "conflict"] += 1
        elif a or b:
            events["only_kucoin" if a else "only_binance"] += 1
        else:
            events["both_blank"] += 1
    n = events.total()
    return dict(dates=n, kucoin=n - events["both_blank"] - events["only_binance"],
                binance=n - events["both_blank"] - events["only_kucoin"],
                shared=events["same"], union=events["same"] + events["only_kucoin"]
                + events["only_binance"] + 2 * events["conflict"], events=dict(events))


def _flags(symbol, status, used):
    _require((symbol == "") == (status == "blank"), "blank flag contradicts nomination")
    if status in ("blank", "busy", "late"):
        _require(used == "", "unsized observation has a sizing source")
    else:
        _require(status in ("close", "open", "bought")
                 and used in ("first_archive", "first_computed", "first_shared_day"),
                 "unknown status or missing daily sizing source")


def _review(rows, picks, starts, end):
    counters = {case: Counter() for case in CASES}
    for window, signal, execution, mode, micro, at, symbol, status, used in rows:
        if mode != "daily" or signal != execution:
            continue
        case = (window, signal, micro)
        _require(case in counters, "unexpected matched daily case")
        c = counters[case]
        expected = starts[window] + c.total() * CLOCK
        _require(expected < end and at == _stamp(expected), "duplicate, missing or out-of-order review")
        _require(at in picks and symbol == picks[at][signal], "review differs from its elected symbol")
        _flags(symbol, status, used)
        c[status] += 1
    reports = {}
    for (window, feed, micro), c in counters.items():
        start = starts[window]
        slots, remainder = divmod(end - start, CLOCK)
        gaps = slots - c.total()
        _require(not remainder and not gaps and slots > 0, "incomplete daily case")
        result = dict(start=_stamp(start), end_exclusive=_stamp(end), last_review=_stamp(end - CLOCK),
                      first_history_hour=_stamp(start - PRIOR), lookback_hours=168, reviews=c.total(),
                      unique=slots, gaps=gaps, elected=slots - c["blank"],
                      eligible=c["close"] + c["open"] + c["bought"])
        result.update({k: c[k] for k in ("blank", "busy", "late", "close", "open", "bought")})
        reports["|".join((window, feed, micro))] = result
    return reports


def proof():
    data = _load()
    _chain(data)
    picks = _picks(_rows(data["Picks.csv"], PICK_HEADER), STARTS["full"], END)
    for window, start in STARTS.items():
        _require(_overlap(picks, start) == data["Choices.json"]["overlap"][window],
                 "nomination counts differ from their sealed receipt")
    return _review(_rows(data["Reviews.csv"], REVIEW_HEADER), picks, STARTS, END)
