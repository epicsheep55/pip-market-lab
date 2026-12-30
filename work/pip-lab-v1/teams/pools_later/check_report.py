"""Verify both study comparisons, local links and the three report tables."""
from pathlib import Path
import re
import sys
from urllib.parse import unquote
sys.path.insert(0,str(Path(__file__).resolve().parent))
import compare
import later as s
assert Path(compare.__file__).resolve()==s.HERE/"compare.py"


def money(value):
    if value is None:
        return "Unknown"
    return "$"+f"{value//1000000}.{value%1000000:06d}"


def cents(value):
    if value is None:
        return "Unknown"
    sign="+" if value>0 else "−" if value<0 else ""
    return f"{sign}{abs(value)//10000}.{abs(value)%10000:04d}¢"


def validate():
    match=compare.run()
    assert match==s.read(s.HERE/"Match.json")
    receipt=s.read(s.HERE/"verify/ReviewReceipt.json")
    assert receipt["prior_unchanged"]
    verification=s.read(s.HERE/"verify/Comparison.json")
    assert not verification["mismatches"]
    for place,hashes in [(s.HERE/"verify",receipt["evidence"]),(s.HERE/"verify",verification["independent"]),
                         (s.HERE,verification["lead"]),(s.HERE/"verify",s.read(s.HERE/"verify/After.json")["sources"])]:
        assert all(s.sha(place/name)==digest for name,digest in hashes.items())
    critic=s.read(s.HERE/"critic/Compared.json")
    files={}
    links=0
    for path in sorted(s.HERE.rglob("*")):
        assert not path.is_symlink()
        if not path.is_file() or path==s.HERE/"Handoff.json":
            continue
        files[path.relative_to(s.HERE).as_posix()]=s.sha(path)
        if path.suffix in (".md",".json",".txt"):
            text=path.read_text(encoding="utf-8")
            assert not re.search(r"(?<![A-Za-z0-9])[1-9A-HJ-NP-Za-km-z]{32,44}(?![A-Za-z0-9])",text),path.name
            if path.suffix==".md":
                for link in re.findall(r"\]\(([^)]+)\)",text):
                    if link.startswith(("https://","#")):
                        continue
                    assert (path.parent/unquote(link.split("#")[0])).resolve().is_file(),(path.name,link)
                    links+=1
    lines=(s.HERE/"README.md").read_text(encoding="utf-8").splitlines()
    table=[[x.strip() for x in line.strip("|").split("|")] for line in lines if line.startswith("|")]
    assert len(table)==26
    trigger=[]
    funding=[]
    ending=[[] for _ in range(7)]
    for key in ("opening","late"):
        q=s.read(s.HERE/f"{key}.json")
        context=q["context"]
        assert q["admitted"]==0 and q["unchanged_cash"]==8000000
        assert context["quality"]["absent"]==critic[key]["missing"]
        assert context["quality"]["usable"]==critic[key]["usable"]==critic[key]["with_predecessor"]
        assert not critic[key]["present_but_blocked"]
        primary=q["conditional"][1]["cases"][0]["separate"]
        assert primary["ledger"]["wins"]==critic[key]["strict_standard_reuse_positive"]
        assert primary["ledger"]["unresolved"]==critic[key]["strict_standard_reuse_unresolved"]
        for r in primary["rows"]:
            trigger.append([f"{key.title()} {r['rank']}",f"{r['reason'].title()} {r['signal']} → {r['due']}",cents(r["change"])])
        assert q["dated"][0]["bought"]==q["dated"][2]["bought"]==0
        ending[0].extend(["No buy"]*2)
        for idx,variant in enumerate((0,2,1,3),1):
            case=q["conditional"][variant]["cases"][0]
            ending[idx].extend(money(case[x]["ledger"]["terminal"]) for x in ("clock","separate"))
        ending[5].extend([money(8000000+primary["ledger"]["passive_sol"])]*2)
        ending[6].extend(["$8"]*2)
        a=q["admission"]
        summary=match["summary"][key]
        funding.append([money(x) for x in (a["minimum_required"],a["ticket_required"],
                       q["dated"][0]["attempts"][0]["reserve"],q["dated"][1]["attempts"][0]["reserve"],
                       a["minimum_immediate_receipt"],summary["best_unchanged_after_both_fees"],
                       summary["best_model_after_both_fees"])])
    assert table[2:8]==trigger
    assert [r[1:] for r in table[10:17]]==ending
    assert [r[1:] for r in table[19:26]]==[list(row) for row in zip(*funding,strict=True)]
    return dict(files=files,prior_unchanged=True,admitted=0,local_links=links,
                checked_table_cells=18+28+14,independent_discrepancies=0,
                strict_reuse_standard=match["strict_reuse_standard"],best_possible_wins=match["best_possible_wins"])


if __name__=="__main__":
    handoff=validate()
    print(len(handoff["files"]),handoff["local_links"],s.put("Handoff.json",handoff))
