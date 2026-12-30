"""Independent PIP-165 review using only published hourly USD marks."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import json
import csv
import re
import sys


HERE = Path(__file__).resolve().parent
TEAM = HERE.parent
SRC = TEAM.parent / "beebots"
CSV = SRC / "beebots-30-days-hourly.csv"
CSV_HASH = "c386975811f3778b38692fc05649b710bef02dc04eab9f31fde84c99f8b04308"
FREEZE = "60e5692b02ad52c89945503fc4268c2890ca7b6554eddb751fe558e0176d7234"
HEADER = "hour_utc,breezy_usd,bizzy_usd,boozy_usd,total_usd"
START = datetime(2026, 9, 25, 17, tzinfo=timezone.utc)
END = datetime(2026, 10, 25, 17, tzinfo=timezone.utc)
HOUR = timedelta(hours=1)
SLOTS = (END - START) // HOUR + 1
PATHS = ("breezy", "bizzy", "boozy", "total")


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def save_or_check(name, obj):
    data = (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if sys.argv[1:] == ["record"]:
        (HERE / name).write_bytes(data)
    else:
        assert (HERE / name).read_bytes() == data, name


def label(i):
    return (START + HOUR * i).strftime("%Y-%m-%dT%H:00Z")


def cents(src):
    assert re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", src)
    x = 100 * Fraction(src)
    assert x.denominator == 1 and x > 0
    return int(x)


def read_slots(content):
    lines = content.decode("ascii").splitlines()
    assert lines[0] == HEADER
    index = {label(i): i for i in range(SLOTS)}
    slots = [None] * SLOTS
    previous = -1
    for line in lines[1:]:
        row = line.split(",")
        assert len(row) == 5 and row[0] in index
        i = index[row[0]]
        assert i > previous and slots[i] is None
        slots[i] = tuple(cents(a) for a in row[1:])
        previous = i
    assert slots[0] is not None and slots[-1] is not None
    return slots


def spans(valid):
    # Connected components on the full hourly lattice. An unknown slot
    # separates two observed runs even if both endpoint values qualify.
    edges = [i for i in sorted(valid) if i - 1 not in valid]
    ends = [i for i in sorted(valid) if i + 1 not in valid]
    assert len(edges) == len(ends)
    return list(zip(edges, ends))


def synthetic_checks():
    passed = []
    def reject(desc, f):
        try:
            f()
        except AssertionError:
            passed.append(desc)
        else:
            raise AssertionError(desc)
    first = label(0) + ",333,333.0,333.00,999.00"
    mid = label(1) + ",333.01,333,333,999.01"
    last = label(SLOTS - 1) + ",333,333,333,999"
    def load(*rows, header=HEADER):
        return read_slots(("\n".join([header, *rows]) + "\n").encode("ascii"))
    reject("different header", lambda: load(first, last, header="bad"))
    reject("duplicate hour", lambda: load(first, mid, mid, last))
    reject("reversed pair", lambda: load(mid, first, last))
    reject("missing last endpoint", lambda: load(first, mid))
    reject("missing first endpoint", lambda: load(mid, last))
    reject("invalid minute", lambda: load(first,mid.replace(":00Z",":30Z"),last))
    reject("wrong number of columns", lambda: load(first,mid + ",1",last))
    reject("fractional cent", lambda: load(first,mid.replace("333.01","333.001"),last))
    reject("negative money", lambda: load(first,mid.replace("333.01","-333.01"),last))
    reject("non-finite money", lambda: load(first,mid.replace("333.01","NaN"),last))
    reject("blank balance", lambda: load(first,mid.replace("333.01",""),last))
    x = load(first,mid,last)
    assert x[0] == (33300,33300,33300,99900) and x[1][-1] == 99901
    passed.append("whole, one and two decimal dollar amounts")
    assert x.count(None) == SLOTS-3 and spans({i for i,row in enumerate(x) if row}) == [(0,1),(720,720)]
    passed.append("missing hours split runs")
    assert pct(1,16,1) == 6.3 and pct(-1,16,1) == -6.3
    passed.append("positive and negative midpoint rounding")
    assert mask((33300,33301,33299,99900)) == "010"
    passed.append("strict positive component excludes equality")
    assert counts({0:33300, 1:33301, 4:33302, 5:33100},33300) == (2,1,1)
    passed.append("separate equality from below and unknown")
    z = extrema({0:31, 1:29, 4:37, 6:35, 7:37, 8:33, 9:33},33)
    assert z["high_utc"] == [label(4),label(7)] and z["low_utc"] == [label(1)]
    assert z["later_low_utc"] == [label(8),label(9)]
    passed.append("all ties and later low distinct from earlier low")
    return passed


def load_source():
    assert __debug__ and sys.version_info[:2] == (3,12)
    assert digest(TEAM / "Freeze.json") == FREEZE
    freeze = json.loads((TEAM / "Freeze.json").read_bytes())
    assert freeze["plan_sha256"] == digest(TEAM / "Plan.md")
    for file, token in freeze["beebots"].items():
        assert digest(SRC / file) == token, file
    receipt = json.loads((SRC / "Sources.json").read_bytes())["csv"]
    assert digest(CSV) == CSV_HASH == receipt["sha256"] and CSV.stat().st_size == receipt["bytes"]
    return read_slots(CSV.read_bytes())


def pct(n, d, places=6):
    # Round percentages symmetrically around zero at the display step only.
    scale = 10**places
    q, r = divmod(abs(n) * 100 * scale, d)
    return (q + (2*r >= d)) * (-1 if n<0 else 1) / scale


def mask(row):
    return "".join("1" if x > 33300 else "0" for x in row[:3])


def counts(data, level):
    return (sum(x > level for x in data.values()),sum(x == level for x in data.values()),
            sum(x < level for x in data.values()))


def extrema(values, base):
    reverse = defaultdict(list)
    for i, x in sorted(values.items()):
        reverse[x].append(i)
    high, low = max(reverse), min(reverse)
    first_high = reverse[high][0]
    later_low = min(x for i,x in values.items() if i>=first_high)
    start, finish = values[min(values)], values[max(values)]
    return dict(baseline_cents=base,first_cents=start,last_cents=finish,
                high_cents=high,low_cents=low,later_low_cents=later_low,
                high_utc=[label(i) for i in reverse[high]], low_utc=[label(i) for i in reverse[low]],
                later_low_utc=[label(i) for i in reverse[later_low] if i>=first_high],
                high_gain_cents=high-base,low_gain_cents=low-base,last_gain_cents=finish-base,
                high_pct_of_start_change=pct(high-base,base),low_pct_of_start_change=pct(low-base,base),
                last_pct_of_start_change=pct(finish-base,base),
                drop_to_last_cents=high-finish,drop_to_last_pct=pct(high-finish,high),
                drop_to_later_low_cents=high-later_low,drop_to_later_low_pct=pct(high-later_low,high))


def snap(i, row):
    a,b,c,t = row
    return dict(hour_utc=label(i), breezy_cents=a,bizzy_cents=b,boozy_cents=c,
                breezy_gain_cents=a-33300,bizzy_gain_cents=b-33300,boozy_gain_cents=c-33300,
                total_cents=t,total_gain_cents=t-99900,sum_cents=a+b+c,residual_cents=t-a-b-c)


def rebuild(data):
    actual = {i:x for i,x in enumerate(data) if x is not None}
    missing = set(range(SLOTS)) - set(actual)
    gaps = [dict(first_utc=label(a),last_utc=label(b),readings=b-a+1,previous_utc=label(a-1),
                 next_utc=label(b+1)) for a,b in spans(missing)]
    calendar = []
    for i, row in enumerate(data):
        rec = {"hour_utc": label(i), "observed": int(row is not None)}
        if row is not None:
            rec.update({p+"_cents":n for p,n in zip(PATHS,row)})
            rec.update(sum_cents=sum(row[:3]),difference_cents=row[3]-sum(row[:3]))
        calendar.append(rec)
    mismatches = [x for x in calendar if x.get("difference_cents")]
    hist = dict(Counter(row[3]-sum(row[:3]) for row in actual.values()))
    def rank(x,r):
        return (x>r)-(x<r)
    effect = {str(r):[label(i) for i,row in actual.items() if rank(row[3],r) != rank(sum(row[:3]),r)]
              for r in (99900,100000)}
    checks, runs, peaks, extreme = [], [], [], {}
    for position, p in enumerate(PATHS):
        values = {i:row[position] for i,row in actual.items()}
        refs = (33300,) if p!="total" else (99900,100000)
        e = extrema(values, refs[0])
        extreme[p] = e
        peaks += [dict(series=p,**snap(i,actual[i])) for i in values if values[i]==e["high_cents"]]
        for level in refs:
            up,same,down = counts(values,level)
            blocks = spans({i for i,v in values.items() if v>level})
            assert up+same+down == len(actual)
            checks.append(dict(series=p,threshold_cents=level,above=up,equal=same,below=down,
                          runs=len(blocks),longest_run=max((b-a+1 for a,b in blocks),default=0)))
            runs.extend(dict(series=p,threshold_cents=level,first_utc=label(a),last_utc=label(b),
                             readings=b-a+1) for a,b in blocks)
            assert sum(b-a+1 for a,b in blocks)==up
    day8 = {i:r[0] for i,r in actual.items() if label(i).startswith("2026-10-08")}
    oct8 = extrema(day8,33300)
    oct8.update(readings=len(day8), matched_utc=[label(i) for i,x in day8.items() if pct(x-33300,33300,1)==7.7])
    combinations, high_snapshots, grouped_runs = [],[],[]
    for value in range(8):
        key = format(value,"03b")
        totals = {i:x[3] for i,x in actual.items() if mask(x)==key}
        blocks = spans(set(totals))
        h = max(totals.values(),default=None)
        high_ids = [i for i,x in totals.items() if x==h]
        row = dict(mask=key,observations=len(totals),runs=len(blocks),peak_ties=len(high_ids))
        if totals:
            row.update(first_utc=label(min(totals)),last_utc=label(max(totals)),
                       min_total_cents=min(totals.values()),max_total_cents=h,max_net_cents=h-99900,
                       peak_utc=label(min(high_ids)))
        for dollars in (999,1000):
            row.update({sign+"_"+str(dollars):n for sign,n in zip(("above","equal","below"),counts(totals,dollars*100))})
        combinations.append(row)
        high_snapshots.extend(dict(mask=key, **snap(i,actual[i])) for i in high_ids)
        grouped_runs.extend(dict(mask=key,start_utc=label(a),end_utc=label(b),observations=b-a+1,
            above_999=sum(totals[j]>99900 for j in range(a,b+1)),
            above_1000=sum(totals[j]>100000 for j in range(a,b+1))) for a,b in blocks)
    assert sum(r["observations"] for r in grouped_runs) == sum(r["observations"] for r in combinations)==len(actual)
    sum_high = sum(extreme[p]["high_cents"] for p in PATHS[:3])
    report = dict(unit="cents",observed=len(actual),missing=len(missing),slots=len(data),
            gaps=gaps,observed_extremes=extreme,runs_and_thresholds=checks,simultaneous_at_highs=peaks,
            residual_histogram=hist,threshold_disagreements=effect,
            unsynchronized_sum_of_highs_cents=sum_high,overstatement_cents=sum_high-extreme["total"]["high_cents"],
            masks=combinations,october_8_breezy=oct8)
    tables = {"observations/Calendar.csv":calendar,"observations/Gaps.csv":gaps,
              "observations/Mismatches.csv":mismatches,"observations/Streaks.csv":runs,
              "observations/Counts.csv":checks,"overlap/Combinations.csv":combinations,
              "overlap/Peaks.csv":high_snapshots,"overlap/Runs.csv":grouped_runs}
    return report,tables


def central_tables(report):
    peaks, snapshots = [], []
    for series in PATHS:
        x = report["observed_extremes"][series]
        t = next(t for t in report["runs_and_thresholds"] if t["series"]==series)
        peaks.append(dict(series=series,base=x["baseline_cents"],first=x["first_cents"],
             peak=x["high_cents"],peak_utc=x["high_utc"][0],peak_hits=len(x["high_utc"]),
             peak_gain=x["high_gain_cents"],peak_pct=f"{x['high_pct_of_start_change']:.6f}",
             low=x["low_cents"],low_utc=x["low_utc"][0],low_hits=len(x["low_utc"]),
             after_low=x["later_low_cents"],after_low_utc=x["later_low_utc"][0],
             drop_to_low=x["drop_to_later_low_cents"], drop_to_low_pct=f"{x['drop_to_later_low_pct']:.6f}",
             last=x["last_cents"],final_change=x["last_gain_cents"],final_pct=f"{x['last_pct_of_start_change']:.6f}",
             giveback=x["drop_to_last_cents"],giveback_pct=f"{x['drop_to_last_pct']:.6f}",
             above=t["above"],equal=t["equal"],below=t["below"]))
    for r in report["simultaneous_at_highs"]:
        snapshots.append({k.removesuffix("_cents"):v for k,v in r.items() if k!="sum_cents"})
    return {"Peaks.csv":peaks, "Snapshots.csv":snapshots}


def match_table(name, expected):
    with (TEAM / name).open("r",encoding="utf-8-sig",newline="") as fp:
        reader = csv.DictReader(fp)
        observed = list(reader)
        names = list(reader.fieldnames)
    assert len(names) == len(set(names))
    assert set(names) == set().union(*(set(row) for row in expected)), name
    def entries(rows):
        return Counter(tuple(str(row.get(k,"")) for k in names) for row in rows)
    got, want = entries(observed), entries(expected)
    assert got == want, (name, next(iter(got-want), None), next(iter(want-got), None))
    if name == "observations/Calendar.csv":
        assert [row["hour_utc"] for row in observed] == [label(i) for i in range(SLOTS)]
    return dict(rows=len(observed),columns=len(names),fields=len(names)*len(observed))


def check_auxiliary(report, tables):
    timeline = json.loads((TEAM / "observations/Summary.json").read_bytes())
    calendar = tables["observations/Calendar.csv"]
    present = {i for i,x in enumerate(calendar) if x["observed"]}
    missing = [x["hour_utc"] for x in calendar if not x["observed"]]
    hist = {str(k):v for k,v in report["residual_histogram"].items()}
    assert not any(report["threshold_disagreements"].values())
    assert timeline["missing_utc"] == missing and timeline["missing_windows"] == report["gaps"]
    assert timeline["expected"] == SLOTS and timeline["observed"] == len(present)
    assert timeline["missing"] == len(missing) and timeline["gap_windows"] == len(report["gaps"])
    assert timeline["observed_blocks"] == len(spans(present))
    assert timeline["adjacent_pairs"] == sum(i+1 in present for i in present)
    assert timeline["thresholds"] == report["runs_and_thresholds"]
    assert timeline["residual_cents_histogram"] == hist and timeline["nonzero_residuals"] == len(present)-hist["0"]
    assert timeline["classifications_changed"] == 0 and not timeline["changed_classifications"]
    assert timeline["first_observed"] == timeline["start"] == label(0)
    assert timeline["last_observed"] == timeline["end"] == label(SLOTS-1)
    grouping = json.loads((TEAM / "overlap/Summary.json").read_bytes())
    totals = {i:calendar[i]["total_cents"] for i in present}
    for dollars in (999,1000):
        assert tuple(grouping[k+"_"+str(dollars)] for k in ("above","equal","below")) == counts(totals,100*dollars)
    groups = report["masks"]
    assert grouping["coverage"] == dict(expected=SLOTS,observations=len(present),absent=len(missing),
          gaps=[dict(start_utc=g["first_utc"],absent=g["readings"],end_utc=g["last_utc"]) for g in report["gaps"]])
    assert grouping["observed_combinations"] == sum(row["observations"]>0 for row in groups)
    assert grouping["simultaneous_counts"] == {str(k):sum(row["observations"] for row in groups
                                                 if row["mask"].count("1") == k) for k in range(4)}
    assert grouping["residual_histogram"] == hist and not grouping["classification_changes"]
    assert grouping["recorded_peaks"] == [r for r in tables["overlap/Peaks.csv"] if r["total_cents"] == max(totals.values())]
    high_sum = max(calendar[i]["sum_cents"] for i in present)
    assert grouping["displayed_sum_max_cents"] == high_sum
    assert grouping["displayed_sum_peak_times"] == [label(i) for i in sorted(present) if calendar[i]["sum_cents"]==high_sum]
    return dict(coverage_and_thresholds=True, simultaneous_groups=True)


def check_central(report, tables):
    published = json.loads((TEAM / "Summary.json").read_bytes())
    assert published["run"] == "PIP-165" and published["unit"] == "USD cents"
    assert published["protocol_sha256"] == FREEZE and published["source_sha256"] == CSV_HASH
    assert published["expected"] == SLOTS and published["observed"] == report["observed"]
    assert published["missing"] == report["missing"] and published["exchange_orders_verified"] == 0
    assert published["first_utc"] == label(0) and published["last_utc"] == label(SLOTS-1)
    assert published["gaps"] == [dict(before=x["previous_utc"],after=x["next_utc"],missing=x["readings"])
                                  for x in report["gaps"]]
    assert published["peaks"] == tables["Peaks.csv"] and published["snapshots"] == tables["Snapshots.csv"]
    assert published["all_extreme_times"] == {k:dict(peak=x["high_utc"],low=x["low_utc"],
        lowest_at_or_after_peak=x["later_low_utc"],low_change=x["low_gain_cents"],
        low_pct=f"{x['low_pct_of_start_change']:.6f}") for k,x in report["observed_extremes"].items()}
    assert published["displayed_component_residuals"] == {str(k):v for k,v in report["residual_histogram"].items()}
    assert published["threshold_disagreements"] == {k:len(v) for k,v in report["threshold_disagreements"].items()}
    assert published["sum_of_separate_maxima"] == report["unsynchronized_sum_of_highs_cents"]
    assert published["highest_observed_total"] == report["observed_extremes"]["total"]["high_cents"]
    assert published["separate_minus_joint"] == report["overstatement_cents"]
    for side, i, line in (("first",0,2),("last",-1,report["observed"]+1)):
        x = tables["observations/Calendar.csv"][i]
        assert published[side+"_snapshot"] == dict({p:x[p+"_cents"] for p in PATHS},
             hour_utc=x["hour_utc"],source_line=line,residual=x["difference_cents"])
    assert len(published["thresholds"]) == len(report["runs_and_thresholds"])
    for r in report["runs_and_thresholds"]:
        field = r["series"] if r["threshold_cents"]!=100000 else "total_1000"
        streaks = [dict(start=x["first_utc"],end=x["last_utc"],readings=x["readings"])
             for x in tables["observations/Streaks.csv"]
             if x["series"]==r["series"] and x["threshold_cents"]==r["threshold_cents"]]
        assert published["thresholds"][field] == dict(level=r["threshold_cents"], above=r["above"],
            equal=r["equal"],below=r["below"],runs=streaks,longest_readings=r["longest_run"],
            first_above=streaks[0]["start"],last_above=streaks[-1]["end"])
    assert len(published["simultaneous"]) == 8
    for x in report["masks"]:
        assert published["simultaneous"][x["mask"]] == dict(readings=x["observations"],
            above_999=x["above_999"],above_1000=x["above_1000"],best_total=x.get("max_total_cents"),
            best_utc=[row["hour_utc"] for row in tables["overlap/Peaks.csv"] if row["mask"]==x["mask"]])
    return True


def check_claims(report, tables):
    notes = (SRC / "Evidence.md").read_text(encoding="utf-8").splitlines()
    refs = json.loads((SRC / "Sources.json").read_bytes())
    published = json.loads((TEAM / "article/Claims.json").read_bytes())
    assert published["run"] == "PIP-165" and published["currency"] == "USD cents"
    article = published["article"]
    repo = published["repository"]
    assert article["recorded_html_sha256"] == refs["article"]["htmlSha256"]
    assert repo["recorded_readme_sha256"] == refs["textOnlyReview"]["README.md"]["sha256"]
    assert all(article[k]==refs["article"][k] for k in ("published","updated","url"))
    assert repo["url"] == refs["permalinkPrefix"]+"README.md#L9-L24"
    assert article["starting_cents"] == repo["starting_cents"] == 99900 and article["each_cents"] == 33300
    assert article["start"] == repo["start"] == "2026-09-25"
    assert article["end"] == "2026-10-25" and repo["end"] == "2026-10-26"
    assert not any(article[k] for k in ("high_utc","low_utc","ending_utc","breezy_time_zone"))
    assert not repo["ending_utc"]
    assert article["breezy_date"] == "2026-10-08" and article["breezy_gain_pct"] == 7.7
    assert article["high_cents"] == 102992 and article["low_cents"] == 78165
    assert article["ending_approx_cents"] == 78600 and repo["ending_cents"]==78516
    excerpt = "\n".join(notes[i-1] for i in article["local_evidence_lines"])
    assert all(token in excerpt for token in ("$999","$333","$1,029.92","$781.65","+7.7%","8 October",
           "about $786","−21.4%","25 Sep–25 Oct"))
    excerpt_repo = "\n".join(notes[i-1] for i in repo["local_evidence_lines"])
    assert all(token in excerpt_repo for token in ("$785.16","25 Sep–26 Oct"))
    prior_a = {"total":-21.4}
    prior_r = {}
    for name in PATHS[:3]:
        row = next(r for r in notes if r.startswith("| "+name.title()+" |"))
        parts = row.split("|")
        prior_a[name] = float(parts[2].strip(" %").replace("−","-"))
        prior_r[name] = float(parts[5].strip(" %").replace("−","-"))
    assert article["ending_pct"]==prior_a and repo["ending_pct"]==prior_r
    c = published["coverage"]
    assert c == dict(expected=SLOTS, first=label(0), last=label(SLOTS-1), observed=report["observed"],
            missing=report["missing"], gaps=[dict(count=x["readings"],first_missing=x["first_utc"],
            last_missing=x["last_utc"]) for x in report["gaps"]])
    def observed(x):
        source_fields = ("first_cents","last_cents","high_cents","low_cents","high_utc","low_utc",
                       "high_pct_of_start_change","last_pct_of_start_change")
        return dict({k:x[k] for k in source_fields}, nominal_cents=x["baseline_cents"],
            first_minus_nominal_cents=x["first_cents"]-x["baseline_cents"],
            last_minus_nominal_cents=x["last_gain_cents"],
            last_minus_first_cents=x["last_cents"]-x["first_cents"])
    assert published["observed"] == {k:observed(x) for k,x in report["observed_extremes"].items()}
    oct8 = report["october_8_breezy"]
    readings = [dict(hour_utc=x["hour_utc"],breezy_cents=x["breezy_cents"],
                     return_pct=pct(x["breezy_cents"]-33300,33300),
                     display_pct=pct(x["breezy_cents"]-33300,33300,1))
                for x in tables["observations/Calendar.csv"] if x["hour_utc"].startswith("2026-10-08") and x["observed"]]
    high_display = pct(oct8["high_gain_cents"],33300,1)
    oct8_check = dict(observed(oct8),count=oct8["readings"],high_pct_one_decimal=high_display,
              high_minus_claim_pp_one_decimal=round(high_display-article["breezy_gain_pct"],1),
              matched_utc=oct8["matched_utc"], matched_cents=[r["breezy_cents"] for r in readings
              if r["hour_utc"] in oct8["matched_utc"]],readings=readings)
    assert published["observed_breezy_oct8"] == oct8_check
    total = report["observed_extremes"]["total"]
    deltas = dict(article_approximate_end_reference=total["last_cents"]-78600,
                  article_high=total["high_cents"]-102992,article_low=total["low_cents"]-78165,
                  repository_later_end=total["last_cents"]-78516)
    assert published["observed_minus_claim_cents"] == deltas
    displayed = {}
    for name,claims,places in (("article",prior_a,1),("repository",prior_r,0)):
        comparison = {}
        for series,value in claims.items():
            x = report["observed_extremes"][series]
            seen = pct(x["last_gain_cents"],x["baseline_cents"],places)
            comparison[series] = dict(claim_pct=value,observed_same_precision_pct=seen,
                       same_display=value==seen,observed_minus_claim_pp=round(seen-value,places))
        assert published["observed_vs_"+name] == comparison
        displayed[name] = comparison
    return dict(utc_hours_checked=len(readings),recorded_statements_only=True,observed_minus_claim_cents=deltas,
                displayed_percentages=displayed)


def main():
    report, tables = rebuild(load_source())
    report["synthetic_tests"] = synthetic_checks()
    tables.update(central_tables(report))
    report["compared_tables"] = {k:match_table(k,v) for k,v in tables.items()}
    report["auxiliary_summaries_verified"] = check_auxiliary(report,tables)
    report["lead_summary_verified"] = check_central(report,tables)
    report["claims"] = check_claims(report,tables)
    report["verified"] = True
    save_or_check("Verification.json",report)
    artifacts = [*tables, "Summary.json","observations/Summary.json","overlap/Summary.json",
                 "article/Claims.json","Plan.md","Freeze.json","replication_critic/independent.py",
                 "replication_critic/Verification.json"]
    receipt = dict(run="PIP-165", verified=True, relative_to="bee_peaks", freeze=FREEZE,
        files={k:digest(TEAM / k) for k in artifacts}, python=sys.version.split()[0],
        synthetic_tests=len(report["synthetic_tests"]), csv_files=len(tables),
        csv_rows=sum(x["rows"] for x in report["compared_tables"].values()),
        csv_fields=sum(x["fields"] for x in report["compared_tables"].values()))
    save_or_check("Receipt.json",receipt)
    print(json.dumps({k:v for k,v in receipt.items() if k!="files"}))


if __name__ == "__main__":
    if sys.argv[1:] not in (["record"],["check"]):
        raise SystemExit("Use check for a read-only rerun.")
    main()
