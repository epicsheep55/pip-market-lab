"""Exercise the intake at its command boundary on isolated, invented data only."""
import contextlib
import importlib.util
import io
import json
import re
import sys
import tempfile
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rebuild import TICKERS, SECTORS, baseline, canonical, check, compare, dates_us, digest, history, reconstruct

ENGINE = HERE.parent / "intake.py"
START = "2026-07-20"
END = "2026-07-21"
TAIL = "2026-07-22"
OPEN = dates_us(date(2025, 1, 1), date.fromisoformat(TAIL))
FIRST = OPEN[OPEN.index(START) - 252]


def invented():
    """Make SPY exactly flat, then above its mean. Five of nine sectors rise."""
    prices = [",".join(["Date", *TICKERS])]
    sessions = ["Date,Status"]
    day = date.fromisoformat(FIRST)
    k = 0
    while day.isoformat() <= TAIL:
        d = day.isoformat()
        day += timedelta(days=1)
        sessions.append(d + (",OPEN" if d in OPEN else ",CLOSED"))
        if d in OPEN:
            levels = []
            for i, s in enumerate(TICKERS):
                if s == "SPY":
                    text = "100" if d <= START else "101"
                else:
                    slope = 1 if s in SECTORS[:5] or (s not in SECTORS and i % 2) else -1
                    amount = 10000 + 100 * i + slope * k
                    text = f"{amount // 100}.{amount % 100:02}"
                levels.append(text)
            prices.append(",".join([d, *levels]))
            k += 1
    return prices, sessions


PRICES, SESSIONS = invented()


def change(rows, idx, col, value):
    new = rows[:]
    parts = new[idx].split(",")
    parts[col] = value
    new[idx] = ",".join(parts)
    return new


def bundle(root, label, *, end=END, parent=None, supplied=False, prices=None, sessions=None,
           fields=None, omit=None, corrupt=None, crlf=False):
    folder = root / ("inbox" if supplied else "fixtures") / label
    folder.mkdir(parents=True)
    sep = "\r\n" if crlf else "\n"

    def encode(lines):
        return (sep.join(lines) + sep).encode("ascii")

    def until(lines):
        return lines[:1] + [line for line in lines[1:] if line[:10] <= end]

    p = encode(until(PRICES) if prices is None else prices)
    s = encode(until(SESSIONS) if sessions is None else sessions)
    record = {
        "schema": "pip248-v1",
        "kind": "provided" if supplied else "invented",
        "source_id": "test-source" if supplied else "invented-prices",
        "calendar_id": "test-calendar" if supplied else "invented-calendar",
        "permission": "private-research" if supplied else "invented-only",
        "basis": "USD-split-and-distribution-adjusted-close",
        "venue": "US-equity-session",
        "reviewed_actions": True, "new_splits": False, "revisions": False, "independent_calendar": True,
        "first": FIRST, "last": end, "published_utc": end + "T22:00:00Z",
        "prices_sha256": digest(p), "sessions_sha256": digest(s), "previous_certificate_sha256": parent,
    }
    if fields:
        record.update(fields)
    if omit:
        del record[omit]
    cert = canonical(record)
    if corrupt:
        cert = corrupt(cert)
    for name, data in [("Prices.csv", p), ("Sessions.csv", s), ("Certification.json", cert)]:
        (folder / name).write_bytes(data)
    return digest(cert)


def saved(root):
    return {f.relative_to(root).as_posix(): digest(f.read_bytes())
            for f in (root / "reports").rglob("*") if f.is_file()}


def describe(mode, end, label="", cert="", invented_replay=False):
    args = [mode, "--as-of", end]
    if mode != "archive":
        args.extend(["--bundle", label, "--certificate-sha256", cert])
    if invented_replay:
        args.append("--invented")
    return args


