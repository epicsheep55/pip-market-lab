"""PIP-469. Read only the isolated copies and test receipts. No browser or installed app."""
from pathlib import Path
from hashlib import sha256
from runpy import run_path
import json
import re
import sys

HERE=Path(__file__).resolve().parent
BASELINE='2c3a426b25c60bef87ed2ea158f7db88dfb07119bd2919e1e63471c81395cc67'
CANDIDATE='1c69a2ec35495daf25c3835401976fdb05fc770be81417dcb9b35efc2ef57391'


def need(test,message):
    if not test:
        raise ValueError(message)


def read(name):
    path=HERE/name
    need(path.resolve().is_relative_to(HERE) and path.is_file() and not path.is_symlink(),name)
    need(0<path.stat().st_size<250_000,"File size "+name)
    return path.read_bytes()


def load(name):
    return json.loads(read(name))


def digest(name):
    return sha256(read(name)).hexdigest()


def check():
    need(sys.version_info[:2]==(3,12),"Use Python 3.12")
    owners=load("Owners.json")
    need([(o["id"],o["file"]) for o in owners]==[
        ("visual","stage/dashboard/web/app.js"),("precision","precision/check.cjs"),
        ("critic","critic/integration.cjs")],"Contributor list changed")
    need(len({o["task"] for o in owners})==3, "Task overlap")
    stage=load("Stage.json")
    app=owners[0]["file"]
    need(stage["file"]=="dashboard/web/app.js" and stage["staged_sha256"]==digest(app)==CANDIDATE,"Candidate")
    need(stage["original_sha256"]==BASELINE and stage["patch_sha256"]==digest("app.diff"),"Identity")
    need(stage["helper_sha256"]==digest("quote.js"),"Helper")
    package=run_path(str(HERE/"stage.py"))
    proposed,helper=read(app).decode(),read("quote.js").decode()
    baseline=package["project"](proposed,helper,True)
    need(sha256(baseline.encode()).hexdigest()==BASELINE,"Cannot restore approved source")
    need(package["patch"](baseline,proposed).encode()==read("app.diff"),"Patch mismatch")
    need(package["project"](baseline,helper)==proposed and proposed.count(helper.strip())==1,"Patch replay")
    for name in ("entryStatus","entryHold","walletMode","workerStatus","refresh"):
        pattern=rf"function {name}\([^)]*\)\{{.*?\n\}}"
        need(re.search(pattern,baseline,re.S)[0]==re.search(pattern,proposed,re.S)[0],name)
    need(load("critic/FirstFailure.json")["sha256"]==digest("initial/quote.js"),"Initial failures")
    need(len(load("critic/Attacks.json"))==43 and len(load("critic/Adversarial.json"))==28,"Stress cases")
    need(len(load("critic/SecondFailure.json")["quote_checks"])==2,"Impact failures")
    need(load("initial/Stage.json")["helper_sha256"]==digest("initial/prelayout.js"),"Original layout")
    need(load("initial/Stage.json")["patch_sha256"]==digest("initial/app.diff"),"Original patch")
    browser=load("Browser.json")
    need(browser["offline"] and browser["external_requests"]==0 and browser["staged_sha256"]==CANDIDATE,"Browser identity")
    need(browser["widths"]==[320,375,390,768,1280] and browser["states"]==235,"Layout coverage")
    chat=browser["deferral_text"]
    need(len(chat)==3 and "chart" in chat[0] and "three" not in chat[0] and "three" in chat[1] and "three" not in chat[2],"Deferred reason")
    result=browser["rendered"]
    normal=load("precision/Fixtures.json")
    variants=load("precision/Variants.json")
    ids={f["id"] for f in normal+variants}
    public=load("precision/Projection.json")
    public_ids={"public_"+c["id"] for c in public}
    filter_ids={"filter_"+k for k in ("source","roster","legacy_roles","risk_unverified")}
    boundary_ids={"boundary_"+k for k in ("before","at","after")}
    need(len(ids)==23 and len(public_ids)==17 and len(result)==47 and
         set(result)==ids|public_ids|filter_ids|boundary_ids,"Browser fixtures")
    for k in filter_ids:
        need(result[k]["label"]=="Unverified" and "still ahead" not in result[k]["note"],k)
    need("still ahead" in result["boundary_before"]["note"] and
         "Latest pair expires now" in result["boundary_at"]["note"] and
         result["boundary_after"]["label"]=="Expired","Strict deadline")
    for case in public:
        key="public_"+case["id"]
        status=case["status"]
        m=status["quote_monitor"]
        card=result[key]
        n=len(case["rows"])
        need(card["coverage"]==(f"{m['complete']}/{n}" if n else "—"),key)
        need(m["at"]==status["at"] and m["cycle"]==status["cycle"],key)
        need(m["complete"]+m["failed"]==m["requested"]==n-m["skipped"],key)
        need(all(not {"quote_at","exit_quote_at"}&r.keys() for r in case["rows"]),key)
        if n:
            need(f"{m['requested']} of {n} candidate" in card["note"],key)
        if not case["current"] or status["risk_outage"]:
            need("still ahead" not in card["note"],key)
        if m["complete"] and case["now"]>m["fresh_until"]:
            need("All recorded pairs expired." in card["note"],key)
        need(card["detail"]==status["sources"].get("RugCheck detail",""),key)
    need(result["public_risk_single"]["detail"]=="1 connection timeout" and
         result["public_risk_triple"]["detail"]=="3 connection timeouts","Timeout rendering")
    need(not result["public_wrong_singular"]["detail"] and not result["public_wrong_plural"]["detail"],"Malformed timeout")
    for view in result.values():
        txt=view["note"]
        need("Quote checks do not authorize a trade." in txt and "ready to trade" not in txt.lower(),"Trading credit")
        need("USD marks are reference prices only." in txt or view["label"]=="No reviews","Mark separation")
    for case in normal:
        key=case["id"]
        card=result[key]
        message=card["note"]
        if case["status"].get("risk_outage"):
            need("Entries blocked." in message and "still ahead" not in message,key)
        if "counts_known" in case["expect"]:
            m=case["status"]["quote_monitor"]
            total=len(case["rows"])
            need(m["at"]==case["status"]["at"] and m["cycle"]==case["status"]["cycle"],key)
            need(m["complete"]+m["failed"]==m["requested"]==total-m["skipped"],key)
            need(card["coverage"]==(f"{m['complete']}/{total}" if total else "—"),key)
            if total:
                need(f"{m['requested']} of {total} candidate" in message,key)
            for k in ("failed","skipped"):
                if m[k]:
                    need(f"{m[k]} {k}" in message,key)
        if "quote_live" in case["avoid"]:
            need("still ahead" not in message,key)
        if "quote_live" in case["expect"]:
            need("Latest pair expiry still ahead." in message,key)
        if "inconsistent" in case["expect"]:
            need("do not match" in message and card["label"]=="Unverified",key)
    for key in ("operator_0226_legacy","operator_0226_counts"):
        view=result[key]
        need(view["coverage"]=="0/3" and view["label"]=="Skipped",key)
        need("3 skipped after a safety check failed" in view["note"] and
             "Wait for fresh RugCheck reports." in view["note"],key)
    need(result["operator_0226_legacy"]["detail"]=="" and
         result["operator_0226_counts"]["detail"]=="3 connection timeouts","Invented risk detail")
    need("Buy route refused" in result["buy_refused"]["note"] and
         "Sell route refused" in result["sell_refused"]["note"],"Route side")
    need(result["current_scan_expired_pair"]["label"]=="Expired" and
         result["stale_batch"]["label"]=="Earlier scan","Quote versus scan expiry")
    for key in ("pair_over_cap","preview_buy_impact","preview_sell_impact"):
        need(result[key]["label"]=="Risk flag" and "impact over 1%" in result[key]["note"],key)
    for key in ("expired_market_evidence","expired_round_trip"):
        need("expired or missing" in result[key]["note"],key)
    for image in ("Phone.png","Checks.png"):
        img=read(image)
        need(img.startswith(b"\x89PNG\r\n\x1a\n") and int.from_bytes(img[20:24],"big") <
             int.from_bytes(read("initial/"+image)[20:24],"big")-150,"Voter row height")
    for md in ("Review.md","Handoffs.md"):
        for link in re.findall(r"\]\(([^)]+)\)",read(md).decode()):
            need((HERE/link).is_file(),link)
    return {"task":"PIP-469","contributors":3,"staged_sha256":CANDIDATE,
            "candidate_only":True,"fresh_sales":0,"trading_approval":False,"browser_states":235,
            "producer_samples":17,"deadline_checks":3,"filtered_mismatches":4,
            "proof":{name:digest(name) for name in [
                "Stage.json","stage.py","verify.py","Owners.json","Review.md","Handoffs.md",
                "Browser.json","browser.py","Phone.png","Checks.png","quote.js","app.diff",
                "precision/Audit.md","precision/check.cjs","precision/FirstFailure.md","precision/Producer.md",
                "precision/producer.py","precision/Projection.json","precision/timeout.cjs","precision/projected.cjs",
                "precision/labels.py","precision/Labels.md","precision/ShortCopy.md",
                "critic/Producer.md","critic/Panel.md","critic/producer.py","critic/Final.md",
                "precision/Fixtures.json","precision/Variants.json","critic/Challenge.md",
                "critic/FirstFailure.json","critic/SecondFailure.json","critic/Attacks.json",
                "critic/Adversarial.json","critic/check.cjs","critic/integration.cjs",
                "initial/quote.js","initial/second.js","initial/prelayout.js","initial/Stage.json",
                "initial/Browser.json","initial/Phone.png","initial/Checks.png"]}}


if __name__=="__main__":
    need(load("Result.json")==check(),"Proof mismatch")
    print("PIP-469 verified. Proposed UI only. 47 states at 5 widths. No new sale or approval.")
