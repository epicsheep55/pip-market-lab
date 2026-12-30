"""Independent post-score consistency test and immutable lead comparison."""
import csv
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
import io
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
KEYS = ["period", "bps", "mode", "arm"]
OUTPUTS = {"Accounts.csv": KEYS, "Trades.csv": KEYS + ["entry","symbol"], "Monthly.csv": KEYS + ["month"]}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sha(data):
    return sha256(data).hexdigest()


def table(data, fields):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    packed = {}
    for row in reader:
        key = tuple(row[k] for k in fields)
        require(key not in packed, "duplicate " + str(key))
        packed[key] = row
    return packed


def write(filename, obj, create):
    raw = (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("ascii")
    path = ROOT / filename
    if create:
        with path.open("xb") as f:
            f.write(raw)
    require(path.read_bytes() == raw, "changed " + filename)
    print(filename,sha(raw))


def known():
    rec = json.loads((ROOT / "Receipt.json").read_bytes())
    for name, expected in rec["files"].items():
        require(sha((ROOT / name).read_bytes()) == expected,name)
    return rec


def matched():
    rec = known()
    summary = {}
    differences = []
    for name, fields in OUTPUTS.items():
        left = (ROOT / name).read_bytes()
        right = (ROOT.parent / name).read_bytes()
        check = table(left,fields)
        lead = table(right,fields)
        checked = missing = differing = 0
        for key in sorted(set(check) | set(lead)):
            if key not in check or key not in lead:
                differences.append([name,key,"absent from", "independent" if key not in check else "lead"])
                missing += 1
                continue
            for field, value in check[key].items():
                observed = lead[key].get(field)
                if observed != value:
                    differences.append([name,key,field,value,observed])
                    differing += 1
                checked += 1
        summary[name] = dict(independent=rec["files"][name], lead=sha(right), independent_rows=len(check),
                             lead_rows=len(lead), fields_compared=checked, missing_rows=missing,
                             unequal_fields=differing)
    return dict(ok=not differences, files=summary, mismatch_count=len(differences), first_ten=differences[:10],
                script=sha(Path(__file__).read_bytes()))


def algebra():
    known()
    rows = table((ROOT / "Trades.csv").read_bytes(), OUTPUTS["Trades.csv"])
    check = json.loads((ROOT / "Checks.json").read_bytes())
    scale_20 = (3_100_000_000 * 10000 // 10020) * 9980
    scale_50 = (3_100_000_000 * 10000 // 10050) * 9950
    ratio = Fraction(scale_50,scale_20)
    out = {}
    for p in ("early","later"):
        rates = {}
        for rate in ("20","50"):
            result = { (day,token,arm): row for (period,bps,mode,arm,day,token), row in rows.items()
                      if (period,bps,mode)==(p,rate,"fixed") }
            rates[rate] = result
            for row in result.values():
                require(int(row["debit"])==3_100_000_000,"different stake")
                require(int(row["principal"])==3_100_000_000*10000//(10000+int(rate)),"different principal")
        require(rates["20"].keys()==rates["50"].keys(),"changed active set")
        require(all(rates["20"][k]["exit"] == rates["50"][k]["exit"] for k in rates["20"]),"exit mismatch")
        info = {x["bps"]:x for x in check if x["period"]==p}
        require(info[20]["paired"] and info[50]["paired"],"not paired")
        switched = info[20]["switched"]
        require(switched==info[50]["switched"],"changed switches")
        delta = abs(info[20]["net_difference"] * ratio - info[50]["net_difference"])
        limit = 2 * switched * (1+ratio)
        require(delta < limit and limit < 4 * switched,"fee identity")
        out[p] = dict(switched=switched, actual_residual_microdollars=float(delta),
                      bound_microdollars=float(limit), absolute_rate_gap_microdollars=4 * switched,
                      paired_net_20=info[20]["net_difference"],paired_net_50=info[50]["net_difference"])
    return dict(script=sha(Path(__file__).read_bytes()), ratio=str(ratio), multiplier=float(ratio), tests=out)


if __name__=="__main__":
    mode,=sys.argv[1:]
    require(mode in ("algebra","reconcile","check"),"unknown mode")
    if mode in ("algebra","check"):
        write("Identity.json",algebra(),mode=="algebra")
    if mode in ("reconcile","check"):
        result=matched()
        write("Agreement.json",result,mode=="reconcile")
        require(result["ok"],"retained discrepancy")