class Check:
    def __init__(self):
        spec = importlib.util.spec_from_file_location("independent_intake", ENGINE)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        self.run = mod.run
        self.tests = {}
        self.comparisons = []

    def invoke(self, root, name, should_pass, *args):
        check(name not in self.tests, "duplicate test name")
        before = saved(root)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            result = self.run(describe(*args), root=root)
        after = saved(root)
        status = json.loads(out.getvalue())
        check(status["actions"] == 0 and status["status"] == ("recorded" if result == 0 else "withheld"), "command status")
        if any(after.get(key) != value for key, value in before.items()):
            self.tests[name] = "FAILED changed a saved file"
        elif result != (0 if should_pass else 2):
            self.tests[name] = "FAILED unexpected rejection" if should_pass else "FAILED false acceptance"
        elif not should_pass and after != before:
            self.tests[name] = "FAILED wrote a file on rejection"
        else:
            self.tests[name] = "accepted" if should_pass else "withheld"
        return result

    def verify(self, folder, prices, end, context):
        result = json.loads((folder / "Summary.json").read_bytes())
        daily = (folder / "Daily.md").read_text(encoding="utf-8")
        receipt = json.loads((folder / "Receipt.json").read_bytes())
        seal = receipt.pop("seal")
        check(digest(canonical(receipt)) == seal, "receipt mismatch")
        check(receipt["files"] == {n: digest((folder / n).read_bytes()) for n in ("Daily.md", "Summary.json")}, "file mismatch")
        check(result["kind"] == ("provided" if context.startswith("supplied") else context.split()[0]), "kind")
        check(result["actions"] == 0 and result["reference"] == "SPY", "summary activity or reference")
        check(end in daily and all(t in daily for t in TICKERS), "report coverage")
        if context.startswith("invented"):
            check("invented" in daily.lower() and "invented" in str(result).lower(), "fixture label missing")
        computed = reconstruct(prices, end)
        evidence = compare(computed, result, compact=True)
        def percent(text, suffix):
            q = round(Fraction(text) * 100)
            return ("+" if q > 0 else "-" if q < 0 else "") + f"{abs(q)//100}.{abs(q)%100:02}" + suffix
        table = {}
        for line in daily.splitlines():
            if line.startswith("| ") and " · " in line:
                cells = [v.strip() for v in line.strip("|").split("|")]
                sym = cells[0].split()[0]
                check(sym not in table, "duplicate listing")
                table[sym] = cells[1:]
        check(len(table) == 24, "unexpected listing count")
        for row in computed["instruments"]:
            check(row["close"] not in daily and row["sma_200"] not in daily, "raw adjusted levels in report")
            visible = [percent(row[f"return_{n}_pct"], "%") for n in (21, 63, 252)]
            visible += [percent(row["excess_63_pp"], " pp"), percent(row["drawdown_252_pct"], "%"),
                        "Yes" if row["above_sma_200"] else "No"]
            check(table[row["ticker"]] == visible, "table rounding or alignment")
        evidence.update(markdown_cells=24 * 6, receipt_verified=True)
        self.comparisons.append(dict(context=context, **evidence))

    def archives(self, root):
        prices, reference = baseline()
        check(json.loads((HERE / "Baseline.json").read_bytes()) == reference, "baseline changed")
        for end in ("2015-12-31", "2020-03-16", "2026-07-17"):
            self.invoke(root, f"archive {end}", True, "archive", end)
            self.verify(root / "reports" / "archive" / end, prices, end, "archive")
        keep = saved(root)
        self.invoke(root, "repeat same archive", True, "archive", "2026-07-17")
        check(saved(root) == keep, "repeat archive changed files")
        for bad in ("2026-07-20", "2026-07-04", "2026-07-03", "2026-02-29", "2999-12-31", "20260717"):
            self.invoke(root, f"absent or malformed cutoff {bad}", False, "archive", bad)
        (root / "reports" / "archive" / "2026-07-17" / "Daily.md").write_bytes(b"deliberate change")
        self.invoke(root, "changed saved markdown", False, "archive", "2026-07-17")

    def initial_checks(self, root):
        # Every malformed CSV is independently re-hashed to exercise validation below the digest check.
        counter = 0

        def bad(name, **kwargs):
            nonlocal counter
            counter += 1
            where = root / str(counter)
            where.mkdir(parents=True)
            cert = bundle(where, "test", **kwargs)
            self.invoke(where, name, False, "demo", kwargs.get("end", END), "test", cert)

        for key, value in [
            ("schema", "pip248-v2"), ("kind", "provided"), ("permission", "private-research"),
            ("basis", "raw-close"), ("venue", "foreign-session"), ("independent_calendar", False),
            ("calendar_id", "invented-prices"), ("source_id", "other"), ("reviewed_actions", False),
            ("new_splits", True), ("revisions", True), ("reviewed_actions", 1), ("new_splits", 0),
            ("independent_calendar", 1), ("revisions", 0), ("extra_field", "extra"), ("first", OPEN[0]),
            ("last", TAIL), ("previous_certificate_sha256", "d" * 64),
            ("published_utc", END + "T21:59:59Z"), ("published_utc", "2999-12-31T22:00:00Z"),
            ("published_utc", END + "T22:00:00+00:00"), ("prices_sha256", "1" * 64), ("sessions_sha256", "d" * 64)
        ]:
            bad(f"certificate {key} {value!r}", fields={key: value})
        bad("missing permission", omit="permission")
        bad("duplicate permission declaration", corrupt=lambda d: b'{"permission":"invented-only",' + d[1:])
        bad("truncated certificate", corrupt=lambda d: d[:-1])
        bad("too few sessions", end=OPEN[OPEN.index(START) - 1])
        bad("future dates declared", fields={"last": "2999-12-31", "published_utc": "2999-12-31T22:00:00Z"})
        p, s = PRICES[:-1], SESSIONS[:-1]
        for test, text in [("missing", ""), ("negative", "-5"), ("zero", "0"), ("infinite", "Inf"),
                           ("nonnumeric", "NaN"), ("exponent", "1e2"), ("extra column", "99,0"),
                           ("leading space", " 100"), ("quoted", '"100"'), ("plus sign", "+100")]:
            bad(f"{test} price", prices=change(p, 2, 1, text))
        for text in ("75", "125", "74.99999", "125.00001", "10", "1000"):
            bad(f"split or shock from 100 to {text}", prices=change(p, -1, TICKERS.index("SPY") + 1, text))
        bad("duplicate ticker", prices=change(p, 0, 1, "SPY"))
        bad("symbol case", prices=change(p, 0, 1, "cost"))
        bad("unknown symbol", prices=change(p, 0, 1, "XYZ"))
        bad("duplicate trade date", prices=change(p, -1, 0, START))
        bad("inverted dates", prices=p[:12] + [p[13], p[12]] + p[14:])
        bad("single order date malformed", prices=change(p, -1, 0, END.replace("-", "")))
        bad("repeated entire price vector", prices=p[:-1] + [END + p[-2][10:]])
        bad("missed trading row", prices=p[:4] + p[5:])
        bad("missing calendar line", sessions=s[:9] + s[10:])
        bad("duplicate calendar line", sessions=s[:4] + s[3:])
        bad("wrong calendar marker", sessions=change(s, 2, 1, "open"))
        bad("calendar and prices jointly omit an open day", prices=p[:6] + p[7:],
            sessions=[row.replace("OPEN", "CLOSED") if row[:10] == p[6][:10] else row for row in s])
        for d in ("2026-07-03", "2026-07-04"):
            # Price and calendar agree about the spurious session. A separately checked calendar must still object.
            i = next(j for j in range(1, len(p)) if p[j][:10] > d)
            extra = d + ",101.77" + p[i][p[i].index(",", 11):]
            bad(f"spurious open {d}", prices=p[:i] + [extra] + p[i:],
                sessions=[row.replace("CLOSED", "OPEN") if row[:10] == d else row for row in s])

        clean = root / "control"
        cert = bundle(clean, "test")
        self.invoke(clean, "wrong certificate hash", False, "demo", END, "test", "0" * 64)
        self.invoke(clean, "mismatched cutoff", False, "demo", START, "test", cert)
        self.invoke(clean, "unaccepted replay", False, "replay", END, "test", cert, True)
        (clean / "fixtures" / "test" / "extra.csv").write_bytes(b"unrelated")
        self.invoke(clean, "unexpected fourth file", False, "demo", END, "test", cert)
        rejected = root / "mixed"
        mixed_cert = bundle(rejected, "bad", supplied=True,
                            fields={"kind": "invented", "source_id": "invented-prices",
                                    "calendar_id": "invented-calendar", "permission": "invented-only"})
        self.invoke(rejected, "invented bundle in supplied lane", False, "import", END, "bad", mixed_cert)
        for text in ("75.00001", "124.99999"):
            where = root / ("inside" + text[:2])
            cert = bundle(where, "test", prices=change(p, -1, TICKERS.index("SPY") + 1, text))
            self.invoke(where, f"inside move threshold {text}", True, "demo", END, "test", cert)

    def sequence(self, root, supplied):
        mode = "import" if supplied else "demo"
        lane = "inbox" if supplied else "fixtures"
        context = "supplied interface on synthetic bytes" if supplied else "invented"
        seed = bundle(root, "seed", end=START, supplied=supplied)
        self.invoke(root, f"{mode} first 253 sessions", True, mode, START, "seed", seed)
        base = root / "reports" / mode
        self.verify(base / START, history((root / lane / "seed" / "Prices.csv").read_bytes()), START, context)
        self.invoke(root, f"{mode} stale repeat", False, mode, START, "seed", seed)
        revision = change(PRICES[:-1], 2, 1, "99.98")
        cases = [
            ("revised opening observations", {"prices": revision}),
            ("stale prefix", {"end": START}),
            ("wrong lineage", {"parent": "0" * 64}),
            ("absent lineage", {"parent": None}),
            ("changed first session", {"prices": [PRICES[0], *PRICES[2:-1]],
              "sessions": [SESSIONS[0]] + [line for line in SESSIONS[1:-1] if line[:10] >= PRICES[2][:10]],
              "fields": {"first": PRICES[2][:10]}}),
        ]
        if supplied:
            cases.extend([
                ("provider change", {"fields": {"source_id": "provider-alternate"}}),
                ("calendar source change", {"fields": {"calendar_id": "dates-alternate"}}),
                ("same calendar and price provider", {"fields": {"calendar_id": "test-source"}}),
                ("adjustment basis change", {"fields": {"basis": "USD-split-adjusted-close"}}),
                ("permission removed", {"fields": {"permission": "denied"}}),
            ])
        for i, (name, edits) in enumerate(cases):
            label = f"bad{i}"
            cert = bundle(root, label, **({"parent": seed, "supplied": supplied} | edits))
            self.invoke(root, f"{mode} {name}", False, mode, edits.get("end", END), label, cert)
        later = bundle(root, "extension", parent=seed, supplied=supplied, crlf=True)
        self.invoke(root, f"{mode} expanding snapshot CRLF", True, mode, END, "extension", later)
        prices = history((root / lane / "extension" / "Prices.csv").read_bytes())
        self.verify(base / END, prices, END, context)
        replay_args = ("replay", START, "extension", later, not supplied)
        self.invoke(root, f"{mode} replay earlier tie", True, *replay_args)
        replay = root / "reports" / "replay" / mode / later / START
        self.verify(replay, prices, START, context + " replay")
        keep = saved(root)
        self.invoke(root, f"{mode} replay repeat", True, *replay_args)
        check(saved(root) == keep, "replay modified earlier outputs")
        self.invoke(root, f"{mode} replay later than source", False, "replay", TAIL, "extension", later, not supplied)
        back = bundle(root, "back", end=START, supplied=supplied, parent=later)
        self.invoke(root, f"{mode} reverse date backfill", False, mode, START, "back", back)
        forward = bundle(root, "more", end=TAIL, supplied=supplied, parent=later)
        (base / START / "Summary.json").write_bytes(b"{}")
        self.invoke(root, f"{mode} first report changed before extension", False, mode, TAIL, "more", forward)

    def audit(self):
        with tempfile.TemporaryDirectory(dir=HERE, prefix="t") as tmp:
            root = Path(tmp)
            self.archives(root)
            self.initial_checks(root / "b")
            self.sequence(root / "c", supplied=False)
            self.sequence(root / "d", supplied=True)
        return {
            "intake_sha256": digest(ENGINE.read_bytes()),
            "renderer_sha256": digest((HERE.parent / "daily_markdown.py").read_bytes()),
            "test_sha256": digest(Path(__file__).read_bytes()),
            "baseline_sha256": digest((HERE / "Baseline.json").read_bytes()),
            "protocol_sha256": digest((HERE.parent / "Protocol.md").read_bytes()),
            "input_context": "Archive checks use PIP-239. Both import and demo interface tests use isolated invented data.",
            "comparisons": self.comparisons, "cases": self.tests, "total": len(self.tests),
            "accepted": sum(v == "accepted" for v in self.tests.values()),
            "withheld": sum(v == "withheld" for v in self.tests.values()),
            "failed": [k for k, v in self.tests.items() if v.startswith("FAILED")],
        }


if __name__ == "__main__":
    check(sys.version_info[:2] == (3, 12), "requires Python 3.12")
    check(len(sys.argv) in (1, 2), "optional receipt filename required")
    audit = Check()
    report = audit.audit()
    if len(sys.argv) == 2:
        check(re.fullmatch(r"Challenge[0-9]+\.json", sys.argv[1]), "invalid receipt name")
        target = HERE / sys.argv[1]
        content = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("ascii")
        if target.exists():
            check(target.read_bytes() == content, "saved challenge differs")
        else:
            with target.open("xb") as f:
                f.write(content)
    print(json.dumps({k: report[k] for k in ("accepted", "withheld", "total", "failed")}))
    sys.exit(bool(report["failed"]))
