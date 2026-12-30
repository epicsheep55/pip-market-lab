"""Independent local ZIP to hourly replay and passive SOL controls for PIP-169."""
import csv
import hashlib
import io
import json
import struct
import sys
import zipfile
from collections import Counter
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D, getcontext
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
WORK = LAB.parent
PROTOCOL = "a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0"
SOURCE_PLAN = "6d9a95466095044e18012c741449231c561e30e27e576fd33266cdfa0bad55bd"
CLOCK = "0a0655671c3c56ec2b0e10b5381889914939027e27bcc03929827438376717d7"
LEAD = "90888fd2e6cb606c30b273644c2568b8988e4a574f4775eef440c623461a6b49"
ORIGINAL = "d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e"
RECORD = struct.Struct("<7d")
DATES = {
    "majors": ("2024-07", "2025-08", "2026-02", "2026-08"),
    "solana": ("2024-12", "2025-12", "2026-06", "2026-12"),
}
SYMS = {
    "majors": "BNBUSDT BTCUSDT ETHUSDT SOLUSDT TAOUSDT XRPUSDT ZECUSDT".split(),
    "solana": "BONKUSDC JUPUSDC ORCAUSDC PYTHUSDC RAYUSDC SOLUSDC WIFUSDC".split(),
}
SCENARIOS = {"standard": (20, 3100), "stress": (50, 6200)}


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def read(file, pin):
    blob = file.read_bytes()
    check(digest(blob) == pin, str(file))
    return blob


def stamp(ym):
    return int(datetime.fromisoformat(ym + "-01T00:00:00+00:00").timestamp())


def iso(t):
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def manifests(group, info):
    if group == "majors":
        manifest = WORK / "pip-leap/architecture/manifest.json"
        src = json.loads(read(manifest, info["source"]))["sources"]
        files = {row["file"]: row for row in src}
        check(len(src) == len(files) == 175, "broad manifest")
        return files
    folder = LAB / "teams/tape/output"
    source = read(folder / "SHA256SUMS", info["source"]).decode("ascii")
    pins = {name: h for h, name in (line.split() for line in source.splitlines())}
    src = list(csv.DictReader(io.StringIO(read(folder / "sources.csv", pins["sources.csv"]).decode("ascii"))))
    files = {row["archive"]: row for row in src}
    check(len(src) == len(files) == 198, "USDC manifest")
    return files


def parse(row, t, unit, step):
    check(len(row) == 12 and int(row[0]) == t * unit and int(row[6]) == (t + step) * unit - 1, "open/close time")
    o, h, lo, c, volume, quote, buy_base, buy_quote = map(D, row[1:6] + [row[7], row[9], row[10]])
    n = int(row[8])
    check(n >= 0 and 0 < lo <= min(o, c) <= max(o, c) <= h, "invalid price/count")
    check(0 <= buy_base <= volume and 0 <= buy_quote <= quote, "invalid volume")
    check((n > 0 and min(volume, quote) > 0) or (n == 0 and volume == quote == 0), "count/volume mismatch")
    return (o, h, lo, c, quote, n, buy_quote) if n else None


