"""Synthetic year-boundary examples and offline tests. No released prices."""
from pathlib import Path
from hashlib import sha256
from datetime import date, timedelta
import runpy
import json

HERE = Path(__file__).resolve().parent
IM = runpy.run_path(str(HERE/"importer.py"))
AT = "2027-01-04T21:05:00Z"


def fictional(prices, roster, cutoff):
    return IM["_batch"](prices, roster, cutoff, synthetic=True)


def inputs():
    """All prices, US issue identifiers, timestamps, supplier and status claims invented."""
    quotes, roster = [IM["HEADER"]], [IM["ROSTER"]]
    for country, venue, symbol, identifier, issue, currency, prior_day in (
            ("US","XNAS","AAPL","sec:cik:0000320193","BBG0TST00004","USD","2026-12-31"),
            ("IL","XTAE","PLRM","BBG000BBBCF7","BBG000BBBCF7","ILS","2027-01-01")):
        key = ",".join((country, venue, symbol, identifier))
        price_time = "2027-01-04T21:01:00Z,2027-01-04T21:02:00Z"
        roster_time = "2027-01-04T21:03:00Z,2027-01-04T21:04:00Z"
        quotes.append(f"{key},{currency},major,2027-01-04,10.25,{prior_day},10,"
                      f"synthetic,test_pair,{price_time},close,unadjusted,verified_no_actions,yes")
        roster.append(f"{key},common,{currency},2027-01-04,{prior_day},{issue},{issue},"
                      f"active_regular,active_regular,{prior_day},2027-01-04,verified_no_actions,"
                      f"synthetic_roster,test_roster,test_actions,{roster_time},yes")
    return tuple(("\n".join(lines)+"\n").encode("ascii") for lines in (quotes, roster)) + (AT,)


def _replay_year(clock):
    """Exercise every possible completed-session pair without keeping a price dataset."""
    q, r, _ = inputs()
    totals = {}
    for index, country in enumerate(("US","IL"), 1):
        price_header = q.splitlines()[0]
        roster_header = r.splitlines()[0]
        quote = q.splitlines()[index].decode("ascii").split(",")
        evidence = r.splitlines()[index].decode("ascii").split(",")
        previous = "2026-12-31"
        counts = dict(admitted=0, longest_gap=0)
        for offset in range(365):
            dt = date(2027,1,1)+timedelta(days=offset)
            day = dt.isoformat()
            session = clock["session"](country, day)
            if not session:
                continue
            assert clock["previous"](country, day) == previous
            stamp = session["end_utc"]
            after = stamp[:-1]+".000001Z"
            quote[6], quote[8], quote[12], quote[13] = day, previous, stamp, after
            evidence[6], evidence[7] = day, previous
            evidence[12], evidence[13] = previous, day
            evidence[18], evidence[19] = stamp, after
            result = fictional(price_header+b"\n"+",".join(quote).encode("ascii"),
                               roster_header+b"\n"+",".join(evidence).encode("ascii"), after)
            assert result["status"] == "ok" and result["synthetic"] is True
            row, = result["rows"]
            assert (row["country"], row["asof"], row["prior_asof"]) == (country, day, previous)
            assert row["synthetic"] and not row["independently_verified"]
            assert not result["realtime"] and row["source"] == "synthetic"
            counts["admitted"] += 1
            counts["longest_gap"] = max(counts["longest_gap"], (dt-date.fromisoformat(previous)).days)
            previous = day
        totals[country] = counts
    return totals


def check():
    if not __debug__:
        raise ValueError("Assertions required")
    assert sha256((HERE/"importer.py").read_bytes()).hexdigest() == (
        "8f1073129407c6166c6c0c95f90686e97152c0f0ca7194e653f1a9c8f3ce40f7")
    assert (HERE/"roster_header.csv").read_bytes().splitlines() == [IM["ROSTER"].encode("ascii")]
    assert (HERE.parent/"close_pair"/"header.csv").read_bytes().splitlines() == [IM["HEADER"].encode("ascii")]
    clock, catalog = IM["_catalog"]()
    assert all(IM["_figi"](x["figi"]) for x in catalog["IL"][1].values())
    assert not IM["_figi"]("BBG000BBBCF0")
    assert not IM["_figi"]("BBG000BBBCFX")
    q, r, t = inputs()
    public = IM["import_with_roster"]
    denied = IM["import_pairs"](q, t)
    assert denied["status"] == "rejected" and denied["rows"] == []
    assert any(x["code"] == "current_identity_required" for x in denied["errors"])
    # A plausible label on a fictional price packet cannot fill the missing roster.
    bare = q.replace(b"synthetic,test_pair", b"provider,export_record")
    assert IM["import_pairs"](bare,t)["errors"] == [{"line":0,"code":"current_identity_required"}]
    assert public(bare,r,t)["status"] == "rejected"
    assert public(q,r,t)["status"] == "rejected"
    assert not public(q,r,t)["rows"]
    assert fictional(q,None,t)["status"] == "rejected"
    assert fictional(q,r,t)["status"] == "ok"
    broken = [None, b"", r.splitlines()[0], q, b"\xef\xbb\xbf"+r, b"\x00"+r, r+b"\n",
              r.replace(b"prior_status", b"status"), r.replace(b"action_ref",b"ignored"),
              r.replace(b"active_regular", b"=q"), r.replace(b"PLRM",b'"PLRM"'), r.replace(
                  b"BBG0TST00004", b"BBG0TST00005"), b"x"*(IM["MAX_BYTES"]+1)]
    for bad in broken:
        result = fictional(q,bad,t)
        assert result["status"] == "rejected" and result["rows"] == [] and result["error_count"]
    alt = runpy.run_path(str(HERE/"importer.py"))
    for key, digest in alt["PINS"].items():
        alt["PINS"][key] = "0"*64
        assert alt["import_with_roster"](q,r,t)["errors"] == [{"line":0,"code":"unavailable_dependency"}]
        alt["PINS"][key] = digest
    checks = {}
    for name in ("critic/verify.py", "overlap/verify.py"):
        checks[name] = runpy.run_path(str(HERE/name))["check"](clock)
    for name in ("critic/chronology.py", "overlap/roster.py"):
        checks[name] = runpy.run_path(str(HERE/name))["check"](fictional, q, r, t)
    assert checks["critic/chronology.py"]["cases"] == 104
    assert checks["overlap/roster.py"]["adverse_batches"] == 74
    full = _replay_year(clock)
    assert full["US"]["admitted"] == 251 and full["IL"]["admitted"] == 246
    assert all(totals["longest_gap"] <= 7 for totals in full.values())
    return dict(observed_prices=0, observed_current_rosters=0, test_mode="fictional_only",
                invalid_roster_inputs=len(broken), dependency_checks=len(alt["PINS"]),
                public_examples="withheld", annual_tests=full, independent=checks)


if __name__ == "__main__":
    print(json.dumps(check(),sort_keys=True))
