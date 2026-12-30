"""Compare the Roadmap sample with the pinned summaries. No observation files."""
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[6]
P = "work/pip-lab-v1/progress50/"
SOURCES = {
    P+"steps/window/Counts.json":"a833a6975fa16a3b81689a20b6ac76b010692feadf8865e2801ce1fe5a8de2f7",
    P+"evidence/round43/Progress.json":"197dcb9044fbe551e03942ff6159611358827aa02ce4e695bbc2c3bbef0b3b69",
    P+"evidence/round43/Review.md":"90b0a901ff11705e9125e691801168de1c8961c19f5e6c56b966b8064a5d1d10",
    P+"execution/round43/Review.md":"6b4fd8ffa4719ba89edea4be91e64478b4c730cc11ec5df8ee7b3a69a1b7d7aa",
}


def _read(name):
    path = P+name
    raw = (ROOT/path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCES[path]:
        raise ValueError("Changed summary "+path)
    return raw.decode("utf-8")


def _same(left, right):
    return json.dumps(left,sort_keys=True) == json.dumps(right,sort_keys=True)


def _groups(saved, group):
    rows = saved[group]
    markets = saved["pools"][group]
    repeats = saved["repeats"][group]
    variants = [n-r for n,r in zip(rows,repeats,strict=True)]
    if not all(0 <= p <= v <= n for p,v,n in zip(markets,variants,rows,strict=True)):
        raise ValueError("Invalid stage totals")
    if group=="exact50" and markets != variants:
        raise ValueError("One amount cannot yield multiple sizes")
    return dict(rows=rows, markets=markets, market_sizes=variants, repeats=repeats)


def _breakdown(counts):
    labels = counts["reasons"]
    verified, usable = labels["verified"], counts["usable"]
    route = labels.get("bridge",0)+labels.get("extra_asset",0)
    if usable > verified or counts["blocked_by_fee"] != usable or sum(labels.values()) != counts["rows"]:
        raise ValueError("Status totals do not reconcile")
    return dict(impact=labels["impact"],later=verified-usable,route=route,fee=usable)


def proof(model,html):
    """Check both model segments and how the pinned page describes their counts."""
    saved = json.loads(_read("evidence/round43/Progress.json"))
    counts = json.loads(_read("steps/window/Counts.json"))["study"]
    diagnosis = _read("execution/round43/Review.md")
    grouping = _read("evidence/round43/Review.md")
    for phrase in ("One of 17 status labels had usable prices", "one also reported a route issue",
                   "Their observed side remains unknown", "34 of 37 guarded rows involved impact"):
        if phrase not in diagnosis:
            raise ValueError("Diagnostic evidence changed")
    if "previously reviewed at 75¢" not in grouping or "within each stage" not in grouping:
        raise ValueError("Stage definition changed")
    # These are identifiers printed in the sealed review table, not new observations.
    by_size = {}
    for size, guarded, held, priced in re.findall(
            r"^\| (\d+)¢ \| (\d+) \| ([\d, ]+) \| (\d+|None) \|", diagnosis, re.M):
        ids = [int(v) for v in held.split(",")]
        by_size[str(int(size)*10000)] = (int(guarded),ids,[] if priced=="None" else [int(priced)])
    ids = [i for _,held,priced in by_size.values() for i in held+priced]
    if len(ids) != len(set(ids)) or set(by_size) != set(counts["sizes"]):
        raise ValueError("Repeated or missing diagnostic group")
    for key,(n,held,priced) in by_size.items():
        part = counts["sizes"][key]
        if (n,len(held),len(priced)) != (part["rows"],_breakdown(part)["later"],part["usable"]):
            raise ValueError("Size-specific status mismatch")
    segments = {}
    issues = []
    funnel = model["funnel"]
    if funnel["stages"] != saved["stages"]:
        issues.append("The displayed stages differ from the reviewed order.")
    for key, source in (("all","guard"),("exact50","guard50")):
        part = counts[source]
        stages = _groups(saved,key)
        reasons = _breakdown(part)
        impact = reasons["impact"] + reasons["later"]
        if (part["rows"],part["pools"],part["repeats"],part["usable"],part["approved"]) != (
                stages["rows"][2],stages["markets"][2],stages["repeats"][2],*stages["rows"][3:]):
            raise ValueError("Preliminary stage disagreement")
        if sum(reasons.values()) != part["rows"]:
            raise ValueError("Incomplete reason partition")
        expected = [stages["rows"],stages["markets"],stages["repeats"],stages["rows"]]
        actual = [funnel[key],funnel["pools"][key],funnel["repeats"][key],
                  [c[key] for c in funnel["checks"]]]
        if not _same(actual,expected):
            issues.append(key+" stage counts, markets or repeats differ from the reviewed summary.")
        if not _same(model["reasons"][key],reasons):
            issues.append(key+" preliminary reason counts differ from the reviewed summary.")
        segments[key] = dict(**stages,impact=impact,verified_labels=part["reasons"]["verified"],
                             usable=part["usable"],primary_reasons=reasons)
    if "reasons.impact+reasons.later" not in html or "counts[2]" not in html:
        issues.append("Check that the displayed impact fraction uses both categories over preliminary reviews.")
    if "18 purchases showed an impact warning" in html or "16 prices were marked verified" in html:
        issues.append("Replace the purchase and price wording with “Across all sizes, 18 buy checks "
                      "showed impact above 1%. Of 17 reviews marked ‘verified’, only one had usable "
                      "prices. The other 16 failed the impact check. The code suggests sale-side impact, "
                      "but the records do not identify the side.”")
    if "failed route checks." in html:
        issues.append("Use “2 other reviews failed route checks” across all sizes and “1 other review "
                      "failed a route check” at 50¢. One all-size impact warning also mentioned a route problem.")
    return dict(result=dict(stages=saved["stages"],**segments,
                            note="Repeats count later visits to the same asset, pool and size within "
                                 "each stage. One market first seen at 75¢ later furnished its only "
                                 "usable indication at 50¢."),issues=issues)
