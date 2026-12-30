"""Offline synthetic fixtures only. No observed names, quotes or issuer facts."""
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json

HERE=Path(__file__).resolve().parent
US=dict(country="US",venue="XNAS",symbol="SAMPLE",instrument_id="sec:cik:9999999999")
IL=dict(country="IL",venue="XTAE",symbol="SAMPLE",instrument_id="BBG000000001")
INDEX=dict(country="US",venue="ARCX",symbol="SPY",instrument_id="benchmark:SPY")
CLOSES=["2026-09-%02dT20:00:00Z"%d for d in (3,4,8,9,10,11)]
POINTS=("stock_net","benchmark_net","excess")
PULSE="25eacf66798ad85f5db722012cd1af975622bafc6b4d33a6fc60f839915fe193"
NEWS="5898ce17d7cc6182f4a4074c0b27c0ad85b4464c8182afe05dddd98874fa7f73"
PLAN="f5b8f909cc85813e83ed4535405a4c316ed9795cfc400956d6a725bfc0db49e2"


def event(**changes):
    body=dict(id="fixture-disclosure",issuer="Fictional Group",listings=[US.copy()],
              category="earnings",headline="Synthetic result",fact="Fictional quarterly observation",
              watch="Verify artificial endpoints",url="https://fixture.invalid/item",
              source="Synthetic issuer",published_date="2026-09-04",
              published_utc="2026-09-04T10:00:00Z",seen_utc="2026-09-04T10:01:00Z",
              related_date=None,supersedes=None)
    return dict(body,**changes)


def need(condition, name):
    if not condition:
        raise AssertionError(name)


def member(**changes):
    return dict(dict(US,verified_utc="2026-09-04T10:01:00Z",kind="common"),**changes)


def price(key,i,amount):
    return dict(key,close_utc=CLOSES[i],price_kind="close",currency="USD",price=amount)


def evidence():
    return [price(a,i,value) for a,marks in ((US,("1","7","100","105","91","500")),
            (INDEX,("20","24","50","51","52","20"))) for i,value in enumerate(marks)]


def dollars(n):
    ticks=round(abs(n)*100000000)
    return ("-" if n<0 and ticks else "")+f"{ticks//100000000}.{ticks%100000000:08d}"


def net(a,b):
    return 999*Fraction(1999,2001)*Fraction(b)/Fraction(a)-1001


def checked(row,k,s,p):
    need(row["status"]=="scored" and row["listing"]==US,("identity",row))
    need((row["entry"],row["exit"])==(CLOSES[k],CLOSES[k+1]),("endpoints",row))
    x,y=net(*s),net(*p)
    need([row[field] for field in POINTS]==list(map(dollars,(x,y,x-y))),("money",row))


def unpriced(row):
    return row["status"]!="scored" and all(row[field] is None for field in POINTS)


