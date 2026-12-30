"""Independent PIP-200/201 source checker. No provider or production-loader imports.

All actual reads require a separately issued, hash-bound release record. Without
that record only the in-memory parser and synthetic tests are available.
"""
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from collections import Counter
import json
import re
import sys
import zipfile

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
SOURCE = LAB / "later_archive"
WORK = LAB.parent
ORDER = ("BTCUSDT", "SOLUSDT", "BNBUSDT", "ETHUSDT", "XRPUSDT", "TAOUSDT", "ZECUSDT")
ORIGIN = {"BTCUSDT": "pip-eight-evidence/macro-archive",
          "SOLUSDT": "pip-leap/architecture/archive",
          **{x: "pip-lab-v1/sectors/archive" for x in ("BNBUSDT", "ETHUSDT", "XRPUSDT")}}
MONTHS = {"2026-08": 744, "2026-09": 720, "2026-10": 744, "2026-11": 720}
HOST = "data.binance.vision"
LOADER = "839bca4943447e389161dec54505c35bae820ed3edccdb288d0de90c6991ad80"
PLAN = "ea2927f009ae00f909d3580ef4e58308c3a722e9675fb6522be0bf470f1a6341"
TEST = "3adf799760471381d497bd703a71847d41b0dd7ba93ab4695ec4dc6915f44f49"
SCALE = 10**14
EPSILON = SCALE // 10**8
US_HOUR = 3_600_000_000
NUMBER = re.compile(rb"[0-9]{1,25}(?:[.][0-9]{1,14})?")
INTEGER = re.compile(rb"[0-9]{1,25}")
SHA = re.compile(r"[0-9a-f]{64}")


class Failure(ValueError):
    pass


def need(condition, problem):
    if not condition:
        raise Failure(problem)


def digest(b):
    return sha256(b).hexdigest()


