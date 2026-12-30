"""Read-only independent review. Run with Python 3.12 -B -I -S from the lab."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]


def checks():
    sys.path.insert(0,str(HERE))
    import recompute as r
    from peer_drop import check as quote
    from critic import check as articles
    data = r.receipt()
    assert (HERE/"Evidence.json").read_bytes()==data
    obs = json.loads(data)
    assert obs["research_only"] is True and obs["orders"]==0
    records = obs["records"]
    groups = obs["groups"]
    independent = quote.run()
    tags = articles.run()
    assert len(records)==independent["returned"]==31
    assert obs["request_interval_ns"]==independent["request_duration_ns"]==tags["read_to_quote_ns"]
    assert obs["clock_age_ns"]==independent["provider_to_receipt_ns"]
    for own,other in (("mover","movers"),("regular","regular"),("review","review")):
        group = groups[own]
        news = tags["groups"][other]
        assert group["names"]==group["received"]==news["n"]
        entries = {k:v for k,v in records.items() if v["group"]==own}
        for window,flag in (("day","tags_24h"),("session","tags_session")):
            assert news[window]==[sum(v[flag] for v in entries.values()),sum(v[flag]>0 for v in entries.values())]
        if own=="review":
            assert group["admitted"]==[] and group["technical"]==3
            assert sorted(entries)==independent["excluded"]
            continue
        prices = independent["groups"][other]
        assert prices["eligible"]==group["admitted"]
        assert prices["missing"]==group["names"]-group["received"]==0
        assert prices["stale"]==group["over_90s"]+group["ages_over5_to90"]==group["both_fail"]
        assert prices["recent_wide"]==sorted(s for s,t in entries.items() if t["age_pass"] and not t["spread_pass"])
        assert len(prices["recent_wide"])==group["width_only_failure"]
        assert group["age_only_failure"]==0
    assert tags["multiple_tags"]==tags["cutoff_changed_ids"]==tags["exact_repeats"]==0
    assert tags["unique_ids"]==independent["news_records"]==sum(obs["news_by_publication"].values())==8
    assert tags["source_ids"]=={"fiscal.ai":8}
    assert groups["regular"]["names_session"]==independent["session"]==["MSFT"]
    assert groups["regular"]["names_24h"]==independent["tagged"]
    assert groups["regular"]["admitted_24h"]==["AAPL","AMZN","NVDA"]
    assert groups["regular"]["admitted_session"]==groups["mover"]["admitted"]==[]
    assert groups["mover"]["below_four"]==8 and groups["regular"]["below_four"]==5
    assert groups["mover"]["status_D"]==["DFLI","FFAI","INTZ"]
    assert groups["regular"]["status_D"]==["AMST","ONCY","QNME"]
    assert independent["sensitivity"]["ignoring_age_adds"]==[]
    assert independent["sensitivity"]["integer_bps_adds"]==["MSFT"]
    # One issuer, different classes. Never merge tags into the admitted class.
    assert records["GOOG"]["tags_24h"]==1 and not records["GOOG"]["technical"]
    assert records["GOOGL"]["tags_24h"]==0 and records["GOOGL"]["technical"]
    assert records["MSFT"]["spread_bps"]=="25.07674348"
    assert records["CYCU"]["age_ns"]==4753156301 and records["CYCU"]["max_width_usd"]=="0.00425"
    assert obs["screen_to_receipt_ns"]==368797338962
    assert sum(t["spread_pass"] for t in records.values() if t["group"]!="review")==4
    # The raw roster and comparison fields are distinct. Check missing data and conflict handling in memory.
    sample,screen,book = r.sources()
    sym = "CYCU"
    absent = r.test_quote(sym,None,r.stamp(sample["quote_seen"])) | dict(group="mover",financial="N",tags_24h=0,tags_session=0)
    broken = r.summary({sym:absent})
    assert broken["names"]==1 and broken["received"]==0 and broken["admitted"]==[]
    changed = {**sample["movers"]["gainers"][0],"status":"N"}
    edited = dict(sample,movers=dict(sample["movers"],gainers=[changed]+sample["movers"]["gainers"][1:]))
    try:
        r.roster(edited,screen,book)
    except ValueError as error:
        assert "ranking mismatch" in str(error)
    else:
        raise AssertionError("deficiency edit escaped")
    return dict(ok=True,orders=0,quotes=len(records),technical_comparison=4,articles=tags["unique_ids"],
                quote_checks=independent["tests"],adverse_news=tags["invalid_fixtures"],late_only=0,
                eligible_24h=3,eligible_session=0)


def main():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise RuntimeError("use -B -I -S")
    for rel,digest in json.loads((HERE/"Pins.json").read_bytes()).items():
        path = (HERE/rel).resolve()
        assert path.is_relative_to(HERE) and sha256(path.read_bytes()).hexdigest()==digest
    for md in HERE.rglob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)",md.read_text(encoding="utf-8")):
            path = (md.parent/link).resolve()
            assert path.is_relative_to(LAB) and path.is_file(),link
    owners = json.loads((HERE/"Owners.json").read_bytes())
    assert [o["id"] for o in owners]==["robustness","peer_drop","critic"]
    assert all((HERE/o["file"]).is_file() for o in owners)
    print(json.dumps(checks(),sort_keys=True))


if __name__=="__main__":
    main()

