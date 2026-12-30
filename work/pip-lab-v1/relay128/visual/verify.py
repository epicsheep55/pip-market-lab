"""Read-only, local archive and publication verification for PIP-445."""
from contextlib import redirect_stdout
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
STAFF = "visual fixed sources fees restarts wins counts critic privacy contrast keyboard viewport precision".split()
FOLDERS = (47, 61, 59)
PAGE_HASH = "c15e6f863e7366ca5aa7ce0d82352b5c0310f42193c672d6480d880497f90409"
ARCHIVE_HASH = "4fcbdc93608c1e1350706c4471392641f21f0c39c19f6c29f2a33081f2d87fbc"


def need(condition, label):
    if not condition:
        raise ValueError(label)


def bounded(p):
    need(p.is_file() and not p.is_symlink() and 0 < p.stat().st_size < 800_000, p.name)
    need(p.resolve().is_relative_to(LAB), p.name)
    return p.read_bytes()


def digest(p):
    return sha256(bounded(p)).hexdigest()


def text(name):
    return bounded(HERE / name).decode("utf-8")


def load(name):
    return json.loads(text(name))


def signoff():
    need(sys.version_info[:2] == (3,12) and __debug__, "Use Python 3.12 with assertions enabled")
    owners = load("Owners.json")
    need(len(owners) == 13 and {o["id"] for o in owners} == set(STAFF), "Duplicate or missing contributor")
    need(len({o["file"] for o in owners}) == len({o["task"] for o in owners}) == 13, "Duplicate proof or task")
    for owner in owners:
        name, path = owner["id"], owner["file"]
        need(set(owner) == {"id","task","file"} and owner["task"].strip(), "Invalid owner")
        need((name == "visual" and path == "Study.html") or path.startswith(name+"/"), name)
        need("\\" not in path and ".." not in path and bounded(HERE / path), path)
    build = run_path(str(HERE / "build.py"))
    sources = build["SOURCES"] + [LAB / "progress50/evidence/round61/Ledger.csv",
                LAB / "progress50/ideas/round47/breadth/Choices.csv", LAB / "progress50/ideas/round61/critic/Receipt.json"]
    sources += [LAB / f"progress50/ideas/round{folder}/{kind}.csv"
                for folder in FOLDERS for kind in ("Accounts","Reviews")]
    hashes = {p.relative_to(LAB).as_posix():digest(p) for p in sources}
    need(digest(sources[0]) == ARCHIVE_HASH, "Comparison changed")
    data = build["records"]()
    page = text("Study.html")
    need(digest(HERE / "Study.html") == PAGE_HASH, "Frozen HTML changed")
    need(build["render"](data) == page, "Standalone file differs from deterministic render")
    need(len(data) == 12 and len({(k,w) for k,g in data.items() for w in g}) == 24, "Dimensions")
    need("default-src 'none'" in page and "connect-src 'none'" in page, "Offline policy")
    review = text("Review.md")
    for link in re.findall(r"\]\(([^)]+)\)", review):
        need((HERE / link).resolve().is_relative_to(LAB) and (HERE / link).is_file(), "Broken review link "+link)
    privacy = run_path(str(HERE / "privacy/check.py"))
    need(privacy["self_test"]() == 37 and not privacy["audit"](page), "Static safety checks")
    contrast = run_path(str(HERE / "contrast/contrast.py"))
    contrast["verify"](text("contrast/Contrast.md"))
    need(all(c in page for c in [*contrast["COLORS"].values(), *contrast["BASES"]]), "Color set")
    need(run_path(str(HERE / "wins/verify.py"))["build"]() == load("wins/Wins.json"), "Win removal")
    with redirect_stdout(StringIO()):
        run_path(str(HERE / "critic/check.py"))["check"]()
        run_path(str(HERE / "counts/check.py"))
    for file,window in (("fixed/Fixed.json","full"), ("restarts/Restarts.json","restart")):
        rows = load(file)["rows"]
        index = {f"{r['feed']}-{r['micro']}-{r['hours']}":r for r in rows}
        need(len(rows)==12 and set(index)==set(data), file)
        for k,r in index.items():
            saved = data[k][window]
            need(saved["sales"] == r["sales"] and saved["cash"] == build["usd"](r["cash"]), k)
            need(saved["no_best"] == build["usd"](r["no_best"]), k)
            if window == "full":
                need(saved["no_asset"] == build["usd"](r["no_asset"]) and r["passed"] == 0, k)
            else:
                need(saved["repeated"] == r["sales"] == r["repeated"] and data[k]["full"]["sales"] == r["full_sales"], k)
    metrics = {}
    for window in ("full","restart"):
        histories = [item[window] for item in data.values()]
        metrics[window] = {
            "days":487 if window == "full" else 122,
            "rows":len(histories),
            "sale_records":sum(r["sales"] for r in histories),
            "above_8":sum(D(r["cash"]) > 8 for r in histories),
            "above_8_without_best_sale":sum(D(r["no_best"]) > 8 for r in histories),
            "above_8_without_best_coin":sum(D(r["no_asset"]) > 8 for r in histories),
            "min_closing_usd":str(min(D(r["cash"]) for r in histories)),
            "max_closing_usd":str(max(D(r["cash"]) for r in histories)),
            "local_pass_flags":sum(not r["failed"] for r in histories),
        }
    need([(r["sale_records"],r["above_8"],r["above_8_without_best_sale"],r["above_8_without_best_coin"],r["local_pass_flags"])
          for r in metrics.values()] == [(1390,12,12,4,0),(234,8,2,3,8)], "Baseline counts")
    repeated = {h:sum(g["restart"]["repeated"] for key,g in data.items() if key.endswith("-"+h)) for h in ("24","48","72")}
    need(repeated=={"24":96, "48":78, "72":60}, "Overlap by duration")
    browser = load("Browser.json")
    need(browser["offline"] and browser["script_tests"] == "passed" and browser["sha256"] == PAGE_HASH, "Browser receipt")
    need(browser["external_requests"] == browser["exceptions"] == 0, "Unexpected runtime activity")
    need(browser["touch_targets"]==4 and browser["labels"]=={"sales":1390,"tiny":5}, "Touch or precision")
    need(browser["key_sequence"] == "ArrowRight Tab ArrowRight Tab Home ArrowRight End ArrowLeft Tab ArrowRight Tab Enter Enter".split(), "Browser keys")
    widths = browser["widths"]
    need(sorted(w["width"] for w in widths)==[320,360,380,390,414,600,601,768,940,941,1024,1140,1280,1366,1920], "Screen sizes")
    need(all(w["states"]==24 and w["mobile"]==(w["width"]<=768) for w in widths), "Incomplete browser states")
    for image,width in (("Desktop.png",1366),("Mobile.png",390)):
        png=bounded(HERE / image)
        need(png[:8]==b"\x89PNG\r\n\x1a\n" and int.from_bytes(png[16:20],"big")==width, image)
    paths = {o["file"] for o in owners} | {
        "Owners.json","Review.md","verify.py","build.py","study.template","screen.py","renderchecks.js","Browser.json",
        "Desktop.png","Mobile.png","contrast/contrast.py","critic/check.py","counts/check.py","wins/verify.py",
        "keyboard/Key.md","viewport/Test.md","fixed/Check.md","restarts/Check.md","wins/Check.md"}
    return dict(task="PIP-445", team="visual", contributors=13, direct_specialists=12, independent_critic="critic",
                study="Study.html", sha256=PAGE_HASH, start_usd="8.00", source="PIP-433",
                decision="Display historical accounts only. No fixed hold qualifies.",
                disproof="Three days beats two days on KuCoin and trails on Binance at both cost settings. Both three-day feeds miss 100 closes.",
                next_test="Compare both durations on the same unseen dates at both fees and remove the largest coin contribution separately.",
                fresh_paper_sales=0, trading_permission=False, results=metrics, repeated_restart_sales_by_hours=repeated,
                renderer={"states":sum(w["states"] for w in widths),"key_presses":len(browser["key_sequence"]),
                          "touch_targets":browser["touch_targets"],"individual_labels":1390,"external_requests":0},
                source_sha256=hashes, evidence_sha256={name:digest(HERE / name) for name in sorted(paths)})


if __name__=="__main__":
    need(load("Result.json") == signoff(), "Evidence, decision or browser receipt mismatch")
    print("PIP-445 verified. 24 accounts, 1390 long sale labels, 234 repeated sales, 360 browser states. Zero fresh sales.")
