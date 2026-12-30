"""Independent reads of archived labels and December schedule controls only."""
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path

LAB = Path(__file__).resolve().parents[4]
WORLD = LAB / "world33"


def pinned(relative, digest):
    raw = (WORLD / relative).read_bytes()
    assert sha256(raw).hexdigest() == digest, relative
    return raw


def clock_checks():
    calendar = pinned("validation/critic/Proof.md",
                      "30e63b731f5baced21e6055f008aca1fd421469305ede2e4b98a08176f83b0d0").decode()
    turn = pinned("year_turn/critic/Review.md",
                  "68a6defc89df48361feff856df34524ddda139b264331481c41716c70ea10634").decode()
    assert "09:30–16:00 Eastern" in calendar and "December 25" in calendar
    assert "January 1 and 18" in turn
    eastern = timezone(timedelta(hours=-5))  # This winter interval only.
    sessions = []
    cases = []
    tick = timedelta(microseconds=1)
    for day in (30, 31):
        start = datetime(2026, 12, day, 9, 30, tzinfo=eastern).astimezone(UTC)
        end = datetime(2026, 12, day, 16, tzinfo=eastern).astimezone(UTC)
        assert start == datetime(2026, 12, day, 14, 30, tzinfo=UTC) and start.weekday() < 5
        assert end == datetime(2026, 12, day, 21, tzinfo=UTC)
        sessions.append((start, end))
        cases.extend(((start - tick, start, False), (start, start, True),
                      (end - tick, end - tick, True), (end - tick, end, False),
                      (end, end, False), (end + tick, end + tick, False),
                      (start + tick, start, False)))
    rollover = datetime(2027, 1, 1, 0, 30, tzinfo=UTC)
    assert rollover.astimezone(eastern).day == 31
    holiday = rollover + timedelta(hours=15)
    cases.extend(((sessions[0][1] - tick, sessions[1][0], False),
                  (sessions[1][1] - tick, rollover, False), (holiday, holiday, False)))
    for event, assessment, expected in cases:
        # Tests session membership only. Quote age and entitlement require other evidence.
        assert any(a <= event <= assessment < b for a, b in sessions) is expected
    return len(cases)


def run():
    directory = json.loads(pinned("dataset/first/inputs/sec.json",
                                  "e9e87a6f8a8a678a7072636fa0c0f67db8a77d603ccf74402ac339bbf151cf33"))
    assert directory["fields"] == ["cik", "name", "ticker", "exchange"]
    securities = directory["data"]
    exact = [(i, r) for i, r in enumerate(securities, 1) if r[2] in {"SPY", "VNQ"}]
    assert exact == [(7040, [884394, "SPDR S&P 500 ETF TRUST", "SPY", "NYSE"])]
    assert all("arca" not in (r[3] or "").lower() for r in securities)
    by_cik = defaultdict(set)
    for cik, _, ticker, _ in securities:
        by_cik[cik].add(ticker)
    repeated = sum(len(v) > 1 for v in by_cik.values())
    assert len(by_cik) == 7930 and repeated == 1418
    assert {"BMO", "SPYU"} <= by_cik[927971] and len(by_cik[927971]) == 45
    nasdaq = pinned("dataset/first/inputs/nasdaq.txt",
                    "8a5f9fe98c6ec5f78ca99d127f34d9df4041474c6ab9c6704ad9129d9c315948").decode()
    similar = [(i, *line.split("|")[:2]) for i, line in enumerate(nasdaq.splitlines(), 1)
               if line.startswith(("SPY", "VNQ"))]
    assert similar == [(4658, "SPYQ", "Tradr 2X Long SPY Quarterly ETF"),
                       (5248, "VNQI", "Vanguard Global ex-U.S. Real Estate ETF")]
    inventory = json.loads(pinned("operator/Listings.json",
                                  "09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21"))
    spy, = (r for r in inventory["rows"] if r["symbol"] in {"SPY", "VNQ"})
    assert (spy["symbol"], spy["issuer_id"], spy["venue"], spy["kind"], spy["subtype"]) == (
        "SPY", "sec:cik:0000884394", "NYSE", "unknown", "issuer_only")
    assert all(spy[k] is None for k in ("etf_flag", "price", "currency", "asof"))
    history = pinned("dataset/history/projection.jsonl",
                     "57ecac887c60f528b4f24b124ac5961a96c141f0aa3025323599176c9b753927")
    labels = Counter((ticker, label) for _, _, _, ticker, label, _ in map(json.loads, history.splitlines())
                     if ticker in {"SPY", "VNQ"})
    assert labels == {("SPY", "STATE STREET SPDR S&P 500 ETF"): 10,
                      ("VNQ", "VANGUARD SPECIALIZED FUNDS VAN"): 9}
    return {"exact_tickers": [spy["symbol"]], "lookalikes": ["SPYQ", "SPYU", "VNQI"],
            "issuer_count": len(by_cik), "multiple_tickers": repeated,
            "settlement_rows": {s: n for (s, _), n in labels.items()},
            "session_cases": clock_checks(), "directory_arca_confirmations": 0,
            "price_observations": 0, "orders": 0}


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
