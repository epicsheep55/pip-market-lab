"""PIP-215 supplementary accounting. Reads issued local ledgers only."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))

from collections import defaultdict
import csv
from datetime import datetime
from decimal import Decimal as D, getcontext
import io
import json
from record import (HERE, SNAP, check, encode, hash_of, output, pins, read, require_version,
                    save, table, verify_seal)

getcontext().prec = 64
DIAG = (HERE/"Diagnostics.md",HERE/"diagnostic.py",HERE/"Seal.json",SNAP/"kucoin_usdt.json",
        SNAP/"Receipt.json",SNAP/"README.md")
TOL = D("1e-40")


def withdrawn():
    saved = read(SNAP/"kucoin_usdt.json")
    check(hash_of(saved) == json.loads(read(SNAP/"Receipt.json"))["sha256"]["kucoin_usdt.json"],
          "Unrecognized withdrawal snapshot")
    options = [v for v in json.loads(saved)["items"] if v["isWithdrawEnabled"] is True]
    floor = min(D(x["withdrawMinFee"]) for x in options)
    zero = sum(D(x["withdrawFeeRate"]) == 0 and D(x["withdrawMinFee"]) == floor for x in options)
    check(zero > 0 and floor > 0, "Unpriced minimum")
    return dict(enabled=len(options),minimum=floor,minimum_with_zero_rate=zero)


def split(a,b,logs):
    u = {(v[0],v[1]):D(v[10]) for v in a["sales"]}
    v = {(t[0],t[1]):D(t[10]) for t in b["sales"]}
    shared = u.keys() & v.keys()
    new = u.keys() - v.keys()
    removed = v.keys() - u.keys()
    check(len(u)==len(a["sales"]) and len(v)==len(b["sales"]), "Duplicate choice")
    both = sum((u[k]-v[k] for k in sorted(shared)),D(0))
    add = sum((u[k] for k in sorted(new)),D(0))
    lost = sum((v[k] for k in sorted(removed)),D(0))
    result = D(a["closed_net"])-D(b["closed_net"])
    check(abs(result-(both+add-lost))<TOL, "Counterfactual decomposition")
    cat = defaultdict(list)
    for k in sorted(removed):
        tag,stage = logs.get(k,("unknown",""))
        category = "rejected_"+stage if stage in ("close","open") else tag
        cat[category].append(v[k])
    detail = {k:dict(count=len(w),net=sum(w,D(0))) for k,w in sorted(cat.items())}
    resolved = a["net"] is not None and b["net"] is not None
    return dict(shared=len(shared), shared_difference=both, lot_only=len(new), lot_only_net=add,
                fractional_only=len(removed), fractional_only_net=lost,
                fractional_only_by_lot_status=detail, closed_difference=result,
                final_difference=result if resolved else None)


def comparison(accounts, logs):
    example = withdrawn()
    rows, attribution = [], {}
    for key, path in sorted(accounts.items()):
        total,net = path["cash"],path["net"]
        if key.endswith("/lot"):
            control = accounts[key[:-3]+"frac"]
            attribution[key[:-4]] = split(path,control,logs[key])
        if net is None:
            rows.append([key,None,None,None,None,None])
            continue
        room = max(D(0),D(net))
        check(room == D(path["transfer_room"]), "Transfer threshold")
        rows.append([key,total,net,room,example["minimum"],D(total)-example["minimum"]])
    return dict(example=example,matched=attribution), table(
        ["case","cash","net","max_positive_transfer_cost","one_time_example","after_example"], rows)


def issue(action,diagpin,receiptpin):
    seal = read(HERE/"DiagnosticSeal.json")
    check(hash_of(seal) == diagpin and json.loads(seal)["inputs"] == pins(DIAG), "Diagnostic seal")
    primary = read(HERE/"Receipt.json")
    check(hash_of(primary) == receiptpin, "Primary receipt")
    receipt = json.loads(primary)
    verify_seal(receipt["seal"])
    blobs = {fn:read(HERE/fn) for fn in ("Accounts.json","Reviews.csv")}
    for name,body in blobs.items():
        check(receipt["outputs"][name]==hash_of(body), "Source ledger")
    logs = defaultdict(dict)
    for row in csv.DictReader(io.StringIO(blobs["Reviews.csv"].decode("ascii"))):
        if row["case"].endswith("/lot") and row["symbol"]:
            t = int(datetime.fromisoformat(row["decision_utc"]).timestamp())
            logs[row["case"]][t,row["symbol"]] = row["disposition"],row["stage"]
    comparison_json,thresholds = comparison(json.loads(blobs["Accounts.json"]),logs)
    files = {"Transfers.csv":thresholds,"Comparison.json":encode(comparison_json)}
    hashes = {k:output(k,v,action=="issue") for k,v in files.items()}
    fields = dict(seal=diagpin,receipt=receiptpin,outputs=hashes)
    if action == "issue":
        save("DiagnosticReceipt.json",fields)
    else:
        old = json.loads(read(HERE/"DiagnosticReceipt.json"))
        check(all(old[k]==v for k,v in fields.items()),"Diagnostics receipt")
        print("Verified",len(hashes),"supplements")


if __name__ == "__main__":
    require_version()
    match sys.argv[1:]:
        case ["seal"]:
            print(withdrawn())
            save("DiagnosticSeal.json",dict(inputs=pins(DIAG)))
        case [action,diagpin,receiptpin] if action in ("issue","repeat"):
            issue(action,diagpin,receiptpin)
        case _:
            raise SystemExit("diagnostic.py seal | issue DIAGNOSTIC_PIN PRIMARY_PIN | repeat DIAGNOSTIC_PIN PRIMARY_PIN")