def rebuild(group, symbol, files, start, end, totals):
    step = 3600 if group == "majors" else 300
    slots = 3600 // step
    if group == "solana":
        base = WORK / "pip-eight-evidence/candles"
    elif symbol == "BTCUSDT":
        base = WORK / "pip-eight-evidence/macro-archive"
    else:
        base = WORK / "pip-leap/architecture/archive"
    cursor = start
    if symbol == "PYTHUSDC":
        cursor += (5 * 24 + 8) * 3600
    if symbol == "ORCAUSDC":
        cursor += (10 * 24 + 8) * 3600
    for t in range(start, cursor, 3600):
        yield t, None, "precoverage", None
    while cursor < end:
        d = datetime.fromtimestamp(cursor, UTC)
        month = d.strftime("%Y-%m")
        next_month = int(((d.replace(day=1, hour=0) + timedelta(days=32)).replace(day=1)).timestamp())
        name = symbol + ("-1h-" if step == 3600 else "-5m-") + month + ".zip"
        meta = files[name]
        raw = read(base / name, meta["sha256"])
        cert = (base / (name + ".CHECKSUM")).read_bytes()
        check(cert.decode("ascii").split() == [meta["sha256"], name], "archive checksum")
        unit = 1000 if d.year < 2025 else 1_000_000
        rows = (next_month - cursor) // step
        if group == "solana":
            check(digest(cert) == meta["checksum_sha256"], "checksum bytes")
            check(meta["first_open"] == iso(cursor) and meta["last_open"] == iso(next_month - step), "hour coverage")
            check(int(meta["rows"]) == rows and meta["unit"] == ("ms" if unit == 1000 else "us"), "source resolution")
        else:
            check(meta["hours"] == meta["bars"] == rows and not meta["inactive"], "hour count")
        totals["monthly_zips"] += 1
        totals["raw_records"] += rows
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            member = name[:-4] + ".csv"
            check(archive.namelist() == [member], "ZIP contents")
            r = csv.reader(io.StringIO(archive.read(member).decode("ascii")), strict=True)
            for t in range(cursor, next_month, 3600):
                active = []
                for i in range(slots):
                    point = parse(next(r), t + i * step, unit, step)
                    if point is not None:
                        active.append((i, point))
                totals["empty_source_records"] += slots - len(active)
                if not active:
                    yield t, None, "inactive", None
                    continue
                b = [row for _, row in active]
                bar = (b[0][0], max(p[1] for p in b), min(p[2] for p in b), b[-1][3],
                       sum(p[4] for p in b), sum(p[5] for p in b), sum(p[6] for p in b))
                yield t, bar, "active" if len(b) == slots else "sparse", active[0][0] * 5 if slots == 12 else None
            check(next(r, None) is None, "extra source rows")
        cursor = next_month
    check(cursor == end, "calendar end")


def observe(count, status, delay, hour):
    count["hours"] += 1
    count[status] += 1
    if delay is not None and delay > 0:
        count["first_slot_idle"] += 1
    if hour in (1, 22, 23):
        tag = "hour%02d_" % hour
        count[tag + "scheduled"] += 1
        count[tag + status] += 1
        if delay is not None and delay > 0:
            count[tag + "delayed"] += 1
            count[tag + "latest_first_slot_min"] = max(delay, count[tag + "latest_first_slot_min"])


def control(prices, left, right, bps, fee):
    missing = [iso(i) for i in range(left + 3600, right, 3600) if prices.get(i) is None]
    a, b = prices.get(left + 3600), prices.get(right - 3600)
    endpoint_net = None
    if a and b:
        ratio = Fraction(str(float(b))) / Fraction(str(float(a)))
        endpoint_net = int(Fraction(620000 * (10000 - bps) ** 2, 10000**2) * ratio) - 620000 - 2 * fee
    if missing:
        return {"missing": missing, "net": None, "lead_convention_net": endpoint_net}
    proceeds = int(D(620000) * (10000 - bps) ** 2 * b / (a * 10000**2))
    net = proceeds - 620000 - 2 * fee
    return {"buy": iso(left + 3600), "sell": iso(right - 3600), "buy_open": str(a), "sell_open": str(b),
            "checked_hours": (right - left) // 3600 - 1, "missing": [], "after_haircuts": proceeds,
            "fixed_total": 2 * fee, "net": net, "end_cash": 8_000_000 + net, "lead_convention_net": endpoint_net}


