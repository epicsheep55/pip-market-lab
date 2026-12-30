"""PIP-531 static time projection check. No browser or foreign code runs."""
from collections import Counter
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[3]
INPUTS = {"dataset/first": "USA", "dataset/history": "History", "execution/first": "Taiwan",
          "opportunity/first": "TelAviv", "opportunity/regions/first": "World", "sector": "Sector"}
FIRST = {"operator/Sources.json": "8048e331398ce76c6b5c492b30bb18e62965b72d28123cffec25564ec713cc58",
         "operator/Listings.json": "09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21",
         "operator/Cutoff.json": "082ef900be6169ee3dd2b244f1f46a8be94287b12a9f78919f38d6e338503c99",
         "visual/Stocks.html": "06ca7545e5c7fac878c7def34bfa27e1ad5fafff266621ac98163b73ecc00531"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def instant(value):
    require(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|\+00:00)", value),
            "UTC instant, precision or offset")
    return datetime.fromisoformat(value)


def receipt(raw, listing, manifest, shown, cutoff):
    t = instant(raw)
    require(t == instant(listing) == instant(manifest) and t <= cutoff, "source instant shifted")
    display = instant(shown)
    require(display == t or display == t.replace(microsecond=0), "display changed second")
    return (t - display) // timedelta(microseconds=1)


def identity(row):
    return row["country"], row["venue"], row["symbol"]


def check_projection(row, shown, day):
    for field in ("source", "price_source", "asof", "timing", "price_kind", "currency", "price", "revenue_period"):
        require(field in shown and row.get(field) == shown[field], "projected " + field)
    age = (day - date.fromisoformat(row["asof"])).days if row["asof"] else None
    require(type(age) is type(shown["age"]) and age == shown["age"] and (age is None or age >= 0), "date gap")
    require(shown["prior"] is None and shown["prior_asof"] is None, "previous close overclaim")
    if row.get("price_source") == "sec_ftd":
        require(row["price_kind"] == "reference" and shown["group"] == "other"
                and "estimated session" in shown["timing"].lower(), "reference overclaim")
    elif row["price_kind"] == "close":
        require(shown["group"] == "market" and row["source"] == "twse", "close scope")
    else:
        require(shown["group"] == "unpriced" and shown["price"] is None, "unknown upgraded")
    return age


