"""PIP-51 data-only scan with deterministic CSV receipts."""
from collections import Counter
import csv
import hashlib
import json
import sys
from seal import HERE,OUT,check,digest,canon,stamp,verify,read
from hours import History,GROUPS,episodes,CODES
from impact import assess
NOTE="63659945d1efada8e8bad0b373e1194197ecd71d04ba96d1b3228ef2b893e515"


class Table:
    def __init__(self,name):
        self.path=OUT/(name+".csv")
        self.items=[]
        self.names=None

    def add(self,**row):
        if self.names is None:self.names=tuple(row)
        check(tuple(row)==self.names,"header changed")
        self.items.append(tuple(row.values()))

    def finish(self,create):
        check(self.path.resolve()==self.path,"output path")
        sha=hashlib.sha256()
        def append(content):
            data=content.encode("ascii")
            sha.update(data)
            if stream:stream.write(data)
            return len(content)
        stream=self.path.open("xb") if create else None
        try:
            self.write=append
            w=csv.writer(self,lineterminator="\n")
            w.writerow(self.names or ())
            w.writerows(self.items)
        finally:
            if stream:stream.close()
        check(sha.hexdigest()==digest(self.path),"regeneration mismatch",self.path.name)
        return dict(sha256=sha.hexdigest(),rows=len(self.items))


def sample(x,start,end,title,tables):
    slot=Counter()
    details=Counter()
    source_counts=Counter()
    runs=Counter()
    groups=Counter()
    histogram=Counter()
    causes=Counter()
    individual=Counter()
    for i in range(start,end):
        tag,members,bad=x.detect(i)
        check(tag==x.tags[i],"membership")
        n=len(members)
        histogram[n,len(bad)]+=1
        no_raw=tuple(j for j in bad if not x.raw[j][i])
        usable_neighbors=tuple(s for s in bad if i>0 and i+1<x.n and x.valid(s,i-1) and x.valid(s,i+1))
        for sym in x.symbols:
            state=x.label(sym,i)
            source_counts[state]+=1
            if x.valid(sym,i):slot["valid"]+=1
            elif not x.stored(sym,i):slot["file_unavailable"]+=1
            elif not x.active(sym,i):slot["boundary"]+=1
            else:
                slot["internal"]+=1
                causes[state]+=1
                individual[sym]+=1
        groups[tag]+=1
        if not bad:continue
        details["hole_hours"]+=1
        details["none_intersect"]+=int(len(no_raw)==len(bad))
        details["no_rows_or_intervals_"+tag]+=int(all(x.label(s,i)=="no_raw_interval" for s in bad))
        details["no_exact_open_"+tag]+=int(all(x.trades[s][i]==-1 for s in bad))
        details["affected_"+tag]+=len(bad)
        details["at_least_one_raw_"+tag]+=int(len(no_raw)!=len(bad))
        details["all_supported_missing_min4"]+=int(len(bad)==n>=4)
        details["all_seven_missing"]+=int(len(bad)==n==7)
        details["isolated_immediate_neighbors"]+=int(tag=="isolated" and bool(usable_neighbors))
        if title=="archive":
            tables["hours"].add(group=x.group,utc=x.utc(i),window="warmup" if i<x.first else "evaluation",
              classification=tag,supported=n,missing=len(bad),support="|".join(members),affected="|".join(bad),
              admitted="|".join(s for s in members if s not in bad),no_raw_interval="|".join(no_raw),
              causes="|".join(s+"="+x.label(s,i) for s in bad),both_neighbors_usable="|".join(usable_neighbors))
    longest=Counter()
    for kind,a,b in episodes(x.tags,start,end):
        if kind in ("no_support","clear"):continue
        runs[kind]+=1
        longest[kind]=max(longest[kind],b-a)
        subset=[x.detect(i) for i in range(a,b)]
        affected=sorted({s for _,m,bad in subset for s in bad})
        tables["episodes"].add(group=x.group,scope=title,classification=kind,first_utc=x.utc(a),until_exclusive=x.utc(b),hours=b-a,
          min_supported=min(len(m) for _,m,bad in subset),max_supported=max(len(m) for _,m,bad in subset),
          asset_hours=sum(len(bad) for _,m,bad in subset),symbols="|".join(affected),
          hours_without_any_affected_raw_interval=sum(all(not x.raw[s][i] for s in bad)
               for i,(_,m,bad) in enumerate(subset,a)))
    check(sum(slot.values())==sum(source_counts.values())==7*(end-start),"slots")
    check(slot["internal"]==sum(causes.values())==sum(individual.values()),"internal coverage")
    check(sum(groups.values())==end-start,"hour coverage")
    for (support,missing),hours in sorted(histogram.items()):
        tables["frequency"].add(group=x.group,scope=title,support=support,missing=missing,hours=hours)
    result=dict(utc_hours=end-start,asset_hours=7*(end-start),valid=slot["valid"],file_unavailable=slot["file_unavailable"],
            boundary=slot["boundary"],internal=slot["internal"],hole_hours=details["hole_hours"],common=groups["common"],
            common_episodes=runs["common"],longest_common=longest["common"],common_no_intersection=groups["common"]-details["at_least_one_raw_common"],
            common_no_record=details["no_rows_or_intervals_common"],common_no_exact_open=details["no_exact_open_common"],
            common_some_intersection=details["at_least_one_raw_common"],common_min4=details["all_supported_missing_min4"],common_seven=details["all_seven_missing"],
            isolated=groups["isolated"],isolated_neighbor_hours=details["isolated_immediate_neighbors"],
            shared=groups["shared"],thin=groups["thin"],clear=groups["clear"],no_support=groups["no_support"])
    tables["distribution"].add(group=x.group,scope=title,**result)
    return dict(totals=result,asset_slots_by_reason=source_counts,inside_support_by_reason=causes,
                details=details,internal_by_symbol=individual,episodes=runs,longest_hours=longest)


def run(create):
    pin=verify()
    check(digest(HERE/"Clock-note.md")==NOTE,"clock clarification")
    now=stamp()
    check(read(HERE/"Design.json")["utc"]<read(HERE/"Code.json")["utc"]<now,"freeze order")
    if create:OUT.mkdir()
    check(OUT.is_dir() and OUT.resolve()==OUT,"review folder")
    tables={k:Table(k) for k in ("sources","symbols","rejected","hours","episodes","distribution","frequency",
                                "impact","blocked","blocked_by_hour","focus")}
    results={}
    for group in GROUPS:
        x=History(group,tables)
        coverage={title:sample(x,start,x.n,title,tables) for title,start in (("archive",0),("evaluation",x.first))}
        outcomes=assess(x,tables)
        results[group]=dict(files=x.files,asset_slots_by_source=x.checksums,raw_rows=x.record_totals,coverage=coverage,impact=outcomes)
        del x
    files={name:table.finish(create) for name,table in tables.items()}
    check(verify()==pin,"source pin")
    evidence=dict(scope="PIP-51 archived time and missingness only",data_replaced=False,returns_calculated=False,
                  clock_note=NOTE,code_seal=pin,groups=results,files=files)
    file=OUT/"Receipt.json"
    if create:
        with file.open("xb") as f:f.write(canon(dict(started=now,finished=stamp(),verified=evidence)))
    check(canon(read(file)["verified"])==canon(evidence),"receipt mismatch")
    print("PIP-51",digest(file))
    for group,r in results.items():
        print(group,r["coverage"]["archive"]["totals"],r["impact"]["summary"]["all_repetitions"])


if __name__=="__main__":
    check(sys.argv[1:] in (["run"],["verify"]),"run or verify")
    run(sys.argv[1]=="run")
