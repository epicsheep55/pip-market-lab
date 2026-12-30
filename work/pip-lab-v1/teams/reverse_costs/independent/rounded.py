"""Compare two previously published thresholds on the same saved grids."""
import argparse
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from audit import (PAST, STEPS, FLOOR, TREATMENTS, check, digest, intervals,
                   read_grid, grid_path)


def review():
    baseline=json.loads((HERE/"Review-1.json").read_bytes())
    check(digest(PAST)==baseline["source_sha256"]["Supplement.json"],"Anchor source changed")
    old=json.loads(PAST.read_bytes())["results"]
    common={state:STEPS.copy() for state in TREATMENTS}
    common["combined"]=STEPS.copy()
    records={}
    receipts={}
    for window,sample in baseline["windows"].items():
        path=grid_path(window)
        check(digest(path)==baseline["source_sha256"][path.name],"Grid source changed")
        grid=read_grid(window,sample["funding"]["network_leg"])
        for (rank,state),rows in grid.items():
            name=f"{window}_{rank}_{state}"
            refs=[r for r in old[window]["immediate"] if r["rank"]==rank]
            check(len(refs)==2 and {r["haircut_bps"] for r in refs}=={75,150},
                  "Missing anchor rate")
            check({r["rounded_screen"] for r in refs}=={599_600},"Changed historical screen")
            priced={k for k,v in rows.items() if v[0]=="priced"}
            main={k for k in priced if rows[k][2]>=FLOOR}
            legacy={k for k in priced if rows[k][1]>=refs[0]["rounded_screen"]}
            check(intervals(main)==sample["reviews"][f"{rank}_{state}"]["intervals"],
                  "Original economic result no longer matches")
            common[state].intersection_update(legacy)
            common["combined"].intersection_update(legacy)
            peak=max(legacy,default=None)
            records[name]=dict(passing=intervals(legacy), highest=peak, original=max(main,default=None),
                               lost=sorted(main-legacy), gained=sorted(legacy-main), missing=len(STEPS-priced),
                               at_last=rows[peak][1] if peak is not None else None,
                               at_next=rows[peak+1][1] if peak is not None and peak<9999 else None)
            receipts[name]={k:rows[k][1] for k in priced}
    limit=max(common["combined"])
    adjacent={k:{key:table.get(k) for key,table in receipts.items()}
              for k in sorted({limit,limit+1,baseline["common_last"]})}
    return dict(original_limit=baseline["common_last"], gross_screen=599_600,
                intervals={k:intervals(v) for k,v in common.items()}, common_limit=limit,
                adjacent_gross_receipts=adjacent, groups=records,
                lost=sum(len(v["lost"]) for v in records.values()),
                gained=sum(len(v["gained"]) for v in records.values()),
                missing=sum(v["missing"] for v in records.values()),
                hashes={p.name:digest(p) for p in [HERE/"Review-1.json", HERE/"Rounded.md",
                                                   HERE/"audit.py",Path(__file__)]})


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--record",action="store_true")
    args=parser.parse_args()
    result=review()
    dest=HERE/"Rounded.json"
    text=json.dumps(result,indent=2,sort_keys=True)+"\n"
    if args.record:
        with dest.open("x",encoding="utf-8",newline="\n") as handle:
            handle.write(text)
    check(dest.read_text(encoding="utf-8")==text,"Separate screen comparison changed")
    print({k:v for k,v in result.items() if k not in ("groups","hashes")})
    for name, group in result["groups"].items():
        print(name,group["original"],group["highest"],group["lost"])
