"""PIP-215 follow-up accounting. Verify primary and independent outputs across time."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))

from collections import defaultdict
from datetime import datetime, UTC
from decimal import Decimal as D, getcontext
import csv
import io
import json
from record import HERE, check, hash_of, read, encode, table, output, require_version

getcontext().prec = 64
SECOND = HERE/"independent"/"original"
FIELDS = ("purchases","sales","closed_credits","all_debits","closed_gain","start_plus_closed_net",
          "available_cash","outstanding_debit","open_coin","open_units")
STAMPS = ("2026-08-01","2026-12-01","2026-12-28")
TOL = D("1e-38")


def money(actual,expected):
    check(abs(D(actual)-D(expected)) < TOL, "Amount " + str(actual) + " / " + str(expected))


def checkpoint(path, cutoff):
    t = int(datetime.fromisoformat(cutoff).replace(tzinfo=UTC).timestamp())
    check(path["unresolved"] is None, "Revisit unresolved position")
    entered = [r for r in path["sales"] if r[2] < t]
    closed = [r for r in entered if r[3] < t]
    pending = [r for r in entered if r[3] >= t]
    check(len(pending)<=1,"Multiple positions")
    debit = sum((D(r[8]) for r in entered),D(0))
    credit = sum((D(r[9]) for r in closed),D(0))
    profit = sum((D(r[10]) for r in closed),D(0))
    outstanding = sum((D(r[8]) for r in pending),D(0))
    available = 8+credit-debit
    money(8+profit,available+outstanding)
    return dict(purchases=len(entered),sales=len(closed),closed_credits=credit,all_debits=debit,
                closed_gain=profit,start_plus_closed_net=8+profit,available_cash=available,
                outstanding_debit=outstanding,open_coin=pending[0][1] if pending else None,
                open_units=pending[0][5] if pending else None)


def run():
    main = read(HERE/"Accounts.json")
    replicated = read(SECOND/"Replica.json")
    compar = json.loads(read(SECOND/"Agreement.json"))
    check(hash_of(main)==compar["other"] and hash_of(replicated)==compar["independent"] and
          not compar["discrepancies"],"Independent agreement")
    check(hash_of(read(HERE/"Checkpoints.md"))==
          "2a2c21f559d6cb003d4a5f58130d04a8297249ce6727445fa849fefeefa74aea","Checkpoint plan")
    cases = json.loads(main)
    replicas = json.loads(replicated)
    stamps = json.loads(read(SECOND/"Checkpoints.json"))["stamps_exclusive_utc"]
    accounting = json.loads(read(SECOND/"Diagnostics.json"))["accounts"]
    own = json.loads(read(HERE/"Comparison.json"))["matched"]
    verified = defaultdict(int)
    rows = []
    for k,acc in sorted(cases.items()):
        result = accounting[k]
        money(acc["transfer_room"],result["transfer_room"])
        money(D(acc["cash"])-D(".5"),result["terminal_less_one_fee"])
        verified["transfer_accounts"] += 1
        for mode,parts in (("by_coin",lambda r:r[1]),("by_sale_month",lambda r:
                datetime.fromtimestamp(r[3], UTC).strftime("%Y-%m"))):
            groups = defaultdict(list)
            for row in acc["sales"]:
                groups[parts(row)].append(row)
            check(set(groups) == set(result[mode]),"Calendar groups")
            for name,ls in groups.items():
                other = result[mode][name]
                check(len(ls)==other["count"],"Group count")
                for i,label in enumerate(("debits","credits","net"),8):
                    money(sum(D(r[i]) for r in ls),other[label])
                verified[mode] += 1
        if k.endswith("/lot"):
            attribution = own[k[:-4]]
            matches = compar["decomposition"][k]
            for v,w in (("shared","shared_entries"),("shared_difference","shared_net_difference"),
                        ("lot_only","lot_only_entries"),("lot_only_net","lot_only_net"),
                        ("fractional_only","fraction_only_entries"),("fractional_only_net","fraction_only_net"),
                        ("final_difference","lot_minus_fraction_terminal")):
                money(attribution[v],matches[w])
            verified["attribution_accounts"] += 1
        if k.split("/")[0] not in ("prior","all"):
            continue
        for tag in ("primary","rerank"):
            isbase = tag=="primary"
            x = acc if isbase else acc.get("rerank")
            if x is None:
                continue
            y = replicas[k] if isbase else replicas[k]["rerank"]
            for cutoff in STAMPS:
                if cutoff==STAMPS[-1] and k.startswith("prior/"):
                    continue
                a = checkpoint(x,cutoff)
                cross = checkpoint(y,cutoff)
                tests = [cross]
                if cutoff in stamps and isbase:
                    tests.append(stamps[cutoff][k])
                    verified["direct_checkpoint_comparisons"] += 1
                for b in tests:
                    for key in FIELDS:
                        if key == "open_coin" or a[key] is None:
                            check(a[key] == b[key],"Open units")
                        else:
                            money(a[key],b[key])
                verified["ledger_checkpoints"] += 1
                rows.append([k,tag,None if isbase else acc["best_asset"],cutoff,*[a[f] for f in FIELDS]])
    return table(["case","path","excluded","cutoff_exclusive",*FIELDS],rows),dict(verified)


if __name__ == "__main__":
    require_version()
    action, = sys.argv[1:]
    check(action in ("issue","repeat"),"Explicit stage")
    rows,counts = run()
    pin = output("Checkpoints.csv",rows,action=="issue")
    proof = dict(checkpoint_csv=pin,matched=counts,inputs={
        p.relative_to(HERE).as_posix():hash_of(read(p)) for p in (
        HERE/"Accounts.json", HERE/"Checkpoints.md",HERE/"Comparison.json", HERE/"checkpoints.py",
        SECOND/"Agreement.json", SECOND/"Replica.json", SECOND/"Checkpoints.json", SECOND/"Diagnostics.json")})
    print("Match.json",output("Match.json",encode(proof),action=="issue"),counts)
