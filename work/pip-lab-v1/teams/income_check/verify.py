"""PIP-192. Reconcile separate source observations and independent arithmetic offline."""
import json
import re
import subprocess
import sys
from decimal import Decimal
from urllib.parse import unquote
from income import HERE,calculate,digest,lock,require


def read(name):
    return json.loads((HERE/name).read_bytes())


def main():
    result=calculate()
    require(result==read("Results.json")["sealed"],"Lead calculation")
    for test in ("review/check.py","review/compare.py"):
        subprocess.run([sys.executable,"-B",str(HERE/test)],check=True,stdout=subprocess.DEVNULL)
    independent=read("review/Match.json")
    require(independent["verified_checks"]==50 and independent["discrepancies"]==0,"Independent checks")
    receipt=read("review/Receipt.json")
    require(all(digest("review/"+f)==v for f,v in receipt["hashes"].items()),"Reviewer inputs")
    paper,guide=read("Sources.json")["sources"]
    other,fin=read("review/Article.json"),read("review/FINRA.json")
    facts,scope=paper["observed"],other["scope"]
    pairs=[
        (paper["url"],other["url"]),(paper["title"],other["title"]),
        (paper["byline"],[author.removesuffix(", CFA") for author in other["authors"]]),
        (paper["published"],other["date_published_in_page"]),
        (paper["research_edition"],other["report_year_in_article"]),
        (facts["initial_annual_basis_points"],scope["annual_starting_rate_basis_points"]),
        (facts["years"],scope["horizon_years"]),
        (facts["modeled_percent_funds_remaining_probability"],scope["model_success_target_percent"]),
        (facts["stock_weight_percent"],scope["equity_weight_percent"]),
        (guide["url"],fin["url"]),(guide["title"],fin["title"].split(" | ")[0])]
    require(all(a==b for a,b in pairs),"Primary notes")
    require(paper["direct_http_status"]==other["http_status"]==guide["direct_http_status"]==fin["status"]==200,
            "Access status")
    own=read("review/Independent.json")
    require(result["monthly"]==own["monthly_usd"] and result["first_year"]==own["year_one_usd"],
            "Income target")
    txt=(HERE/"README.md").read_text(encoding="utf8")
    for a,b in zip(result["illustrations"],own["illustrations"],strict=True):
        require((a["basis_points"],a["starting_usd"])==(b["initial_bps"],b["rounded_usd"]),"Rates")
        require(Decimal(a["starting_usd"])*100==b["minimum_whole_cents"],"Cent sufficiency")
        prefix=f'| {a["basis_points"]/100:.1f}% | ${Decimal(a["starting_usd"]):,.2f} | '
        require(txt.count(prefix)==1,"Capital table")
    for path in own["sequences"]:
        high=path["months"][0]["percent"]>0
        name="gain_first" if high else "loss_first"
        recorded=result["fixed_month_end_withdrawals"][name]
        require(Decimal(recorded["ending"])==path["final"],"Ending")
        require(Decimal(result["no_withdrawal"][name]["ending"])==path["without_withdrawals"],"Compounding")
        for a,b in zip(recorded["months"],path["months"],strict=True):
            require(a["percent"]==b["percent"] and Decimal(a["end"])==b["after_draw"],"Sequence")
        label="+5%, then −5%" if high else "−5%, then +5%"
        first,last=path["months"]
        row=f'| {label} | ${first["after_draw"]:,} | ${last["after_draw"]:,} |'
        require(txt.count(row)==1,"Spending table")
    z,y=result["zero_real_return"],own["real_zero"]
    require(z["complete_months"]==y["full_months"] and z["last_partial"]==y["available_in_short_month"] and
            z["gap"]==y["unfunded_total"] and int(Decimal(own["real_zero_full"]["start"]))==z["required"],
            "Depletion")
    require(result["finra_annualized_percent"]==own["finra"]["annualized_pct"],"Annualization")
    require(result["target_pct_on_eight_dollars"]==125000,"Small account")
    links=set()
    local=0
    for f in HERE.rglob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)",f.read_text(encoding="utf8")):
            if link.startswith("https://"):
                links.add(link)
                continue
            dest=(f.parent/unquote(link.split("#")[0])).resolve()
            require(dest==HERE/"Release.json" or dest.is_file() or
                    (dest==HERE/"review" and (dest/"README.md").is_file()),"Local link "+str(dest))
            local+=1
    require({paper["url"],guide["url"]}<=links,"Both sources linked")
    files={f.relative_to(HERE).as_posix():digest(f.relative_to(HERE)) for f in sorted(HERE.rglob("*"))
           if f.is_file() and f.suffix in (".json",".md",".py") and f.name!="Release.json"}
    result_hash=lock("Release.json",dict(task="PIP-192",files=files,matched_public_metadata=len(pairs),
        checked_table_rows=6,local_links=local,independent_checks=50,financial_activity=False,
        latest_rate_claim=False,bot_sizing=False))
    print("Verified PIP-192,",len(files),"files,",local,"local links, six table rows,",result_hash)


if __name__=="__main__":
    main()