def audit(group, spec):
    info = json.loads(read(LAB / f"inputs/{group}.json", spec["sources"][group]["json"]))
    tape = read(LAB / f"inputs/{group}.bin", spec["sources"][group]["bin"])
    t0, valid, later, end = map(stamp, DATES[group])
    check((info["start"], info["end"], info["symbols"]) == (t0, end, SYMS[group]), "tape calendar")
    check(info["hours"] == (end - t0) // 3600 and digest(tape) == info["sha"], "binary size")
    files = manifests(group, info)
    windows = {"full": (t0, end), "validation": (valid, later), "later": (later, end)}
    counts = {phase: Counter() for phase in windows}
    details = {}
    prices = {}
    totals = Counter()
    gaps = []
    affected = {"validation": {}, "later": {}}
    warnings = []
    offset = 0
    for sym in info["symbols"]:
        metrics = {phase: Counter() for phase in windows}
        t_expected = t0
        for t, bar, state, delay in rebuild(group, sym, files, t0, end, totals):
            check(t == t_expected, "grid")
            t_expected += 3600
            data = RECORD.pack(*bar) if bar is not None else bytes(RECORD.size)
            check(data == tape[offset:offset + RECORD.size], f"tape mismatch {sym} {iso(t)}")
            offset += RECORD.size
            if state == "inactive":
                gaps.append([sym, iso(t)])
            if sym in ("SOLUSDT", "SOLUSDC"):
                prices[t] = bar[0] if bar else None
            for phase, (left, right) in windows.items():
                if left <= t < right:
                    observe(metrics[phase], state, delay, (t // 3600) % 24)
                    observe(counts[phase], state, delay, (t // 3600) % 24)
                    if phase != "full":
                        hour = (t // 3600) % 24
                        if bar is None and 1 <= hour <= 22:
                            affected[phase].setdefault(sym + "/" + iso(t)[:10], []).append(hour)
                        if delay and hour in (1, 22, 23):
                            warnings.append([sym, iso(t), delay])
        check(t_expected == end, "unseen tail")
        details[sym] = metrics
    check(offset == len(tape), "extra binary data")
    holds = {phase: {case: control(prices, left, right, *costs) for case, costs in SCENARIOS.items()}
             for phase, (left, right) in windows.items() if phase != "full"}
    return {"tape": info["sha"], "manifest": info["source"], "archive_counts": totals, "hours": counts,
            "by_pair": details, "inactive": gaps, "sol_hold": holds, "delayed_first_slot": warnings,
            "gaps_01_through_22": affected}


def compare(report):
    original = json.loads(read(LAB / "run01/receipt.json", ORIGINAL))
    check(original["plan"] == PROTOCOL and sorted(r["worker"] for r in original["records"]) == list(range(1, 13)), "original receipt")
    matched = set()
    for row in original["records"]:
        i = row["worker"]
        data = json.loads(read(LAB / f"run01/arm-{i:02d}.json", row["sha"]))
        for group, source in report.items():
            for outcome in data["books"][group]["outcomes"]:
                phase, case = outcome["phase"], outcome["scenario"]
                if phase not in source["sol_hold"] or case not in SCENARIOS:
                    continue
                predicted = source["sol_hold"][phase][case]["net"]
                check(predicted is not None and outcome["hold_sol"] == predicted, "original hold mismatch")
                check(predicted == source["sol_hold"][phase][case]["lead_convention_net"], "lead control mismatch")
                check((outcome["bps"], outcome["fee"]) == SCENARIOS[case], "original costs")
                matched.add((i, group, phase, case))
    check(len(matched) == 96, "original control count")
    return len(matched)


def test():
    row = "0 100 101 99 100 5 299999 500 3 1 100 0".split()
    check(parse(row, 0, 1000, 300)[0] == 100, "valid fixture")
    for index, value in ((0, "300000"), (6, "300000"), (7, "0"), (8, "0"), (10, "501"), (2, "98")):
        bad = row.copy()
        bad[index] = value
        try:
            parse(bad, 0, 1000, 300)
        except ValueError:
            continue
        raise ValueError("invalid source accepted")
    missing = control({3600: D("1.0"), 10800: D("1.4")}, 0, 14400, 20, 3100)
    check(missing["net"] is None and missing["missing"] == [iso(7200)], "hole repaired")
    check(control({3600: D(1), 7200: D(1)}, 0, 10800, 20, 3100)["net"] == -8678, "flat control")
    return 9


def main():
    check(sys.version_info[:2] == (3, 12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode, "use 3.12 -B -I -S")
    getcontext().prec = 50
    read(HERE / "Plan.md", SOURCE_PLAN)
    read(HERE / "Clock.md", CLOCK)
    read(HERE.parent / "Plan.md", LEAD)
    spec = json.loads(read(LAB / "protocol.json", PROTOCOL))["data"]
    fixtures = test()
    report = {key: audit(key, spec) for key in DATES}
    output = {"units": "integer microdollars except quoted SOL prices", "lead_plan": LEAD, "source_plan": SOURCE_PLAN, "clock": CLOCK,
              "method": digest(Path(__file__).read_bytes()), "protocol": PROTOCOL, "original": ORIGINAL,
              "fixtures": fixtures, "control_matches": compare(report), "groups": report}
    data = (json.dumps(output, sort_keys=True, indent=2) + "\n").encode("ascii")
    dest = HERE / "Evidence.json"
    if not dest.exists():
        with dest.open("xb") as f:
            f.write(data)
    check(dest.read_bytes() == data, "different sealed result")
    print("Evidence SHA-256", digest(data), "control matches", output["control_matches"])
    for group, result in report.items():
        print(group, result["archive_counts"], result["hours"], result["sol_hold"])


if __name__ == "__main__":
    main()