def canon(data):
    return (json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")


def unique_json(b):
    def pairs(values):
        out = dict(values)
        need(len(out) == len(values), "duplicate JSON keys")
        return out
    return json.loads(b, object_pairs_hook=pairs, parse_constant=lambda _: need(False, "invalid JSON number"))


def expected(symbol, month):
    need(symbol in ORDER and month in MONTHS, "scope")
    name = f"{symbol}-1h-{month}.zip"
    return {"symbol": symbol, "month": month, "file": name, "origin": ORIGIN.get(symbol, HOST),
            "archive": f"https://{HOST}/data/spot/monthly/klines/{symbol}/1h/{name}", "hours": MONTHS[month]}


def clock(month):
    need(month in MONTHS, "calendar")
    start = datetime.strptime(month + "-01", "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return int(start.timestamp()) * 1_000_000


def fixed(value):
    need(NUMBER.fullmatch(value) is not None, "number")
    whole, sep, frac = value.partition(b".")
    return int(whole) * SCALE + (int(frac.ljust(14, b"0")) if sep else 0)


def within(low, high, units, quote, dust):
    return (999 * low * max(0, units - dust) <= 1000 * (quote + dust) * SCALE
            and 1000 * max(0, quote - dust) * SCALE <= 1001 * high * (units + dust))


def check_row(tokens, instant):
    need(len(tokens) == 12, "fields")
    for j in (0, 6, 8):
        need(INTEGER.fullmatch(tokens[j]) is not None, "integer")
    need(int(tokens[0]) == instant and int(tokens[6]) == instant + US_HOUR - 1, "clock")
    op, hi, lo, close, vol, quote, buys, buy_quote, _ = (
        fixed(tokens[k]) for k in (1, 2, 3, 4, 5, 7, 9, 10, 11))
    need(0 < lo <= op <= hi and lo <= close <= hi, "price bounds")
    need(int(tokens[8]) > 0 and min(vol, quote) > 0, "inactive")
    need(0 <= buys <= vol and 0 <= buy_quote <= quote, "component bounds")
    need(within(lo, hi, vol, quote, 0), "total notional")
    used = [0, 0]
    for i, (base, amount) in enumerate(((buys, buy_quote), (vol - buys, quote - buy_quote))):
        need(within(lo, hi, base, amount, EPSILON), "buy notional" if i == 0 else "residual notional")
        used[i] = int(not within(lo, hi, base, amount, 0))
    return tuple(used)


def inspect(symbol, month, payload, checksum):
    meta = expected(symbol, month)
    filename = meta["file"]
    need(0 < len(payload) <= 250000 and 0 < len(checksum) <= 256, "input size")
    need(checksum.split() == [digest(payload).encode("ascii"), filename.encode("ascii")], "checksum")
    with zipfile.ZipFile(BytesIO(payload)) as z:
        need(len(z.infolist()) == 1, "one member")
        member = z.infolist()[0]
        need(member.filename == member.orig_filename == filename[:-4] + ".csv" and not member.is_dir(), "member")
        need(0 < member.file_size <= 350000 and not member.flag_bits & 1 and
             member.compress_type in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED), "member size or type")
        with z.open(member) as f:
            body = f.read(350001)
        need(len(body) == member.file_size, "expanded size")
    # Strict bare Binance numeric fields. Quoted CSV is flagged for review.
    lines = body.split(b"\n")
    if lines and not lines[-1]:
        lines.pop()
    n = meta["hours"]
    need(len(lines) == n, "incomplete month")
    base_time = clock(month)
    dust = [0, 0]
    for offset, line in enumerate(lines):
        try:
            buy, rest = check_row(line.removesuffix(b"\r").split(b","), base_time + US_HOUR * offset)
        except Failure as exc:
            raise Failure(f"{filename}: row {offset + 1}: {exc}") from None
        dust[0] += buy
        dust[1] += rest
    receipt = dict(meta, bars=n, inactive=0, missing=0, sha256=digest(payload), checksum_sha256=digest(checksum))
    audit = dict(file=filename, first_open_us=base_time, last_close_us=base_time + n * US_HOUR - 1,
                 hours=n, buy_uses_dust=dust[0], residual_uses_dust=dust[1], source=meta["origin"],
                 csv_sha256=digest(body), zip_sha256=digest(payload), checksum_sha256=digest(checksum))
    return receipt, audit


def local_bytes(path, limit, pin=None):
    need(path.resolve() == path and path.is_file() and not path.is_symlink() and
         0 < path.stat().st_size <= limit, "file or size")
    with path.open("rb") as src:
        b = src.read(limit + 1)
    need(0 < len(b) <= limit and (pin is None or digest(b) == pin), "file pin")
    return b


def check_source_code():
    for name, pin in (("Plan.md", PLAN), ("checked.py", LOADER), ("test_checked.py", TEST)):
        local_bytes(SOURCE / name, 64000, pin)


def schedule():
    return [expected(s, m) for s in ORDER for m in MONTHS]


def envelope(record, started, release):
    need(set(record) == {"freeze", "start", "end", "complete", "error", "requests", "hours", "sources"},
         "manifest schema")
    need(record["complete"] is True and record["error"] is None, "incomplete manifest")
    need(type(record["requests"]) is int and record["requests"] == 16, "request count")
    need(type(record["hours"]) is int and record["hours"] == 20496, "hour count")
    need(record["freeze"] == release["freeze"] and
         started == {"freeze": record["freeze"], "start": record["start"]}, "start or seal")
    a, b = (datetime.fromisoformat(record[k]) for k in ("start", "end"))
    need(a.utcoffset() == b.utcoffset() == timedelta(0) and b >= a, "UTC span")
    # Loader paces the 16 loop calls by 1.2 s. Total span cannot prove individual times.
    need((b - a).total_seconds() >= 18, "elapsed time inconsistent with pace")
    need(len(record["sources"]) == 28, "pair count")
    for item, ref in zip(record["sources"], schedule(), strict=True):
        need(all(item.get(k) == v for k, v in ref.items()), "source or prior policy")
        for key in ("hours", "bars", "inactive", "missing"):
            need(type(item[key]) is int, "numeric metadata")
        need(item["bars"] == item["hours"] and item["missing"] == item["inactive"] == 0, "unusable bars")
        need(all(SHA.fullmatch(item[k]) for k in ("sha256", "checksum_sha256")), "digest form")


def release_guard(manifest_pin):
    """Do not even resolve the data files until the operator's two-seal release is recorded."""
    need(SHA.fullmatch(manifest_pin) is not None, "pin syntax")
    rel = unique_json(local_bytes(HERE / "Release.json", 100000))
    need(rel["both_studies_sealed"] is True and rel["manifest"] == manifest_pin and
         rel["checker"] == digest(Path(__file__).read_bytes()) and SHA.fullmatch(rel["freeze"]), "release")
    return rel


def frozen_studies(release):
    check_source_code()
    freeze = unique_json(local_bytes(SOURCE / "Freeze.json", 100000, release["freeze"]))
    need(freeze["loader"] == LOADER and freeze["plan"] == PLAN, "loader or plan identity")
    methods = freeze["study_files"]
    need(isinstance(methods, dict) and methods and sorted(methods) == sorted(release["approved_paths"]),
         "study source inventory")
    for key, pin in methods.items():
        name = LAB / key
        need(name.resolve().is_relative_to(LAB) and name.suffix.lower() in {".md", ".py", ".json", ".sha256"}
             and SHA.fullmatch(pin), "method scope")
        local_bytes(name, 2000000, pin)
    return len(methods)


def released(manifest_pin):
    release = release_guard(manifest_pin)
    n_files = frozen_studies(release)
    raw = local_bytes(SOURCE / "Manifest.json", 100000, manifest_pin)
    manifest = unique_json(raw)
    start = unique_json(local_bytes(SOURCE / "Started.json", 100000))
    envelope(manifest, start, release)
    expected_names = {x["file"] + suffix for x in schedule() for suffix in ("", ".CHECKSUM")}
    found = {p.name for p in SOURCE.iterdir() if p.name.upper().endswith((".ZIP", ".CHECKSUM"))}
    need(found == expected_names, "unexpected or missing pair")
    coverage = Counter()
    evidence = []
    prior_matches = 0
    for spec, recorded in zip(schedule(), manifest["sources"], strict=True):
        symbol = spec["symbol"]
        name = spec["file"]
        b = local_bytes(SOURCE / name, 250000, recorded["sha256"])
        side = local_bytes(SOURCE / (name + ".CHECKSUM"), 256, recorded["checksum_sha256"])
        if symbol in ORIGIN:
            prior = WORK / ORIGIN[symbol]
            need(local_bytes(prior / name, 250000) == b and local_bytes(prior / (name + ".CHECKSUM"), 256) == side,
                 "prior bytes differ")
            prior_matches += 1
        result, detail = inspect(symbol, spec["month"], b, side)
        need(canon(result) == canon(recorded), "recomputed row differs")
        coverage[symbol] += result["hours"]
        evidence.append(detail)
    need(prior_matches == 20 and coverage == Counter({s: 2928 for s in ORDER}), "symbol coverage")
    return dict(checker=digest(Path(__file__).read_bytes()), release=digest((HERE / "Release.json").read_bytes()),
                loader=LOADER, plan=PLAN, manifest=manifest_pin, freeze=release["freeze"],
                methods_checked=n_files, pairs=len(evidence), archived_pairs_equal=prior_matches,
                new_pairs=8, requests_reported=manifest["requests"], first=manifest["start"], end=manifest["end"],
                hours=dict(coverage), total=sum(coverage.values()), evidence=evidence,
                split_tolerance_uses={k: sum(v[k] for v in evidence)
                                      for k in ("buy_uses_dust", "residual_uses_dust")},
                limits="Offline checksum and clock agreement. Request timings, remote provenance, pricing, and fills "
                       "are not independently established by a file hash.")


if __name__ == "__main__":
    need(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and
         sys.version_info[:2] == (3, 12), "Python 3.12 -I -B -S")
    need(len(sys.argv) in (3, 4) and sys.argv[1] == "--released" and sys.argv[3:] in ([], ["--record"]),
         "explicit release required")
    data = canon(released(sys.argv[2]))
    dest = HERE / "Audit.json"
    if sys.argv[3:]:
        with dest.open("xb") as fh:
            fh.write(data)
    need(dest.read_bytes() == data, "audit mismatch")
    print("Independent audit PASS", digest(data))
