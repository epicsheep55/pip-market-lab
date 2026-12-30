"""Read-only validation and optional offline reproduction of PIP-212."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from urllib.parse import unquote, urlsplit
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from engine import require, PERIOD, FEES
from study import BASE, check_files, sha, source, timestamp, json_bytes
from match import OTHER, ensure_seals, rows, load

RELEASE = BASE / "Release.json"
REVIEW_RELEASE = "1c13c44972cf022e5e0310f11f0898aa341f354afd6ef0fb131f99c44892dbae"
MILLION = Decimal(1_000_000)


def verify_links(save):
    links = {}
    for document in sorted(BASE.rglob("*.md")):
        local = []
        for target in re.findall(r"\]\(([^)]+)\)", document.read_text(encoding="utf8")):
            url = urlsplit(target)
            if url.scheme in ("https", "http"):
                continue
            location = (document.parent / unquote(url.path)).resolve()
            require(location.is_relative_to(BASE.parent.parent) and
                    (location.exists() or (save and location == RELEASE)), "broken link " + target)
            local.append(target)
        links[document.relative_to(BASE).as_posix()] = local
    return links


def dollars(amount, decimal_places, signed=True, symbol=""):
    amount = Decimal(str(amount)) / MILLION
    sign = "−" if amount < 0 else "+" if signed else ""
    return sign + symbol + str(abs(amount).quantize(Decimal(1).scaleb(-decimal_places), rounding=ROUND_HALF_UP))


def report_checks():
    main = (BASE / "README.md").read_text(encoding="utf8")
    timing = (BASE / "Timing.md").read_text(encoding="utf8")
    accounts = {(r["window"], r["cost"], r["mode"]): r for r in rows("Summary")
                if r["weekday"] == "0" and not r["excluded"]}
    clocks = {(r["window"], r["cost"], int(r["weekday"])): r for r in rows("ClockDetailChecked")}
    main_lines = timing_lines = 0

    def table(chunk):
        return "| " + " | ".join(map(str, chunk)) + " |"

    for w in PERIOD:
        for fee in FEES:
            s = accounts[w, fee, "Steady"]
            h = accounts[w, fee, "Hold"]
            c = clocks[w, fee, 0]
            checks = [
                [dollars(accounts[w, fee, mode]["final"], 6, False, "$") for mode in ("Steady", "Raw", "Keep", "Hold")],
                [str(s["wins"]) + " / " + str(s["sales"]), dollars(s["gross"], 6, True, "$"),
                 dollars(s["fees"], 6, False, "$"), dollars(s["net"], 6, True, "$"),
                 f"{float(s['draw_pct']):.2f}%", f"{float(h['draw_pct']):.2f}%"],
                [dollars(c[k], 6, True, "$") for k in ("without_sale", "without_asset", "without_year")]
                + [dollars(c["without_own_best_rerank"], 6, True, "$") + " without " + s["top_asset"]],
            ]
            for values in checks:
                require(table(values) in main, "missing report row " + table(values))
                main_lines += 1
    for i in range(7):
        case = clocks["later", "stress", i]
        quantities = [dollars(clocks[w, f, i]["net"], 3) for w in PERIOD for f in FEES]
        counts = [case["sales"], case["ceiling"]]
        require(table(quantities+counts) in timing, "weekday results " + str(i))
        drops = [case["top_sale_name"]] + [dollars(case[k], 3) for k in
                ("without_sale", "without_asset", "without_own_best_rerank", "rerank_without_same")]
        require(table(drops + [case["reranks_positive"] + " / 12"]) in timing, "weekday omissions " + str(i))
        timing_lines += 2
    stats = {r["cost"]: r for r in load(BASE / "TimingOverviewChecked.json")["windows"] if r["window"] == "later"}
    for label in ("net", "without_sale", "without_asset", "without_own_best_rerank", "without_episode",
                  "without_same_asset", "rerank_without_same", "without_year"):
        low, high = [stats[cost]["six"][label] for cost in FEES]
        cells = [dollars(r["mean"], 6, True, "$") for r in (low, high)]
        cells.append(f"{low['positive']} / {high['positive']}")
        require(table(cells) in timing, "sensitivity review " + label)
        timing_lines += 1
    for w in PERIOD:
        r = clocks[w, "standard", 0]
        required = ["peak_mark", "cash_on_peak", "peak_settled"]
        if w == "early":
            required.extend(("settled_on_peak", "peak_free"))
        for key in required:
            require(dollars(r[key], 6, False, "$") in main, "unreported peak " + key)
    return dict(main_tables=main_lines, timing_tables=timing_lines)


def validate(save):
    ensure_seals()
    _, meta = source()
    require(sha(OTHER / "Release.json") == REVIEW_RELEASE, "independent release changed")
    check_files(OTHER, load(OTHER / "Release.json")["record"]["files"])
    check_files(BASE, load(BASE / "TimingSeal.json")["sha256"])
    check_files(BASE, load(BASE / "TimingResults.json")["files"])
    check_files(BASE, load(BASE / "Cover.json")["files"])
    check_files(BASE, load(BASE / "TimingCorrections.json")["files"])
    check_files(BASE, load(BASE / "TimingMatch.json")["files"])
    require(load(BASE / "TimingCorrections.json")["calculation"] == sha(BASE / "peak_audit.py"), "peak script")
    require(load(BASE / "Cover.json")["method"] == sha(BASE / "cover.py"), "count proof")
    require(load(BASE / "Match.json")["agreed"] and load(BASE / "TimingMatch.json")["agreed"], "reproduction")
    require(not load(BASE / "Metrics.json")["decision"]["passed"], "unexpected outcome")
    require(sha(BASE / "Peaks.png") == "2d220efeca6ce543c83a9174c8e19bb9e4c27bf84bf51a61e170d702747eb3a2",
            "chart changed")
    totals = report_checks()
    links = verify_links(save)
    files = {p.relative_to(BASE).as_posix(): sha(p) for p in sorted(BASE.rglob("*"))
             if p.is_file() and p != RELEASE}
    record = dict(task="PIP-212", contributors=["slow_lead", "independent"], candidates=1, outcome="retire",
                  archived_bars=meta["rows"], decision_tables=totals, local_links=sum(map(len, links.values())),
                  local_link_targets=links, files=files)
    if save:
        with RELEASE.open("xb") as stream:
            stream.write(json_bytes(dict(sealed_utc=timestamp(), record=record)))
    require(load(RELEASE)["record"] == record, "release record mismatch")
    print("Checked", len(files), "evidence files,", record["local_links"], "local links,", sum(totals.values()),
          "published table rows.", flush=True)
    print("Release SHA-256", sha(RELEASE), flush=True)


def reproduce(command):
    script, *args = command.split()
    result = subprocess.run([sys.executable, "-B", "-I", "-S", str(BASE / script), *args], capture_output=True)
    if result.returncode:
        sys.stdout.buffer.write(result.stdout)
        sys.stderr.buffer.write(result.stderr)
        raise ValueError("failed check " + command)
    print("Verified", command, flush=True)


def replay():
    primary = ["test_rules.py", "study.py check", "match.py check original", "timing.py check",
               "match.py check timing", "cover.py check", "peak_audit.py check"]
    independent = [f"independent/{name}.py check" for name in
                   ("reconstruct", "weekday_check", "crosscheck", "cover_check", "timing_check", "release")]
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(reproduce, primary + independent))


if __name__ == "__main__":
    mode = sys.argv[1]
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.dont_write_bytecode
            and sys.flags.no_site and mode in ("save", "check", "replay"), "Python or mode")
    validate(mode == "save")
    if mode == "replay":
        replay()
        validate(False)