def refused(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return 1
    raise AssertionError("Adverse fixture accepted")


def verify():
    blobs = {path: (ROOT / path).read_bytes() for path in FIRST}
    hashes = {path: sha256(data).hexdigest() for path, data in blobs.items()}
    meta, listing, cutoff = [json.loads(blobs[p]) for p in list(FIRST)[:3]]
    require(meta["output"] == hashes["operator/Listings.json"], "listing does not match release seal")
    html = blobs["visual/Stocks.html"].decode("utf-8")
    scripts = re.findall(r'<script id="snapshot" type="application/json">(.*?)</script>', html, re.S)
    require(len(scripts) == 1, "embedded snapshot count")
    page = json.loads(scripts[0])
    built = instant(cutoff["asof"])
    require(all(instant(s) == built for s in (listing["generated_utc"], meta["cutoff"], page["generated_utc"])),
            "assembly clock shifted")
    require(built.strftime("Built %Y-%m-%d %H:%M:%S UTC") in html, "assembly text")
    for label in ("Estimated session", "Date unknown", "No comparable dated close",
                  "before the UTC snapshot date", "Trading status is unconfirmed"):
        require(label in html, "missing evidence label " + label)
    sources = {row["source"]: row for row in listing["sources"]}
    shown = {row["source"]: row for row in page["sources"]}
    require(sources.keys() == shown.keys() and len(sources) == len(listing["sources"])
            == len(page["sources"]) == len(INPUTS), "source membership")
    lost, instants, seals = {}, {}, {}
    for path, label in INPUTS.items():
        name = path + "/source.json"
        record = (ROOT / name).read_bytes()
        seals[name] = sha256(record).hexdigest() == meta["files"][name]
        src = json.loads(record)
        key = src["source"]
        require(src["asof"] == sources[key]["asof"] == shown[key]["asof"], "source effective date")
        instants[label] = instant(src["retrieved_utc"])
        lost[label] = receipt(src["retrieved_utc"], sources[key]["retrieved_utc"],
                              meta["retrieved_utc"][label], shown[key]["retrieved_utc"], built)
    require(all(seals.values()), "sealed input changed")
    require(len(set(t.replace(microsecond=0) for t in instants.values())) == len(INPUTS), "display time tie")
    history = (ROOT / "dataset/history/rows.jsonl").read_bytes()
    require(sha256(history).hexdigest() == meta["files"]["dataset/history/rows.jsonl"], "history changed")
    originals = {identity(r): r for r in map(json.loads, history.splitlines()) if r["price"] is not None}
    by_key = {identity(r): r for r in page["rows"]}
    require(len(by_key) == len(page["rows"]) == len(listing["rows"]), "projected identity count")
    calendar = sources["sec_ftd"]["calendar_previous"]
    totals, omitted, gaps, samples = Counter(), Counter(), [], {}
    for r in listing["rows"]:
        key = identity(r)
        ui = by_key.pop(key)
        age = check_projection(r, ui, built.date())
        for field in ("filed", "settlement_date", "date_basis", "prior", "prior_asof"):
            if r.get(field) is not None and ui.get(field) is None:
                omitted[field] += 1
        if r.get("price_source") == "sec_ftd":
            original = originals.pop(key)
            require(all(r[k] == original[k] for k in ("price", "asof", "prior", "prior_asof",
                    "settlement_date", "date_basis")), "reference drift")
            require(r["date_basis"] == "inferred_previous_us_session" and
                    calendar[r["settlement_date"]] == r["asof"], "session inference")
            if r["prior"] is not None:
                require(calendar[r["asof"]] == r["prior_asof"], "prior session")
                samples["prior"] = (r, ui)
            gaps.append(age)
            totals["historical_estimates"] += 1
        elif age is None:
            totals["unknown_date"] += 1
            samples["unknown"] = (r, ui)
        else:
            totals["dated_close" if ui["price"] is not None else "dated_unpriced"] += 1
            samples["dated"] = (r, ui)
    require(not originals and not by_key, "omitted reference or extra row")
    current = meta["current_eligibility"]
    require(current["reasons"]["date_missing"] == totals["unknown_date"] + totals["historical_estimates"]
            and current["reasons"]["previous_date_missing"] == len(listing["rows"])
            and current["priced"] == totals["dated_close"] and current["comparable"] == 0,
            "historical references confused with current evidence")
    tests = 0
    for sample, change in (("unknown", {"asof": built.date().isoformat()}), ("unknown", {"age": 0}),
                           ("dated", {"age": False}), ("prior", {"group": "market"}),
                           ("prior", {"prior_asof": samples["prior"][0]["prior_asof"]})):
        r, ui = samples[sample]
        tests += refused(check_projection, r, dict(ui, **change), built.date())
    t = sources["us_directory"]["retrieved_utc"]
    truncated = instant(t).replace(microsecond=0).isoformat()
    tests += refused(receipt, t, truncated, t, truncated, built)
    tests += refused(receipt, t, t, t, (instant(t) + timedelta(seconds=1)).isoformat(), built)
    tests += refused(receipt, t, t, t, truncated, instant(truncated))
    return {"as_assembled": cutoff["asof"], "source_instants": len(INPUTS), "display_truncation_us": lost,
            "missing_current_dates": current["reasons"]["date_missing"],
            "rows": dict(totals), "omissions": dict(omitted), "reference_days": [min(gaps), max(gaps)],
            "mutations_refused": tests, "sha256": hashes,
            "changed_since_first_read": [p for p in FIRST if hashes[p] != FIRST[p]]}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
