"""PIP-203 frozen historical settlement comparison."""
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from freeze import HERE, lock, require, record, load, sha


def code_lock(create=False):
    require(sys.version_info[0:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, "Python 3.12 -I -S -B")
    freeze = lock()
    require(freeze=="2b7eaa0b9a91882de930e8cac6dfd791caaa846300cc65c3a91e95bc9d7f5901","frozen sources")
    sources = {n:sha(HERE/n) for n in ("run.py","tests.py","settled.py","histories.py")}
    from tests import checks
    tests = checks()
    dest = HERE / "Code.json"
    stamp = datetime.now(UTC).isoformat() if create and not dest.exists() else load(dest)["utc"]
    return record(dest.name, dict(utc=stamp,design=freeze,sha256=sources,synthetic=tests),create)


def summarize(results, detail, chosen):
    count = Counter()
    unique, middle = set(), set()
    for k in chosen:
        r = results[k]
        d = detail[k]
        count[d["status"]] += 1
        for record in d["observations"]:
            unique.add(tuple(record[:2]+record[3:5]))
            middle.add(tuple(record[:2]))
    full = [k for k in chosen if results[k]["end"] is not None]
    strict = [k for k in chosen if detail[k]["status"]=="complete"]
    over = [k for k in strict if results[k]["n"]>=100]
    def greatest(keys,field):
        if not keys:
            return None
        maximum = max(results[k][field] for k in keys)
        return dict(value=maximum, paths=[k for k in keys if results[k][field]==maximum])
    return dict(count=len(chosen),by_coverage=dict(count),observed_sales=sum(results[k]["n"] for k in chosen),
                unique_times_and_assets=len(middle),unique_entry_exit_pairs=len(unique),
                complete_balances=len(full),fully_priced=len(strict),priced_100=len(over),
                priced_100_positive=sum(results[k]["end"]>8_000_000 for k in over),
                under_100=[k for k in chosen if results[k]["n"]<100],
                short_by_status=dict(Counter(detail[k]["status"] for k in chosen if results[k]["n"]<100)),
                zero_sales=[k for k in chosen if not results[k]["n"]],
                known_hits=[k for k in chosen if results[k]["doubled"] is not None],
                unknown_target=[k for k in chosen if detail[k]["status_16"]=="unknown"],
                above_cash=[k for k in full if results[k]["end"]>8_000_000],
                above_both=[k for k in full if results[k]["hold_sol"] is not None and results[k]["end"]>max(8_000_000,results[k]["hold_sol"])],
                gains_after_removal=[k for k in full if detail[k]["without_top"]["prefix"]>8_000_000],
                strongest_peak=greatest(chosen,"peak"), strongest_full_peak=greatest(strict,"peak"),
                strongest_end=greatest(full,"end"), strongest_full_end=greatest(strict,"end"),
                strongest_100_peak=greatest(over,"peak"),strongest_100_end=greatest(over,"end"),
                largest_draw=greatest(chosen,"draw"),
                smallest_known_end=min([results[k]["end"] for k in full],default=None))


def run(create=False):
    code = code_lock()
    from histories import histories
    from settled import illustrations
    results, details = histories()
    cases = {"all":list(results)}
    for name, grow in (("roles",False),("growth",True)):
        cases[name] = [k for k in results if ("|growth|" in k)==grow]
        for group in ("majors","solana"):
            for phase in ("validation","later"):
                cases[name+"|"+group+"|"+phase]=[k for k in cases[name] if k.startswith(group+"|") and k.endswith("|"+phase)]
    summary = {key:summarize(results,details,cases[key]) for key in cases}
    outputs = {"Results.json":results,"Detailed.json":details,"Summary.json":summary,"Rates.json":illustrations()}
    digests = {k:record(k,v,create) for k,v in outputs.items()}
    receipt = dict(code=code,sha256=digests,study="PIP-203",paths=len(results),
                   selector_scores=4*6*12,funding_reviews=sum(d.get("funding_reviews",0) for d in details.values()))
    print(record("Receipt.json",receipt,create))
    for name in ("all","roles","growth"):
        x = summary[name]
        print(name, x["by_coverage"], "peaks", x["strongest_peak"], "end", x["strongest_end"], "hits", x["known_hits"])


if __name__ == "__main__":
    require(sys.argv[1:] in (["seal"],["score"],["verify"]), "seal, score, verify")
    if sys.argv[1]=="seal":
        print(code_lock(True))
    else:
        run(sys.argv[1]=="score")
