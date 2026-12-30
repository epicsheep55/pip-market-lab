"""Read-only economic comparison or first publication of agreement.json."""
from collections import Counter,defaultdict
from decimal import Decimal as D,getcontext
from pathlib import Path
from hashlib import sha256
import csv, io, json, sys

getcontext().prec=60
HERE=Path(__file__).resolve().parent
ADMIN=HERE/"ledger"
REPLICA=HERE/"independent"
PINS={
 "Seal.json":"95647b08d4e2bc62d391cd8b707219b43fa0d02b168f5f2b0143b047012464e7",
 "independent/Seal.json":"8c4874b3d5754fc8ec5f6b771a0a6068e28e234c9858b31e6ca14dd065f4b110",
 "ledger/Receipt.json":"d4291b983b91628667becfa4d30714f1348ab1ce0293d31dd484df6c4c31aa35",
 "independent/Receipt.json":"d9c1be866251ab19afa13d02e02c4582d6c1c860087f9086bb9a36ff79a4ae21",
}
count=Counter()


def pin(path,target):
    data=path.read_bytes()
    assert sha256(data).hexdigest()==target,path.name
    count["pinned"]+=1
    return data


def equal(left,right,key,bucket):
    assert left==right,(key,left,right)
    count[bucket]+=1


def rows(path):
    return list(csv.DictReader(io.StringIO(path.read_text("ascii"))))


def cases(record):
    return "-".join(record[k] for k in ("slots","bp","rule"))


def canonical(where):
    data={}
    for row in rows(where/"Check.csv"):
        key=(cases(row),row["kind"],row["t"],row["D"],row["symbol"])
        assert key not in data,key
        data[key]=(row["reason"],*(D(row[k]) if row[k] else None for k in ("qty","px","value","left")))
    return data


def main(save):
    for rel,d in PINS.items():
        pin(HERE/rel,d)
    lead=json.loads((ADMIN/"Receipt.json").read_bytes())
    for file,meta in lead["files"].items():
        assert file.isascii() and file.isidentifier() is False and Path(file).name==file
        pin(ADMIN/file,meta["sha256"])
        equal(len(rows(ADMIN/file)),meta["rows"],file,"counts")
    for f,d in json.loads((REPLICA/"Receipt.json").read_bytes())["sha256"].items():
        assert Path(f).name==f
        pin(REPLICA/f,d)
    lead_events=canonical(ADMIN)
    independent_events=canonical(REPLICA)
    assert lead_events.keys()==independent_events.keys()
    for k,x in lead_events.items():
        equal(x,independent_events[k],k,"events_"+k[1])
    reports=json.loads((REPLICA/"Independent.json").read_bytes())
    equal(reports["check_events"],len(lead_events),"all","counts")
    paths=reports["paths"]
    names={"following":"later","sixteen":"all16","year":"year","partial":"partial"}
    for result in rows(ADMIN/"Accounts.csv"):
        key=(cases(result),result["period"])
        mirror=paths[key[0]]["intervals"][names[key[1]]]
        match=(("buys","buy_count"),("completed","closed"),("delayed","deferred_count"),("stops","stops"),
               ("partial_fills","partial_orders"),("executions","filled"),("max_delay","max_delay_hours"),
               ("no_fill","no_fill"),("unmatched_basis","unreturned_cost"),("free","free"),("settled","settled"),
               ("marked","marked"),("net","net"))
        for l,r in match:
            equal(D(result[l]),D(mirror[r]),(*key,l),"period_fields")
        for pref,ref in (("mark","marked_drawdown"),("settled","settled_drawdown")):
            for f,c in (("peak","peak"),("dd","max_dollars"),("dd_fraction","max_fraction")):
                equal(D(result[pref+"_"+f]),D(mirror[ref][c]),(*key,pref,f),"drawdowns")
        for f,c in (("gross","open_move"),("charge","fees")):
            equal(D(result[f]),D(mirror["realized_costs"][c]),(*key,f),"costs")
        equal(D(result["adverse"])+D(result["rounding"]),D(mirror["realized_costs"]["adverse_and_ticks"]),key,"costs")
        equal(sum(map(D,mirror["by_asset"].values())),D(result["net"]),key,"asset_totals")
        equal(len(mirror["queued"]),int(result["queued"]),key,"crossings")
        equal(len(mirror["remaining"]),int(result["unmatched"]),key,"crossings")
        if key[0].endswith("patient"):
            equal(int(result["over_cap"]),0,key,"patient_cap")
    for result in rows(ADMIN/"Months.csv"):
        key=(cases(result),result["month"])
        mirror=paths[key[0]]["monthly"][key[1]]
        for f,c in (("net","net"),("cash","free"),("mark","marked"),("settled","settled"),("closed","closed"),
                    ("purchases","buy_count"),("sale_orders","filled"),("basis","unreturned_cost")):
            equal(D(result[f]),D(mirror[c]),(*key,f),"month_fields")
    for record in rows(ADMIN/"Without.csv"):
        k=cases(record),("year" if record["months"]=="12" else "all16"),record["by"]
        mirror=paths[k[0]]["omissions"][k[1]]["asset" if k[2]=="name" else k[2]]
        equal(record["choice"],str(mirror["key"] or ""),k,"omission_fields")
        equal(len(mirror["removed"]),int(record["omitted"]),k,"omission_fields")
        equal(len(mirror["newly_failed"]),int(record["rejected"]),k,"omission_fields")
        for f,c in (("gain","contribution"),("accepted","accepted"),("closed","closed"),("net","net")):
            equal(D(record[f]),D(mirror[c]),(*k,f),"omission_fields")
    groups=defaultdict(Counter)
    renamed={"accepted":"bought","open_turnover":"E_turnover","close_turnover":"D_turnover","late":"too_late"}
    for scan in rows(ADMIN/"Reviews.csv"):
        groups[cases(scan)][renamed.get(scan["state"],scan["state"])]+=1
    for case in groups:
        equal(dict(groups[case]),paths[case]["reviews"],case,"review_totals")
    proof=dict(inputs=PINS,checks=dict(count),version=sha256(Path(__file__).read_bytes()).hexdigest(),
               all_events=len(lead_events),methods=len(paths),discrepancies=0)
    data=(json.dumps(proof,sort_keys=True,indent=2)+"\n").encode("ascii")
    f=HERE/"Agreement.json"
    if save:
        with f.open("xb") as stream:
            stream.write(data)
    assert f.read_bytes()==data
    print(sha256(data).hexdigest(),dict(count))


if __name__=="__main__":
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)
    assert sys.argv[1:] in (["save"],["check"])
    main(sys.argv[1]=="save")