def challenge(api):
    digest,windows=api["digest"],api["windows"]
    standard=([event()],[member()],CLOSES)
    pins=tuple(map(digest,standard))
    cases={}
    def run(label,ev=None,mem=None,ss=None,quotes=None,cut=None,expect="held",original=False):
        args=deepcopy((standard[0] if ev is None else ev,standard[1] if mem is None else mem,
                       CLOSES if ss is None else ss,evidence() if quotes is None else quotes,
                       CLOSES[-1] if cut is None else cut))
        bind=pins if original else tuple(map(digest,args[:3]))
        try:
            out=windows(*args,*bind)
        except ValueError:
            need(expect in ("reject","malformed"),label)
            cases[label]="invalid"
            return
        rows=out["rows"]
        need(expect!="reject",label)
        if expect in ("held","malformed"):
            need(len(rows)==1 and unpriced(rows[0]),(label,rows))
        if expect=="pass":
            need(len(rows)==1 and rows[0]["status"]=="scored",(label,rows))
        cases[label]=[r["status"] for r in rows]
        return rows

    positive=run("membership_at_seen",expect="pass")[0]
    checked(positive,2,("100","105"),("50","51"))
    for name,custom in (
        ("seen_on_close",dict(seen_utc=CLOSES[1])),
        ("known_same_second",dict(published_utc=event()["seen_utc"])),
        ("later_seen",dict(seen_utc="2026-09-08T00:00:00Z")),
        ("late_day",dict(seen_utc="2026-09-08T23:59:59Z")),
        ("holiday",dict(seen_utc="2026-09-07T23:59:59Z")),
        ("reporting_period",dict(related_date="2026-06-30")),
        ("upcoming_action",dict(related_date="2026-09-11"))):
        r=run(name,[event(**custom)],expect="pass")[0]
        if name in ("later_seen","late_day"):
            checked(r,3,("105","91"),("51","52"))
        else:
            checked(r,2,("100","105"),("50","51"))

    for key,changes in (
            ("absent_publication",{"published_utc":None}),
            ("after_observation",{"published_utc":"2026-09-04T10:01:01Z"}),
            ("no_utc_zone",{"seen_utc":"2026-09-04T10:01:00"}),
            ("offset",{"published_utc":"2026-09-04T10:00:00+00:00"}),
            ("fractional_time",{"seen_utc":"2026-09-04T10:01:00.000Z"}),
            ("not_seen",{"seen_utc":None}),
            ("late_observation",{"seen_utc":"2026-09-11T20:00:01Z"}),
            ("url_scheme",{"url":"http://fixture.invalid/item"})):
        run(key,[event(**changes)],expect="malformed")
    known=[r for r in evidence() if r["close_utc"]<=CLOSES[3]]
    checked(run("cutoff_exact",quotes=known,cut=CLOSES[3],expect="pass")[0],2,
            ("100","105"),("50","51"))
    run("cutoff_short",quotes=[r for r in known if r["close_utc"]!=CLOSES[3]],
        cut="2026-09-09T19:59:59Z")
    run("future_value",quotes=known,cut="2026-09-09T19:59:59Z",expect="malformed")
    run("no_calendar_anchor",ss=CLOSES[2:],quotes=[r for r in evidence() if r["close_utc"]>=CLOSES[2]])
    run("no_exit",ss=CLOSES[:3],quotes=[r for r in known if r["close_utc"]<CLOSES[3]])
    run("late_membership",mem=[member(verified_utc="2026-09-04T10:01:01Z")])
    run("unconfirmed",mem=[])
    run("fund",mem=[member(kind="fund")],expect="malformed")
    run("macro",[event(category="macro",listings=[])])
    run("foreign",[event(listings=[IL])])
    for kind in ("halt","filing"):
        run("excluded_"+kind,[event(category=kind)])
    dual=run("dual",[event(listings=[US,IL])],expect="dual")
    need(len(dual)==2 and sum(unpriced(x) for x in dual)==1,"dual")
    checked(next(r for r in dual if r["listing"]==US),2,("100","105"),("50","51"))
    need(unpriced(next(r for r in dual if r["listing"]==IL)),"foreign counterpart")

    for asset,offset in ((US,0),(INDEX,6)):
        for i in (2,3):
            missing=evidence()
            missing.pop(offset+i)
            run(f"absent_{asset['symbol']}_{i}",quotes=missing)
            wrong=evidence()
            wrong[offset+i]["instrument_id"]="sec:cik:9999999998"
            run(f"other_instrument_{asset['symbol']}_{i}",quotes=wrong,expect="malformed")
    for field,other in (("currency","ILS"),("price_kind","holding"),("price","0"),
                        ("price",True),("price","1e2"),("venue","XNYS"),("symbol","SAMPLE.B")):
        changed=evidence()
        changed[2][field]=other
        run("changed_"+field+"_"+str(other),quotes=changed,expect="malformed")
    duplicated=evidence()+[price(US,2,"300")]
    run("conflicting_bar",quotes=duplicated,expect="malformed")
    run("conflicting_bar_reversed",quotes=duplicated[::-1],expect="malformed")
    require_id=event(seen_utc="2026-09-08T10:00:00Z")
    run("same_id",[event(),require_id],expect="reject")
    run("same_url",[event(),event(id="alternate",issuer="Different Group")],expect="reject")
    run("enrollment_change",[require_id],original=True,expect="reject")
    run("member_change",mem=[member(venue="XNYS")],original=True,expect="reject")
    run("calendar_change",ss=CLOSES[:2]+CLOSES[3:],
        quotes=[b for b in evidence() if b["close_utc"]!=CLOSES[2]],original=True,expect="reject")
    early=event(published_date="2026-09-08",published_utc="2026-09-07T10:00:00Z",
                seen_utc="2026-09-07T11:00:00Z")
    checked(run("native_plus_fourteen",[early],expect="pass")[0],3,("105","91"),("51","52"))
    run("native_too_far",[dict(early,published_utc="2026-09-07T09:59:59Z")],expect="malformed")
    behind=event(published_date="2026-09-03",published_utc="2026-09-04T11:59:59Z",
                 seen_utc="2026-09-04T12:10:00Z")
    checked(run("native_minus_twelve",[behind],expect="pass")[0],2,("100","105"),("50","51"))
    run("native_previous_day_invalid",[dict(behind,published_utc="2026-09-04T12:00:00Z")],
        expect="malformed")
    run("nontext_publication",[event(published_utc=123)],expect="malformed")
    run("nontext_seen",[event(seen_utc=True)],expect="malformed")
    need(run("identical_copy",[event(),event()],expect="pass")==[positive],"duplicate")
    correction=event(id="fixture-correction",url="https://fixture.invalid/correction",
                     supersedes=event()["id"],published_utc="2026-09-04T10:01:01Z",
                     seen_utc="2026-09-04T10:02:00Z")
    amended=run("correction",[correction,event()],expect="mixed")
    need(len(amended)==2 and positive in amended and sum(map(unpriced,amended))==1,"correction")
    for k,unit in ((2,"stock"),(8,"benchmark")):
        cheap=evidence()
        cheap[k+1]["price"]=cheap[k]["price"]
        r=run("flat_"+unit,quotes=cheap,expect="pass")[0]
        need(r[unit+"_net"]==dollars(net("1","1")),"flat cost")
    for gap,stamp in ((7,"2026-09-01T20:00:00Z"),(8,"2026-08-31T20:00:00Z")):
        result=run("anchor_gap_"+str(gap),ss=[stamp]+CLOSES[2:],
                   quotes=[x for x in evidence() if x["close_utc"]>=CLOSES[2]],
                   expect="pass" if gap==7 else "held")
        if gap==7:
            checked(result[0],2,("100","105"),("50","51"))
    for gap in (7,8):
        exit_stamp=f"2026-09-{8+gap:02}T20:00:00Z"
        ex_prices=[dict(x,close_utc=exit_stamp) if x["close_utc"]==CLOSES[3] else x for x in known]
        result=run("exit_gap_"+str(gap),ss=CLOSES[:3]+[exit_stamp],quotes=ex_prices,cut=exit_stamp,
                   expect="pass" if gap==7 else "held")
        if gap==7:
            need(result[0]["exit"]==exit_stamp,"right boundary")
    run("removed_enrollment",ev=[],original=True,expect="reject")
    run("repeated_session",ss=CLOSES[:2]+CLOSES[1:],expect="reject")
    run("session_order",ss=CLOSES[::-1],expect="reject")
    return dict(synthetic=True,orders=0,reference=positive,cases=cases,count=len(cases))


