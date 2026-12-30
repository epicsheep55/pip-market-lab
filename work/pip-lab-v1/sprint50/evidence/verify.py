"""Read-only checks for one frozen roadmap edition. No future observation paths."""
from copy import deepcopy
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import runpy
import sys


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
OP = LAB / "pulse33/operator"
EDITION = OP / "roadmap/dec31b"
PINS = {
    HERE / "Progress.json": "0bae253fce9328850ec604d831975de6881a69d81a71f7831cb7507123a62e39",
    EDITION / "Evidence.json": "b858fd902cd97c58dbf2586745db852137aca7d0e24277b283d58721605e87a2",
    EDITION / "Published.json": "1e901ffbf7c6baebfec2c92f916cefed1ad6fd8aeb4f57a190a5d3f7a88f6463",
    OP / "roadmap/final4b/Published.json": "eb2f423f9018de588c14fcdff67d7dea127722290627fc2a6c154d7aa5549133",
    OP / "paper/forward/Result.json": "b95430d96015856ea1192f6203e73f4fd5122cb1061218acb447fc25c1dfa509",
    OP / "paper/history/Result.json": "a49a8a2b5425717b829bd73afc4bc848f4b0c70797106689d2b3347a0ff1c32d",
    OP / "paper/Connection.md": "1daf7ba86bb08ed0f3a41e9a9aaeddb136ceffbb77cdb38621eab5b0d1d43570",
    LAB / "pulse33/evidence50/ten/TenProof.json": "7b4c77fa37427d983bae4465cd107d03f26349008431d7d97be7eb88d92540c9",
    OP / "yearend/Plan.md": "13e81f93d012e8ea6827894bf32fae86a9b6c9c1a01d30b2de66c51a4a32ec89",
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def pinned(path, digest=None):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == (digest or PINS[path]), f"changed source {path.name}")
    return raw


def utc(text):
    """Compare actual UTC instants to nanoseconds, including mixed timestamp precision."""
    m = re.fullmatch(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,9}))?Z", text)
    require(m, "UTC required")
    return (datetime.fromisoformat(m[1] + "+00:00"), int((m[2] or "").ljust(9, "0")))


def counts(c):
    return (type(c) is list and len(c) == 2 and all(type(x) is int for x in c)
            and 0 <= c[0] <= c[1] and c[1] > 0)


def bind_model(model, dictionary):
    stages = dictionary["milestones"]
    require(len(model["steps"]) == len(stages) == 6, "six milestones")
    for i, (s, expected) in enumerate(zip(model["steps"], stages)):
        require(s["who"] == expected["owner"], "wrong milestone owner")
        if i == 5:
            require("n" not in s and "gone" not in s and expected["count"] is None,
                    "owner decision cannot be scored")
        else:
            actual = [s["gone"], s["n"]]
            require(counts(actual) and actual == expected["count"], "wrong or noninteger milestone")
    require(model["steps"][1]["todo"][2][1] == "Check both price feeds over the same dates",
            "wrong historical basis")
    date = utc(dictionary["as_of_utc"])[0].astimezone(timezone(timedelta(hours=2)))
    require(model["asof"] == "Research only · " + date.strftime("%d %b %Y"), "wrong as-of date")
    require(model["lead"] == "Step 1 of 6. We still need a fresh market that both risk checks approve. "
            "No strategy has proved it can repeatedly grow $8 after costs.", "unsupported headline")


class Measures(HTMLParser):
    """Read the numbers a user sees and hears. Link each one to its own source measure."""
    def __init__(self):
        super().__init__()
        self.block = None
        self.rows = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        kind = a.get("class")
        if tag == "div" and kind in {"pu-card", "pu-line"}:
            require(self.block is None, "overlapping counters")
            self.block = (kind, [])
        if a.get("role") == "progressbar":
            require(self.block is not None and len(attrs) == len(a), "orphan or duplicate field")
            self.rows.append((*self.block, a))
            self.block = None

    def handle_data(self, text):
        if self.block is not None and text.strip():
            self.block[1].append(text.strip())


def bind_bars(rows, dictionary):
    require(len(rows) == len(dictionary["bars"]) == 20, "missing or extra bar")
    for (kind, visible, a), (label, c, *_rest) in zip(rows, dictionary["bars"]):
        require(counts(c), "malformed counter")
        x, n = c
        text = f"{x} / {n}"
        if kind == "pu-card":
            require(visible[1:] == [label, f"{100*x/n:.0f}%", text], f"visible card {label}")
        else:
            require(visible == [label, text], f"visible row {label}")
        require([a.get("aria-" + key) for key in ("label", "valuemin", "valuenow", "valuemax", "valuetext")]
                == [label, "0", str(x), str(n), f"{x} of {n}"], f"accessible counter {label}")


