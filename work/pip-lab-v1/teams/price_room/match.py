"""Reproduce the original comparison failure and include all independent coverage fields."""
from pathlib import Path
import sys
from datetime import datetime, UTC

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import compare as original
from evidence import read, digest, require, emit, json_data


def main():
    files=original.verify_receipts()
    require(files==read(ROOT/"ComparisonSeal.json")["sha256"],"original comparison")
    files.update({p:digest(ROOT/p) for p in ("ComparisonSeal.json","Correction.md","match.py")})
    seal=ROOT/"MatchSeal.json"
    if sys.argv[1:]==["seal"] and not seal.exists():
        emit(seal.name,json_data(dict(sha256=files,utc=datetime.now(UTC).isoformat())))
    require(read(seal)["sha256"]==files,"second comparison files")
    if sys.argv[1:]==["seal"]:
        return
    require(sys.argv[1:]==["run"],"seal or run")
    try:
        original.main()
    except ValueError as err:
        failure=str(err)
        require(failure=="PIP-190 Coverage.majors|11|later fields","unexpected first comparison error")
    else:
        raise ValueError("first failure missing")
    revised=original.coverage()
    extra=0
    for name,item in read(ROOT/"Coverage.json").items():
        if item["status"]=="ELIGIBLE":
            revised[name].update(absent_sol_hours=item["sol"]["intervening_gaps"],
                                 adverse_open=item["worse_opens"],stops=item["stops"])
            extra+=3
    require(extra==30,"additional comparisons")
    grid="key bp f n base net sol best trim_n trim_net wins losses flat debits credits funded_cash trim_funded_cash first_block first_block_cash".split()
    joint="pair bp cap trim_cap joint_cap trim_joint_cap budget_cap trim_budget_cap funded_joint_cap trim_funded_joint_cap".split()
    sources={"Coverage":revised,"Sales":original.sales(),"Envelope":read(ROOT/"Envelope.json"),
             "Boundaries":original.proof_rows(),"Grid":original.align(original.load_csv(ROOT/"Grid.csv"),grid),
             "Joint":original.align(read(ROOT/"Joint.json"),joint)}
    require((ROOT/"Envelope.json").read_bytes()==(original.OTHER/"Envelope.json").read_bytes(),"envelope bytes")
    counts={}
    for table,source in sources.items():
        reviewed=read(original.OTHER/(table+".json"))
        if isinstance(source,list):
            fields={"Sales":["key","decision"],"Joint":["pair","bp"],"Grid":["key","bp","f"]}.get(table,["key","bp"])
            def order(r):
                return tuple(r[k] for k in fields)
            for data in (source,reviewed):
                require(len({order(t) for t in data})==len(data),table+" unique identities")
                data.sort(key=order)
        counts[table]=dict(rows=len(source),scalars=original.compare(source,reviewed,table))
    receipt=dict(checks=counts,scalars=sum(v["scalars"] for v in counts.values()),rejected=original.challenge_checker(),
                 envelope_digest=digest(ROOT/"Envelope.json"),seal=digest(seal),mismatches=0,
                 reproduced_error=failure,added_coverage_fields=extra)
    emit("Agreement.json",json_data(receipt))
    print(json_data(receipt).decode())


if __name__=="__main__":
    main()
