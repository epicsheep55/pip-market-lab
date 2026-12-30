"""Offline PIP-218 run. Seal, then score and repeat using the printed SHA-256."""
import csv
from fractions import Fraction as F
import io
import itertools
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from sources import (HERE, IDS, COSTS, START, EXPECTED, files, get_calendar, write, check, utc, digest, validate)
from score import (SHARES, best_at_count, maximum, minimum_share, coefficients, make_case)


def csv_bytes(items):
    fields = list(items[0])
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream,fieldnames=fields,lineterminator="\n")
    writer.writeheader()
    for item in items:
        check(list(item)==fields)
        writer.writerow(item)
    return stream.getvalue().encode("ascii")


def challenge():
    counts = checks = 0
    signs = [F(-3,4),F(-1,10),F(0),F(1,5),F(4,5)]
    for multipliers in itertools.product(signs,repeat=4):
        for share in (F(1,10),F(31,400)):
            for fixed in (F(0),F(31,5000)):
                coeff = [(a,fixed) for a in multipliers]
                values = []
                for k in range(5):
                    for subset in itertools.combinations(range(4),k):
                        b = F(START)
                        for j in subset:
                            b += share*b*multipliers[j]-fixed
                        values.append((k,b))
                        counts += 1
                for need in range(5):
                    answer = max(v for k,v in values if k>=need)
                    observed,mask = best_at_count(coeff,share,need)
                    check(answer==observed and len(mask)>=need)
                    if need==0:
                        check(answer==maximum(coeff,share))
                    checks += 1
                check(best_at_count(coeff,share,5) is None)
    # A tie must produce no gain and a sub-fee move cannot improve the account.
    check(maximum([(F(31,20_000_000),F(31,5000))],F(1,10))==START)
    check(maximum([(F(1,1_000_000),F(31,5000))],F(1,10))==START)
    unit = [1754006400,"SOLUSDT",1754010000,1754096400,"time",float(1).hex()]
    validate([unit],(1,0,0))
    invalid = ([unit,unit], [unit[:-1]+["nan"]], [unit[:-1]+["0x0.0p+0"]],
               [unit[:3]+[1769904000]+unit[4:]])
    for bad in invalid:
        try:
            validate(bad,(len(bad),0,0))
        except ValueError:
            pass
        else:
            raise ValueError("bad calendar accepted")
    return dict(enumerated_subsets=counts,count_frontiers_checked=checks,
                impossible_counts=2500,invalid_calendars_rejected=len(invalid),
                zero_or_sub_fee_checks=2)


def run(method):
    source = {name:get_calendar(name) for name in IDS}
    check(source["Adaptive"][1]==source["Monthly"][1])
    preflight = {name:row[2] for name,row in source.items()}
    structure = dict(pins=files(),checks=challenge(),preflight=preflight,
        chronology="Existing histories. Independent reader sent headline results after Plan.md, sources.py and score.py were written but before this harness and lead seal. No design change.")
    if method=="seal":
        stamp = write("Seal.json",dict(utc=utc(),frozen=structure))
        print("seal",stamp)
        return
    seal = (HERE/"Seal.json").read_bytes()
    check(digest(seal)==sys.argv[2] and json.loads(seal)["frozen"]==structure,"seal mismatch")
    summaries,months,records,selection,omissions,passive,exposure = [],[],[],[],[],[],[]
    for family,(events,control,prior) in source.items():
        n = sum(EXPECTED[family][:2])
        for price in COSTS:
            coeff = coefficients(events[:n],price)
            exposure.append(dict(calendar=family,cost=price,bracket=minimum_share(coeff)))
            for share in SHARES:
                rows,monthly,total,dp,change,hold = make_case(family,events,control,price,share)
                records.extend(rows)
                months.extend(monthly)
                summaries.extend(total)
                selection.extend(dp)
                omissions.append(change)
                passive.extend(hold)
                if price=="standard" and share=="7.75%":
                    archive = [m for m in monthly if m["policy"]=="all" and m["mode"]=="budget"]
                    check([F(m["net"])*1_000_000 for m in archive]==prior["original_month_net_micro"])
                    check(F(archive[11]["closing"])*1_000_000==prior["original_year_end_micro"])
                    check(F(archive[-1]["closing"])*1_000_000==prior["original_full_end_micro"])
    check(len(summaries)==96 and len(months)==512 and len(records)==7088)
    outputs = {"Summary.csv":csv_bytes(summaries),"Months.csv":csv_bytes(months),
               "Decisions.csv":csv_bytes(records),"AtLeast100.json":selection,
               "WithoutBest.csv":csv_bytes(omissions),"Control.csv":csv_bytes(passive),
               "Exposure.json":exposure}
    stamps = {name:write(name,data,method=="verify") for name,data in outputs.items()}
    receipt = write("Receipt.json",dict(seal=sys.argv[2],outputs=stamps,
        archived_starts=dict(Adaptive=331,Monthly=112),unpriced=0,
        calculations=len(summaries)//3,month_rows=len(months),decision_rows=len(records)),method=="verify")
    print("receipt",receipt)


if __name__=="__main__":
    check(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,"use Python 3.12 -B")
    check(sys.argv[1] in ("seal","score","verify"))
    run(sys.argv[1])