def sources(d):
    e = json.loads(pinned(EDITION / "Evidence.json"))
    pub = json.loads(pinned(EDITION / "Published.json"))
    old = json.loads(pinned(OP / "roadmap/final4b/Published.json"))
    require(pub["base"] == old["sha256"] and pub["previous_preserved"] is True, "earlier release")
    require(pub["gates_unchanged"] is True and pub["full"] is True, "incomplete release")
    p, l = e["progress31"], e["later"]
    require(p["id"] == d["edition"] and p["asof"] == d["as_of_utc"], "release identity")
    require(utc(e["clock"]) < utc(l["asof"]) < utc(p["asof"]) < utc("2026-12-31T08:00:00Z"),
            "edition outside the pre-observation period")
    require(all(type(t) is int and t == 0 for t in
                (e["orders"], e["orders_eligible"], p["orders"], l["orders"], d["orders"])),
            "research cannot create orders")
    require(d["overall_score"] is None and d["research_only"] is e["research_only"] is True, "scope")
    require([r["count"] for r in d["milestones"]] == e["gates"], "milestones differ from evidence")
    paths = {k: LAB / v for k, v in d["sources_relative_to_lab"].items()}
    require(paths["release"] == EDITION / "Evidence.json", "edition source")
    require(all(row[-1] in paths and row[-2] for row in d["bars"]), "unknown source or unit")
    pinned(paths["market"], l["source"]["MarketStep.md"])
    pinned(paths["dec31_us"])
    frozen = json.loads(pinned(OP / "yearend/Frozen.json", p["us_freeze"]))
    require(frozen["files"]["Plan.md"] == PINS[paths["dec31_us"]] and
            frozen["files"]["Preflight.json"] == p["controls"], "US preflight binding")
    pre = json.loads(pinned(paths["preflight"], p["controls"]))
    tw = json.loads(pinned(paths["dec31_tw"], p["tw_selection"]))
    require(pre["fictional_only"] is True and pre["market_calls"] == pre["orders"] == 0 and
            len(set(pre["checks"])) == pre["tests"] == p["tests"], "test scope")
    require(tw["status"] == "pending" and tw["eligible"] == 1075 and
            len({x["symbol"] for x in tw["picks"]}) == len(tw["picks"]) == p["cohort"] == 10,
            "Taiwan cohort")
    require(all(x["mark_change_pct"] is None for x in tw["picks"]), "premature Taiwan return")
    require(all(p[k] == 0 for k in ("closes", "readings", "news", "fixed")), "premature observations")
    f = json.loads(pinned(paths["forward"]))
    old_fixed = f["groups"]["fixed"]
    require(old_fixed["counts"] == {"no observation": 4, "priced": 7, "unpriced exit": 1} and
            all(x["net_of_all"] is None for x in old_fixed["costs"]), "old gaps erased")
    require(f["sources"] == e["sha256_by_slot"] and set(f["received"]) == set(f["sources"]),
            "old sample identity")
    jobs = json.loads(pinned(paths["parallel"]))["independent"]
    apple = json.loads(pinned(paths["history"]))
    connections = pinned(paths["connections"]).decode("utf8")
    require("Both paper data paths responded" in connections, "historical access evidence")
    later = json.loads(pinned(paths["later"], l["source"]["Monthly.json"]))
    match = json.loads(pinned(paths["reproduction"], l["source"]["Agreement.json"]))
    hist = json.loads(pinned(paths["income"], e["income"]))
    methods = later["accounts"]
    months = later["months"]
    require(months == ["2026-08", "2026-09", "2026-10", "2026-11"] and later["start"] == 40000,
            "later dates or budget")
    require(match["best_at_5"] == "defensive" and match["qualifying_paper_trades"] == 0,
            "later portfolio scope")
    best = methods["defensive"]["5"]
    hits = sum(m["net"] >= 4000 for m in best["months"])
    require(hits == l["hits"] and len(months) == l["tested"] and
            len(methods) == l["methods"] and match["commission_assumptions"] == 2, "later target")
    require(hist["counts"]["cash"] == 8 and hist["counts"]["withheld"] == 2, "income exclusions")
    case = hist["counts"]
    expected = [
        e["gates"][0], e["gates"][3], [hits, len(months)], [len(pre["checks"]), 75],
        [p["closes"], len(tw["picks"])], [p["readings"], 2], [p["news"], 1], [p["fixed"], 4],
        [match["verified_monthly_targets"], len(methods)*len(months)],
        [match["month_results"], len(methods)*len(months)*2], [len(f["received"]), 6],
        [sum(x["interval_valid"] is True for x in f["pairs"]), len(f["pairs"])],
        [2, 2], [e["jobs_matched"], jobs["workers"]], [apple["observations"], len(apple["pairs"])],
        [old_fixed["counts"]["priced"], old_fixed["total"]], [f["matched_news_pairs"], len(f["pairs"])],
        [case["overall"], case["completed"]], [hist["standard"]["at_target"], hist["standard"]["months"]],
        [hist["stress"]["at_target"], hist["stress"]["months"]]
    ]
    require([row[1] for row in d["bars"]] == expected, "source count mismatch")
    require([r[0] for r in d["bars"] if r[2] == "pending"] ==
            ["Taiwan closes", "US readings", "News pair", "Fixed stocks"], "pending bars")
    return pinned(paths["stages"], pub["sha256"]).decode("utf8")


