"""Verify the retained anonymous projection and replay the sealed second reader only."""
from datetime import UTC, datetime
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path


BASE = Path(__file__).resolve().parents[3]
PLAN = "steps/window/Plan.md"
ROWS = "steps/window/Rows.json"
COUNTS = "steps/window/Counts.json"
AGREEMENT = "steps/window/Agreement.json"
CONFIRM = "steps/window/confirm.py"
READER = "evidence/round36/second.py"
RESULT = "evidence/round36/Result.json"
SOURCES = {
    PLAN: "e0cd485d42c75b655bf72c30e2006ebbd6f2eded549a37590df4d537a835cd76",
    ROWS: "81d49f7f978b99bd64f951aad278a314aad99205b63a84b20fdb329cc15f91e5",
    COUNTS: "a833a6975fa16a3b81689a20b6ac76b010692feadf8865e2801ce1fe5a8de2f7",
    AGREEMENT: "724dbfd07b735e746301c99b56ace4b7a428e9979746a775c3fa114f66b2b5b6",
    CONFIRM: "8849d89087c837a8b06d21b8f8ad8c966ed7a4d42024bdf787de1b51cdc27ba0",
    READER: "4f2488121a02e6f05d6bdf23f3cf77de54ebdc807a9a10c40155348070acdbe8",
    RESULT: "4372ef612f9429e393a0e90943ab8b08ec0136b3abaa503284187f243ce951ad",
}
START = int(datetime(2026, 12, 29, 23, 23, tzinfo=UTC).timestamp())
END = START + 1800
TOLERANCE = Decimal("0.0000005")
LIMITS = {"start_gap_s": 90, "end_gap_s": 90, "max_gap_s": 120}


def _need(ok, why):
    if not ok:
        raise ValueError(why)


def _canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, ensure_ascii=False, separators=(",", ":"))


def _load():
    blobs = {}
    for name in SOURCES:
        path = BASE/name
        _need(path.resolve() == path, "unexpected path " + name)
        blobs[name] = path.read_bytes()
    return blobs


def _verify(blobs):
    for name, expected in SOURCES.items():
        _need(name in blobs and sha256(blobs[name]).hexdigest() == expected, "changed file " + name)
    # No code from the first reader or prior reconciliation runs here.
    code = {"__file__": str(BASE/READER), "__name__": "_sealed_second"}
    exec(compile(blobs[READER], str(BASE/READER), "exec"), code)
    _need(code["PLAN"] == SOURCES[PLAN] and (code["START"], code["END"]) == (START, END),
          "reader plan or UTC clock changed")
    return code


def _links(agreement, counts):
    for key, name in (("rows", ROWS), ("counts", COUNTS), ("second", READER), ("independent", RESULT)):
        _need(agreement[key] == SOURCES[name], "agreement pin mismatch " + key)
    _need(counts["rows"] == SOURCES[ROWS] and counts["attempt"] == agreement["attempt"],
          "projection references disagree")
    _need(counts["public_only"] is counts["disarmed_before"] is counts["disarmed_after"] is True
          and counts["automatic_credit"] is False, "recorded scope mismatch")
    _need(agreement["reviewed_market"] is agreement["price_credit"] is agreement["cost_credit"] is False,
          "prior credit changed")


def _gaps(times):
    return dict(start_gap_s=times[0]-START, end_gap_s=END-times[-1],
                max_gap_s=max(b-a for a, b in zip(times, times[1:])))


def _clock(rows, primary, secondary):
    _need(set(primary) == set(secondary) == set(LIMITS) | {"ok"}
          and primary["ok"] is secondary["ok"] is True, "coverage status differs")
    times = [r["at"] for r in rows]
    _need(len(times) >= 2 and START <= times[0] <= times[-1] < END
          and all(a <= b for a, b in zip(times, times[1:])), "clock out of range or order")
    binary = _gaps(times)
    decimal = _gaps([Fraction(str(t)) for t in times])
    differences = {}
    for key, limit in LIMITS.items():
        _need(0 <= binary[key] <= limit and 0 <= decimal[key] <= limit, "clock coverage failed " + key)
        _need(_canonical(binary[key]) == _canonical(primary[key]), "primary clock differs " + key)
        _need(_canonical(float(decimal[key])) == _canonical(secondary[key]), "second clock differs " + key)
        delta = abs(Decimal(str(primary[key])) - Decimal(str(secondary[key])))
        _need(delta <= TOLERANCE, "clock tolerance exceeded " + key)
        differences[key] = format(delta, "f")
    return dict(counts_seconds={k: str(primary[k]) for k in LIMITS},
                result_seconds={k: str(secondary[k]) for k in LIMITS},
                absolute_difference_seconds=differences, tolerance_seconds=format(TOLERANCE, "f"),
                max_difference_seconds=format(max(map(Decimal, differences.values())), "f"),
                exception="Only the three gap values differ. Binary timestamp subtraction reproduces Counts. "
                          "Subtracting the displayed decimal timestamps as fractions reproduces Result.")


def _compare(rows, generated, recorded, counts, agreement):
    _links(agreement, counts)
    _need(_canonical(generated) == _canonical(recorded), "second replay differs from Result")
    primary, secondary = dict(counts["study"]), dict(generated)
    clock = _clock(rows, primary.pop("coverage"), secondary.pop("coverage"))
    _need(_canonical(primary) == _canonical(secondary), "non-clock discrepancy")
    for key in ("first", "first_50", "first_usable", "verified_trades", "live_authority"):
        _need(_canonical(agreement[key]) == _canonical(secondary[key]), "prior decision differs " + key)
    _need(secondary["all"]["rows"] == len(rows) and not secondary["qualified"]
          and secondary["first"] is None and secondary["verified_trades"] == 0
          and secondary["live_authority"] is False, "prior scope discrepancy")
    return dict(agreement=SOURCES[AGREEMENT], projection=SOURCES[ROWS], reader=SOURCES[READER],
                result=SOURCES[RESULT], counts=SOURCES[COUNTS], plan=SOURCES[PLAN],
                start_utc="2026-12-29T23:23:00Z", end_exclusive_utc="2026-12-29T23:53:00Z",
                rows=len(rows), replay_exact=True, nonclock_exact=True, coverage_ok=True, clock=clock,
                first=secondary["first"], qualified=len(secondary["qualified"]),
                verified_trades=secondary["verified_trades"], live_authority=secondary["live_authority"],
                scope="Read-only replay of the anonymous projection. No source log or new observation was used.")


def proof():
    blobs = _load()
    reader = _verify(blobs)
    rows, recorded, counts, agreement = (reader["decode"](blobs[n]) for n in (ROWS, RESULT, COUNTS, AGREEMENT))
    _links(agreement, counts)
    return _compare(rows, reader["calculate"](rows), recorded, counts, agreement)


if __name__ == "__main__":
    print(json.dumps(proof(), indent=2))
