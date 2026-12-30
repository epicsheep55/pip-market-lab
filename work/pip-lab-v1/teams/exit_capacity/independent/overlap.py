"""Post-score attribution on the existing patient ledgers. No new choices."""
from collections import Counter
import json
from archive import HERE, N, FEE, ensure, read, fingerprint
from calculate import YEAR, SIXTEEN
from reconcile import files, rows


def main():
    for file, digest in files(HERE/"Receipt.json")["sha256"].items():
        ensure(fingerprint(HERE/file)==digest, file)
    data, _, _ = read()
    ledger = rows(HERE/"Check.csv")
    paths = files(HERE/"Independent.json")["paths"]
    result = {}
    for period,end in (("year",YEAR),("all16",SIXTEEN)):
        for bp in ("10","40"):
            eligible = [row for row in ledger if row["rule"]=="patient" and row["bp"]==bp
                        and row["kind"] in ("buy","sell") and int(row["t"])<end]
            def key(r):
                return int(r["D"]),r["symbol"]
            purchases = {(r["slots"],key(r)):r for r in eligible if r["kind"]=="buy"}
            one = {k for slots,k in purchases if slots=="1"}
            three = {k for slots,k in purchases if slots=="3"}
            def subtotal(slots, cohort):
                counts = Counter()
                moves = {k:N(0) for k in ("gross","fee","adverse","tick","friction","net")}
                counts["buys"] = len(cohort)
                for r in eligible:
                    if r["slots"]!=slots or r["kind"]!="sell" or key(r) not in cohort:
                        continue
                    purchase = purchases[slots,key(r)]
                    raw = data[r["symbol"]]
                    q=N(r["qty"])
                    a=raw[int(purchase["t"])].open
                    b=raw[int(r["t"])].open
                    buy=N(purchase["px"])
                    sell=N(r["px"])
                    change=q*(b-a)
                    fee=q*(buy+sell)*FEE
                    drag=q*(buy-a+b-sell)
                    adverse=q*(a+b)*N(bp)/10000
                    net=N(r["value"])-q*buy*(1+FEE)
                    ensure(change-fee-drag==net, ("sale", key(r)))
                    moves["gross"]+=change
                    moves["fee"]+=fee
                    moves["adverse"]+=adverse
                    moves["tick"]+=drag-adverse
                    moves["friction"]+=drag+fee
                    moves["net"]+=net
                    counts["filled"]+=int(q>0)
                    counts["closed"]+=int(N(r["left"])==0)
                counts["remaining"]=len(cohort)-counts["closed"]
                return {**counts, **moves}
            pieces = dict(one_shared=subtotal("1",one&three),three_shared=subtotal("3",one&three),
                          one_only=subtotal("1",one-three),three_only=subtotal("3",three-one))
            for label,slots in (("one","1"),("three","3")):
                expected=paths[slots+"-"+bp+"-patient"]["intervals"][period]
                for measure, field in [("net","net"),("closed","closed"),("buys","buy_count")]:
                    both=sum(pieces[label+"_"+c][measure] for c in ("shared","only"))
                    ensure(both==N(expected[field]),(period,bp,label,measure))
            result[period+"_"+bp]=pieces
            print(period,bp,[(k,v["buys"],v["remaining"],str(v["net"])) for k,v in pieces.items()])
            print(pieces["three_only"])
    payload=dict(calculator=fingerprint(HERE/"overlap.py"),receipt=fingerprint(HERE/"Receipt.json"),
                 scope="Post-score descriptive attribution of original patient admissions", cohorts=result)
    output=HERE/"Overlap.json"
    if output.exists():
        ensure(files(output)==json.loads(json.dumps(payload,default=str)), "attribution changed")
    else:
        with output.open("x",encoding="utf-8",newline="\n") as f:
            json.dump(payload,f,sort_keys=True,indent=2,default=str)
            f.write("\n")
    print(fingerprint(output))


if __name__=="__main__":
    main()
