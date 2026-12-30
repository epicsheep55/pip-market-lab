"""Read-only artifact, key conclusion and link verification for PIP-197."""
import json
from pathlib import Path
import re
import runpy

HERE=Path(__file__).resolve().parent
check=runpy.run_path(str(HERE/"compare.py"))
require,digest,read,save,get=[check[k] for k in ("require","digest","read","save","independent")]
check["seal"](False)
paths=get("Paths")
both=get("Both")
free=paths["later|scaled|free"]
late=paths["later|scaled|standard"]
first=paths["validation|scaled|standard"]
require(free["net"]==2206849074<free["start"]*6//100 and not free["meets_growth_target"],"gross ceiling")
require(all(not p["every_month_at_least_one"] and not p["at_least_ten_thousand"] for p in paths.values()),
        "monthly claims")
require(first["net"]==2379798498 and first["no_month_net"]==-786881384 and
        first["omissions"]["month"]["removed_key"]=="2025-10" and first["no_month_n"]==103,"earlier")
require(late["net"]==661199306 and late["no_sale_net"]==23158643 and late["no_month_net"]==61046806
        and late["omissions"]["month"]["removed_key"]=="2026-05" and late["no_month_n"]==102,"later")
require(all(p["above_one"]==p["above_fixed"]==2 for p in (first,late)),"one percent")
require(all(x["budget_end"] is not None for p in paths.values() if p["case"]=="scaled"
            for x in p["omissions"].values()),"expanded budget")
require(sum(p["budget_end"] is None for p in paths.values())==1 and
        paths["later|small|higher"]["budget_end"] is None,"funding failure")
require([both["scaled|standard|"+mode]["common_extra"] for mode in ("all","sale","month")]==
        [857,30,None],"extra cost tolerance")
require(all(both["scaled|"+mode+"|month"]["common_extra"] is None
            for mode in ("lower","standard","higher")),"concentration")
require(get("Comparison")["matched_values"]==68255 and not get("Comparison")["disagreements"],"comparison")
texts=["Review.md","Design.md"]
links=[href for file in texts for href in re.findall(r"\]\(([^)]+)\)",read(HERE/file).decode("utf-8"))]
require(all((HERE/path).is_file() for path in links),"bad evidence link")
files=texts+["account.py","bars.py","check.py","compare.py","limits.py","receipt.py","Seal.json",
             "CompareSeal.json","Independent.json","Comparison.json","Bars.json","Both.json","Depth.json",
             "Paths.json","Scaling.json","Slippage.json","Synthetic.json"]
out=dict(study="PIP-197",role="challenge",links_checked=len(links),
         sha256={name:digest(read(HERE/name)) for name in files})
print(save("Receipt.json",out))
