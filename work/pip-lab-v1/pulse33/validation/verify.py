"""Read-only proof of the first receipt. Optional later slots have their own offline replay."""
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent


def module(relative):
    return runpy.run_path(str(HERE/relative))


def summary():
    state = module("prospective/once.py")
    request, raw, rows = state["evidence"]("first")
    previous = HERE.parents[1]/"world33"/"execution"/"first"
    source = json.loads((HERE/"first"/"source.json").read_bytes())
    old = json.loads((previous/"source.json").read_bytes())
    earlier = [json.loads(line) for line in (previous/"rows.jsonl").read_bytes().splitlines()]
    assert request["http_status"]==200 and request["bytes"]==len(raw)
    assert source["hashes"]==old["hashes"] and earlier==rows and old["asof"]==source["asof"]
    assert state["PAIR"](earlier,rows)["reasons"]=={"session_mismatch":1}
    gap = datetime.fromisoformat(request["retrieved_utc"])-datetime.fromisoformat(old["retrieved_utc"])
    return dict(source="twse",venue="XTAI",country="TW",status=source["status"],
                asof=source["asof"],requested_utc=request["requested_utc"],
                retrieved_utc=request["retrieved_utc"],server_utc=request["server_utc"],
                elapsed_ms=request["elapsed_ms"],content_sha256=sha256(raw).hexdigest(),
                row_count=len(rows),counts=source["counts"],age_calendar_days_taipei=source["age_calendar_days_taipei"],
                former_retrieval_utc=old["retrieved_utc"],recorded_delta_us=gap//timedelta(microseconds=1),
                publication_utc=None,publication_delay_s=None,identical_to_previous=True,
                distinct_price_dates=1,additional_sessions=0,verified_pairs=0,returns=[],
                realtime=False,orders=0,research_only=True,terms=source["terms"])


def replay_faults(state, fixtures):
    """Validate late-slot reliance on earlier files, entirely with in-memory invented source rows."""
    ns = state["replay"].__globals__
    fake_csv, ticket = fixtures["fake_csv"], fixtures["ticket"]
    files = {}

    class FakePath:
        def __init__(self,key=""):
            self.key = key
        def __truediv__(self,name):
            return FakePath(self.key+"/"+name if self.key else name)
        def is_file(self):
            return self.key in files

    def save(slot, raw, time):
        req=ticket(raw,time,time+timedelta(seconds=2))
        records, source=ns["V"]["describe"](req,raw)
        files[slot+"/request.json"]=ns["SERIAL"](req)
        files[slot+"/source.json"]=ns["SERIAL"](source)
        files[slot+"/bulk.bin"]=raw
        files[slot+"/rows.jsonl"]=ns["V"]["encode"](records)
        if slot!="first":
            files[slot+"/Result.json"]=ns["SERIAL"](ns["report"](slot))

    def rejected():
        try:
            ns["replay"]("late")
        except (ValueError,KeyError,OSError):
            return
        raise AssertionError("Missing prerequisite was accepted")

    with patch.dict(ns,{"content":files.__getitem__, "ROOT":FakePath()}):
        save("first",fake_csv("1151230"),datetime(2026,12,30,16,55,4,tzinfo=UTC))
        save("early",fake_csv("1151230"),datetime(2026,12,31,8,3,tzinfo=UTC))
        save("late",fake_csv(),datetime(2026,12,31,15,40,tzinfo=UTC))
        assert ns["replay"]("early")["status"]=="prior_day_only"
        late=ns["replay"]("late")
        assert late["status"]=="target_day" and late["pairing"]["candidates"]==["7001"]
        assert not late["pairing"]["returns"] and not late["pairing"]["verified_pairs"]
        damaged=0
        for slot in ("early","late"):
            for name in ("request.json","source.json","bulk.bin","rows.jsonl","Result.json"):
                key=slot+"/"+name
                saved=files.pop(key)
                rejected()
                files[key]=b"{}"
                rejected()
                files[key]=saved
                damaged+=2
        save("early",fake_csv(),datetime(2026,12,31,8,3,tzinfo=UTC))
        rejected()
    return damaged+1


def verify():
    state=module("prospective/once.py")
    assert sha256((HERE/"prospective"/"once.py").read_bytes()).hexdigest()==(
        "7376801f2ed8a9c35bb4f99da9fdd2b6f0dead0f37bf6864fee3c038c9ce7dd9")
    for name in state["PINS"]:
        state["content"](name)
    observed=summary()
    assert state["SERIAL"](observed)==(HERE/"Result.json").read_bytes()
    analyst=module("overlap/verify.py")["check"]()
    checker=module("critic/verify.py")["verify"]()
    assert analyst["receipt_delta_us"]==observed["recorded_delta_us"]
    assert checker["receipt"]["additional_sessions"]==observed["additional_sessions"]==0
    one=module("overlap/next.py")["check_pair"](state["PAIR"])
    two=module("critic/pair.py")["check_pair"](state["PAIR"])
    slots=module("critic/slots.py")["check_slots"](state["allowed"])
    assert not slots["failures"]
    fixtures=module("overlap/recheck.py")
    receipts=fixtures["check_receipt"](state["assessment"])
    evidence_checks=replay_faults(state,fixtures)
    return dict(research_only=True,orders=0,asof=observed["asof"],rows=observed["row_count"],
                supported=observed["counts"]["supported_closes"],new_sessions=0,
                projection_checks=checker["cases"],pair_checks=[one["synthetic_cases"],two["cases"]],
                clock_checks=slots["cases"],receipt_checks=receipts["synthetic_cases"],
                replay_faults=evidence_checks)


def offline(event,args):
    if event.startswith(("socket.","subprocess.","http.client.","urllib.","os.exec","os.spawn")):
        raise RuntimeError("No external operations")
    if event in {"os.system","os.rename","os.remove","os.truncate","os.mkdir","os.rmdir","os.link","os.symlink"}:
        raise RuntimeError("No file changes")
    if event=="open":
        _,mode,flags=args
        if (mode and set(mode).intersection("wax+")) or flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):
            raise RuntimeError("No file writes")


if __name__=="__main__":
    if not (sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and __debug__):
        raise SystemExit("Use Python 3.12 -B -I -S")
    sys.addaudithook(offline)
    print(json.dumps(verify(),sort_keys=True,allow_nan=False))
