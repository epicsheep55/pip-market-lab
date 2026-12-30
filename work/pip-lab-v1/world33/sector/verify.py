"""Offline verification. Import only the analysis and the independent checks."""
import hashlib
import json
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent


def check_files():
    for name in ("Pins.json","Freeze.json"):
        expected=json.loads((HERE/name).read_bytes())
        for rel, digest in expected.items():
            path=(HERE/rel).resolve()
            assert path.is_relative_to(HERE)
            assert hashlib.sha256(path.read_bytes()).hexdigest()==digest,rel
    owners=json.loads((HERE/"Owners.json").read_bytes())
    assert [r["id"] for r in owners]==["robustness","peer_drop","critic"]
    assert all((HERE/r["file"]).is_file() for r in owners)
    for file in HERE.rglob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)",file.read_text(encoding="utf-8")):
            if link.startswith("https://www.sec.gov/"):
                continue
            target=(file.parent/link).resolve()
            assert target.is_relative_to(HERE.parent) and target.is_file(),link
    receipt=json.loads((HERE/"Archive.json").read_bytes())
    assert receipt["bytes"]==int(receipt["length"])==65_148_008 < receipt["cap"]==120_000_000
    assert receipt["url"]==json.loads((HERE/"Package.json").read_bytes())["url"]
    assert receipt["sha256"]=="b6ebdc56b78526a6423f5b99f6e355afcb0510e7264324300ee5f0d3bd1bad21"
    for name in ("Index.json","SicTable.json","Archive.json"):
        request=json.loads((HERE/name).read_bytes())
        assert request["http"]==200 and request["result"]=="received"
    columns=(HERE/"sub.csv").read_bytes().splitlines()[0]
    assert columns==b"adsh,cik,sic,filed,form,period,fy,fp,fye"


def main():
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site):
        raise RuntimeError("use Python 3.12 -B -I -S")
    check_files()
    sys.path.insert(0,str(HERE))
    from peer_drop import audit, revenue
    from critic import check
    from sectors import join, dump, classify
    from turnover import screen
    from receipt import metadata
    directory=audit.run()
    industry=check.run()
    amounts=revenue.run()
    rows, issuers, totals, records=join()
    values, counts=screen(rows,records)
    for name,generated in (("rows.jsonl",rows),("filings.jsonl",issuers),("sales.jsonl",values)):
        assert (HERE/name).read_bytes()=="".join(map(dump,generated)).encode("utf-8"),name
    info=metadata(totals,counts)
    assert info==json.loads((HERE/"source.json").read_bytes())
    assert info["sub"]["sub"]==info["sub"]["retained"]+info["sub"]["outside_population"]==6516
    assert directory["stock"]==totals["rows"]==industry["rows"]==3359
    assert directory["matched"]==3230 and directory["unmatched"]==129
    assert industry["filings"]==totals["filing_observations"]==info["sub"]["retained"]==4978
    assert industry["status"]==totals["listing_status"] and totals["matched_rows"]==2779
    assert industry["matched_issuers"]==totals["distinct_matched_issuers"]==2762
    assert industry["distinct_issuers"]==totals["distinct_combined_issuers"]==4636
    assert industry["issuer_only"]==len(issuers)==1877
    assert totals["sector_by_listing"]["Blank check"]==211
    assert totals["unknown_rows_with_issuer_code"]==2484 and totals["shared_issuer_ids"]==3
    assert amounts["positive"]==counts["comparable_issuers"]==61
    assert amounts["below_100m"]==counts["below_100m_issuers"]==23
    assert amounts["positive_listings"]==counts["comparable_common_listings"]==62
    # Exercise hold precedence and code padding in the primary join as well.
    key="sec:cik:0000000123"
    cases=[dict(filed="20260701",sic="100"),dict(filed="20260930",sic="0100")]
    verify=lambda:classify(key,cases,{"0100","0200"},{key:2})
    assert verify()["sic"]=="0100" and verify()["filed"]=="2026-09-30"
    for code, reason in (("0200","conflicting_sic"),("00100","invalid_sic"),("","missing_sic")):
        cases[1].update(sic=code)
        assert verify()["status"]==reason and all(verify()[k] is None for k in ("sector","sic","filed"))
    print(json.dumps(dict(status="verified",primary=totals["rows"],assigned=totals["matched_rows"],
                          issuer_only=len(issuers),distinct=totals["distinct_combined_issuers"],
                          sales=len(values),below_100m=counts["below_100m_issuers"],
                          adverse_inputs=industry["invalid_inputs"],sales_controls=amounts["synthetic_tests"]),
                     sort_keys=True))


if __name__=="__main__":
    main()
