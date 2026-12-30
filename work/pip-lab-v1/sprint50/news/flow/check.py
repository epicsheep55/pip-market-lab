"""Reproduce the saved December 30 metadata counts and challenge the pure explainer."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys


HERE = Path(__file__).resolve().parent
PULSE = HERE.parents[2] / "pulse33"
PAPER = PULSE / "operator/paper"
F = runpy.run_path(str(HERE / "flow.py"))
files = {}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    files[path.relative_to(PULSE).as_posix()] = digest(path)
    return json.loads(path.read_bytes())


def recount():
    entry = read(PAPER / "Entry.json")
    prior = read(PULSE / "routing/paper/Observed.json")["news"]
    contrast = read(PAPER / "contrast/Observed.json")
    confirm = read(PAPER / "contrast/Result.json")
    lag = read(PAPER / "lag/Result.json")
    assert digest(PAPER / "Entry.json") == prior["packet_sha256"]
    assert digest(PAPER / "contrast/Observed.json") == confirm["input_sha256"]
    assert entry["symbols"] == sorted(F["PANEL"]) and len(contrast["symbols"]) == 31
    assert set(entry["symbols"]) < set(contrast["symbols"])
    page = entry["news_page"]
    rows = page["news"]
    all_day = F["summarize"](page, entry["news_seen"], entry["news_start"])
    since = F["summarize"](page, entry["news_seen"], "2026-12-30T09:00:00Z")
    assert page == contrast["news_page"] and entry["news_seen"] < contrast["news_seen"]
    assert all_day["complete"] and prior["independent_agreement"] and prior["coverage"] == "complete"
    assert all_day["distinct_valid_ids"] == prior["within_24h"] == confirm["news_rows"] == 8
    assert all_day["invalid_rows"] == all_day["invalid_ids"] == prior["omitted"] == prior["invalid_ids"] == 0
    assert all_day["duplicate_revisions"] == prior["exact_repeats"] == 0
    assert all_day["superseded"] == prior["superseded"] == all_day["revised_latest"] == 0
    assert all_day["publishers"] == dict(prior["source_counts"], other_or_missing=0)
    # Independent direct count is valid specifically for this uncomplicated saved page.
    assert len({r["id"] for r in rows}) == len(rows)
    assert all(r["created_at"] == r["updated_at"] and len(r["created_at"]) == 20
               and r["created_at"].endswith("Z") and len(r["symbols"]) == 1 for r in rows)
    tags = Counter(r["symbols"][0] for r in rows)
    assert dict(tags) == {s: n for s, n in prior["mentions"].items() if n}
    assert set(tags) <= F["CORE"] and len(tags) == 6
    cutoff, regular, end = ("2026-12-30T" + t + "Z" for t in ("09:00:00", "14:30:00", "15:00:00"))
    times = [r["created_at"] for r in rows]
    buckets = [sum(t < cutoff for t in times), sum(cutoff <= t < regular for t in times),
               sum(regular <= t <= end for t in times), sum(end < t for t in times)]
    assert buckets == [3, 4, 1, 0] and sum(buckets) == len(rows)
    assert since["before_cutoff"] == buckets[0] and since["publications"] == sum(buckets[1:])
    assert since["single_issuer"] == 5 and len(since["mentions_excluded"]) == 5
    assert entry["news_seen"] > end and since["priced_publications"] is None
    windows = {}
    for slot in ("a1", "b1"):
        path = PAPER / ("forward/" + slot + ".json")
        packet = read(path)
        assert digest(path) == lag["sources"]["forward/" + slot + ".json"]
        assert packet["symbols"] == entry["symbols"] and packet["slot"] == slot
        part = F["summarize"](packet["news_page"], packet["news_seen"], packet["news_start"])
        assert part["complete"] and packet["selection"]["complete"]
        assert part["received"] == part["publications"] == lag["audit"][slot]["original_items"] == 0
        assert packet["selection"]["reason"] == "no new publications" and lag["audit"][slot]["items"] == 0
        windows[slot] = dict(start=packet["news_start"], received_at=packet["news_seen"],
                             received=0, publications=0, complete=True)
    assert lag["missing_openings"] == ["c1"]
    windows["c1"] = dict(received=None, publications=None, complete=None, reason="missed")
    return dict(
        scope="December 30 saved news metadata only. No decision or outcome inferred.",
        trailing_24h=dict(start=entry["news_start"], received_at=entry["news_seen"],
                          queried=21, primary=18, tagged_primary=len(tags), flow=all_day),
        overlapping_31_symbols=dict(received_at=contrast["news_seen"],
                                    rows=len(rows), identical_rows=len(rows), additional_distinct_ids=0),
        descriptive_original_times_utc=dict(before_0900=buckets[0], from_0900_to_before_1430=buckets[1],
                                           from_1430_through_1500=buckets[2], after_1500=buckets[3],
                                           unique_issuers_since_0900=len(since["mentions_excluded"]),
                                           observed_at_1500=None),
        short_openings=windows)


def synthetic():
    # These are fictional inputs only. The frozen independent reviewer is itself pure.
    reviewer = PULSE / "routing/yearend/identity.py"
    files[reviewer.relative_to(PULSE).as_posix()] = digest(reviewer)
    assert digest(reviewer) == "e007c2c000ae3ebcb392094572c0d82022214844a4f60ce642042e69c38615dc"
    independent = runpy.run_path(str(reviewer))
    date = "2026-12-31T"
    lower, seen = date+"09:00:00Z", date+"15:00:01Z"
    before = date+"08:59:59.999999999Z"
    stamp = date+"15:00:00.999999999Z"
    quotes = {s: dict(source_utc=stamp, bid="100", ask="100.01") for s in ("AAPL", "GOOGL", "MSFT")}
    panel = [dict(symbol=s, status="research price" if s in quotes else "missing", **quotes.get(s, {}))
             for s in sorted(F["PANEL"])]
    original = dict(source="fiscal.ai", id=1, symbols=["AAPL"], created_at=lower, updated_at=lower)
    revised = dict(original, symbols=["GOOGL"], updated_at=stamp)
    old = dict(original, id=2, created_at=before, updated_at=lower, symbols=["MSFT"])
    scenarios = [
        ("empty", [], False, "no new publications"),
        ("exact cutoff", [original], False, "paired"),
        ("other publisher", [dict(original, source="benzinga")], False, "paired"),
        ("revised, duplicate", [original, revised, dict(revised, updated_at=stamp[:-1]+"+00:00")], False, "paired"),
        ("old update blocks final control", [revised, original, old], False, "no distinct untagged comparison"),
        ("old only", [old], False, "no new publications"),
        ("class mismatch", [dict(original, symbols=["GOOG"])], False, "no fresh price after publication"),
        ("two classes count once", [dict(original, symbols=["GOOG","GOOGL"])], False, "paired"),
        ("quote one ns earlier", [dict(original, updated_at=seen)], False, "no fresh price after publication"),
        ("outside core", [dict(original, symbols=["AAPL","SPY"])], False, "no single issuer"),
        ("two issuers", [dict(original, symbols=["AAPL","MSFT"])], False, "no single issuer"),
        ("publisher conflict", [original, dict(original, source="benzinga")], False, "news incomplete"),
        ("tag conflict", [original, dict(original, symbols=["MSFT"])], False, "news incomplete"),
        ("unknown publisher", [dict(original, source="unknown")], False, "news incomplete"),
        ("invalid id", [dict(original, id=True)], False, "news incomplete"),
        ("after receipt", [dict(original, updated_at=date+"15:00:01.000000001Z")], False, "news incomplete"),
        ("continuation", [original], True, "news incomplete"),
        ("full page", [dict(original, id=i) for i in range(1,51)], False, "news incomplete"),
    ]
    checked = []
    for name, items, more, reason in scenarios:
        page = dict(news=items, more=more)
        source = dict(slot="opening", symbols=sorted(F["PANEL"]), news_page=page, news_start=lower,
                      news_seen=seen, seen=seen)
        report = F["summarize"](page, seen, lower, {s:q["source_utc"] for s,q in quotes.items()})
        assert report["reason"] == reason, name
        clean = dict(more=more, news=[dict(r, updated_at=r["updated_at"].replace("+00:00","Z")) for r in items])
        assert bool(independent["choose"](clean, quotes, seen, F["CORE"])) == (reason == "paired"), name
        if reason == "news incomplete":
            assert report["publications"] is report["mentions_excluded"] is report["control_issuers"] is None
        else:
            assert report["received"] == report["duplicate_revisions"] + report["superseded"] + report["distinct_valid_ids"]
            assert report["distinct_valid_ids"] == report["before_cutoff"] + report["publications"]
            assert report["publications"] == report["multiple_issuers"] + report["outside_core"] + report["single_issuer"]
            assert report["single_issuer"] == report["priced_publications"] + report["no_accepted_quote"] + report["quote_before_revision"]
        if name == "revised, duplicate":
            assert report["duplicate_revisions"] == report["superseded"] == report["revised_latest"] == 1
            assert report["mentions_excluded"] == ["AAPL", "Alphabet"]
        if name == "old update blocks final control":
            assert report["old_original_updated_in_window"] == 1 and report["control_issuers"] == 0
        selection = {k:report[k] for k in ("received","complete","publications","single_issuer","priced_publications","reason")}
        selection["mentions_excluded"] = report["mentions_excluded"] or []
        first = dict(panel=dict(rows=panel, research_prices=len(quotes), news_complete=report["complete"]), selection=selection)
        saved = deepcopy((source,first))
        assert F["breakdown"](source, first) == report and (source,first) == saved
        first["selection"]["received"] += 1
        try:
            F["breakdown"](source, first)
        except ValueError:
            checked.append(name)
        else:
            raise AssertionError("altered count accepted")
    return dict(fictional=True, paired_status_matches=len(checked), altered_counts_refused=len(checked), cases=checked)


if __name__ == "__main__":
    if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode):
        raise SystemExit("Use Python 3.12 -B -I -S")
    answer = dict(author="News worker 1", historical=recount(), independent_checks=synthetic(),
                  source_sha256=files, code_sha256={p.name:digest(p) for p in (HERE/"flow.py", HERE/"check.py")})
    rendered = (json.dumps(answer, sort_keys=True, indent=2)+"\n").encode("ascii")
    target = HERE / "Result.json"
    if sys.argv[1:] == ["save"]:
        with target.open("xb") as dst:
            dst.write(rendered)
    else:
        assert sys.argv[1:] == [] and target.read_bytes() == rendered
    print("Metadata and independent checks agree.", digest(target))