def additional(api,initial=False):
    windows,digest=api["windows"],api["digest"]
    members=[member()]
    result={}
    scenarios=[
        ("missing-seen",[event(),event(id="another",seen_utc=None)]),
        ("late-copy",[event(),event(id="another",seen_utc="2026-09-08T00:00:00Z")]),
        ("correction",[event(),event(id="another",supersedes=event()["id"])]),
        ("int-seen",[event(),event(id="another",seen_utc=123,url="https://fixture.invalid/other")])]
    def call(docs,m=members,quotes=None,receipt=None):
        pinned=receipt if receipt is not None else (docs,m,CLOSES)
        r=windows(docs,m,CLOSES,evidence() if quotes is None else quotes,CLOSES[-1],
                  *map(digest,pinned))
        summary=r["summary"]
        need(r["research_only"] is True and type(r["orders"]) is int and r["orders"]==0,"scope")
        need(summary["rows"]==len(r["rows"])==summary["scored"]+summary["unmeasured"],"row totals")
        need(summary["scored"]==sum(t["status"]=="scored" for t in r["rows"]),"scored totals")
        return r["rows"]
    for label,docs in scenarios:
        try:
            rows=call(docs)
            result[label]=[[r["id"],r["status"]] for r in rows]
            if not initial:
                need(label!="int-seen" and len(rows)==2 and sum(map(unpriced,rows))==1,label)
                checked(next(t for t in rows if t["id"]==event()["id"]),2,("100","105"),("50","51"))
                need(rows==call(docs[::-1]),(label,"input order"))
        except (TypeError,ValueError) as err:
            need(label=="int-seen" and (initial or type(err) is ValueError),label)
            result[label]=type(err).__name__
    if initial:
        return result
    dual=[event(listings=[US,IL])]
    pinned=(dual,members,CLOSES)
    for label,docs,m in (
            ("removed_us",[event(listings=[IL])],members),
            ("removed_il",[event(listings=[US])],members),
            ("removed_member",dual,[])):
        try:
            call(docs,m,receipt=pinned)
        except ValueError:
            result[label]="rejected"
        else:
            raise AssertionError(label)
    for i in (2,3):
        quotes=evidence()
        quotes.pop(i)
        quotes.extend([price(IL,i,"800"),price(dict(US,venue="XNYS"),i,"800")])
        rows=call(dual,quotes=quotes,receipt=pinned)
        need(len(rows)==2 and all(map(unpriced,rows)),("gap",i))
        us=next(t for t in rows if t["listing"]==US)
        need((us["entry"],us["exit"])==(CLOSES[2],CLOSES[3]),"shifted after deletion")
        result["missing_"+str(i)]=us["status"]
    for category in ("filing","halt"):
        # Three invented, independently identified records on one bulletin page.
        # Their common source URL cannot absorb the ordinary announcement.
        rows=[event(id=f"bulletin-{k}",category=category,issuer=f"Fiction {k}",
                    listings=[dict(US,symbol=f"SA{k}",instrument_id=f"sec:cik:999999999{k}")])
              for k in (1,2,3)]
        data=rows+[event()]
        found=call(data)
        need(found==call(data[::-1]),"shared URL ordering")
        need({x["id"] for x in found}=={x["id"] for x in data} and len(found)==4,"bulletin loss")
        special=[r for r in found if r["id"].startswith("bulletin-")]
        need(all(unpriced(r) and r["status"]=="outside_issuer_scope" for r in special),
             "excluded category merged")
        active=next(r for r in found if r["id"]==event()["id"])
        checked(active,2,("100","105"),("50","51"))
        result["shared_"+category]={"distinct_held":len(special),"primary_scored":1}
    return result


def check():
    for path,pin in ((HERE.parents[2]/"Contract.md",PULSE),(HERE.parents[3]/"news33/Contract.md",NEWS),
                     (HERE.parent/"Plan.md",PLAN)):
        need(sha256(path.read_bytes()).hexdigest()==pin,"changed "+path.name)
    initial=HERE/"first/reaction.py"
    need(sha256(initial.read_bytes()).hexdigest()=="1f00060ac3705cde4ad9a19ff3841e0b431080dff016a8fe204a19861718abc9","first")
    old=run_path(str(initial))
    old_output=dict(plan=PLAN,program=sha256(initial.read_bytes()).hexdigest(),
                    results=challenge(old),followup=additional(old,initial=True))
    need(old_output==json.loads((HERE/"first/Check.json").read_bytes()),"first evidence")
    src=HERE.parent/"reaction.py"
    need(sha256(src.read_bytes()).hexdigest()=="600577c71ef9050f2b6278dd018dfb07d52cd64c71b74e381f91cd4fd719b6c2","program")
    module=run_path(str(src))
    return dict(plan=PLAN,program=sha256(src.read_bytes()).hexdigest(),
                results=challenge(module),followup=additional(module))


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True,indent=2))