def negative_tests(rows, model, d):
    def reject(fn, probe):
        try:
            fn(probe, d)
        except ValueError:
            return 1
        raise AssertionError("accepted inconsistent measure")

    tested = 0
    for i in range(20):
        current, maximum = d["bars"][i][1]
        wrong = current + 1 if current < maximum else current - 1
        bad = deepcopy(rows)
        bad[i][1][-1] = f"{wrong} / {maximum}"
        tested += reject(bind_bars, bad)
        bad = deepcopy(rows)
        bad[i][2]["aria-valuenow"] = str(wrong)
        tested += reject(bind_bars, bad)
    for i in range(6):
        bad = deepcopy(model)
        bad["steps"][i].update(gone=True if i == 0 else 1)
        tested += reject(bind_model, bad)
    for k in ("lead", "asof"):
        bad = deepcopy(model)
        bad[k] = "Future success"
        tested += reject(bind_model, bad)
    require(utc("2026-12-30T22:10:17Z") < utc("2026-12-30T22:10:17.000000001Z"), "subsecond order")
    return tested


def projections(asof):
    tools = runpy.run_path(str(HERE / "progression/progression.py"))
    base = [tools[name](asof) for name in ("taiwan", "us")]
    require(all(x["status"] == "pending" and x["orders"] == x["qualifying_sales"] ==
                x["milestone_credit"] == 0 and x["execution_allowed"] is False for x in base), "scope")
    require(base[0]["basket"] is None and base[1]["observed_readings"] == 0, "missing vs zero")
    symbols = ("AAPL", "AMZN", "GOOGL", "NVDA")
    opening = dict(slot="opening", requested="2026-12-31T15:00:00Z", received="2026-12-31T15:00:05Z",
                   replayed=True, sealed="2026-12-31T15:02:00Z", seal_id="c"*64,
                   pair=["AAPL", "AMZN"], asks={s: ["100", 100, 39] for s in symbols})
    later = dict(slot="later", requested="2026-12-31T20:00:00Z", received="2026-12-31T20:00:05Z",
                 replayed=True, opening_id="c"*64, cost_bps=[0, 5, 20],
                 bids={s: ["98", 39] for s in symbols})
    for units in (39, 38):
        later["bids"]["AAPL"][1] = units
        state = tools["us"]("2026-12-31T20:05:00Z", opening, later)
        complete = units == 39
        require(state["observed_readings"] == 2 and state["pair_priced"] is complete and
                state["fixed_priced"] == len(state["priced"]) == (4 if complete else 3) and
                state["unpriced"] == ([] if complete else ["AAPL"]) and
                state["status"] == ("observed" if complete else "unpriced") and
                state["orders"] == state["qualifying_sales"] == state["milestone_credit"] == 0 and
                state["execution_allowed"] is False, "duplicate panel credit or missing exit")
    return [x["status"] for x in base]


def main():
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and
            sys.flags.no_site and sys.flags.isolated and __debug__, "Use Python 3.12 -B -I -S")
    d = json.loads(pinned(HERE / "Progress.json"))
    html = sources(d)
    parser = Measures()
    parser.feed(html)
    parser.close()
    model = json.JSONDecoder().raw_decode(html.split("const model=", 1)[1])[0]
    bind_model(model, d)
    require(f'<p id="lead">{model["lead"]}</p>' in html, "headline differs from model")
    bind_bars(parser.rows, d)
    print(json.dumps(dict(edition=d["edition"], as_of_utc=d["as_of_utc"], bars=len(parser.rows),
        milestones=[m["count"] for m in d["milestones"]], rejected_mutations=negative_tests(parser.rows, model, d),
        taiwan_and_us=projections(d["as_of_utc"]), synthetic_overlap_cases=2,
        orders=0, new_observations=0), sort_keys=True))


if __name__ == "__main__":
    main()
