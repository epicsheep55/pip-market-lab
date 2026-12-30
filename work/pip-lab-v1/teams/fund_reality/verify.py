"""Run local regression and independent agreement checks. Standard library only."""
from pathlib import Path
import csv
from datetime import datetime, UTC
from decimal import Decimal as D
import hashlib
import json
import re
import runpy
import struct
import subprocess
import sys
import urllib.parse
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parent
def digest(path):return hashlib.sha256((ROOT/path).read_bytes()).hexdigest()
def read(path):return json.loads((ROOT/path).read_bytes())
def encoded(o):return (json.dumps(o,indent=2,ensure_ascii=False,sort_keys=True)+"\n").encode()
def checked(name,data,create):
    dest=ROOT/name
    if dest.exists():assert dest.read_bytes()==data,name
    else:
        assert create
        with dest.open('xb') as f:f.write(data)


def audit():
    names=["replay.py","timing.py","chart.py","independent/compare.py","independent/floor.py"]
    for file in names:
        path=ROOT/file
        p=subprocess.run([sys.executable,"-B","-I","-S",path.name],cwd=path.parent,
                         stdout=subprocess.PIPE,stderr=subprocess.STDOUT,check=False)
        assert p.returncode==0,(file,p.stdout.decode(errors='replace')[-1200:])
        print(file,"passed")
    r=read("Results.json")
    h=read("Timing.json")
    a=read("independent/Agreement.json")
    e=read("independent/Release.json")
    for file,sha in e["sha256"].items():assert digest("independent/"+file)==sha
    for file,sha in a["hashes"].items():assert digest(file)==sha
    assert digest("mandate/Evidence.md")==read("mandate/Receipt.json")["sha256"]
    assert sum(a["matching_fields"].values())-a["matching_fields"]["exact reproduction"]==e["checks_against_lead"]==9798
    assert not r["relative_pass"] and not any(r["household_pass"].values())
    with (ROOT/"Payments.csv").open(encoding="utf-8") as f:m=list(csv.DictReader(f))
    with (ROOT/"Years.csv").open(encoding="utf-8") as f:y=list(csv.DictReader(f))
    assert len(m)==a["monthly_ledger_rows"]==1200 and len(y)==a["annual_ledger_rows"]==300
    hit={}
    for fund in ("IJS","IJR"):
        u=r[fund]["bills"]["base_recorded"]
        assert u['rounding']['possible']==[u['by_year']]
        assert u['first_miss']=='2018-10' and sum(n>0 for n in u['by_year'])==6
        assert abs(u['gain']+u['earlier_wealth_used']-u['paid'])<.011
        assert u["floor_broken"] and not u["restored"] and len(u["lower_decembers"])==10
        assert u["march2020"]["total"]<u["lowest_december"]
        assert 0<h[fund]['ideal_all_high']['max_monthly_at_exhaustion']<2147
        assert h[fund]['base']['last10']['hit_years']==[2021]
        assert h[fund]['base']['last10']['losing_years']==[2018,2022]
        assert set(v['met'] for v in r[fund]['bills']['base_recorded_fx']['ils'])=={2}
        assert h[fund]['base']['no_floor']['bills']<44
        assert r[fund]["tiny"]["base"]['at_close_one_share_estimate']>8
        assert r[fund]["views"]["short_bills_range"]==[r[fund]["views"]["five_save_five_spend"]["bills"]]
        hit[fund]=u['bills']
        assert a["broader_precision"][fund]["counts"]==[hit[fund]]
        for variant,b in r[fund]['bills'].items():
            if 'recorded' not in variant:continue
            expenses=[q for q in m if q["fund"]==fund and q["case"]==variant]
            assert len(expenses)==120 and len({d['date'] for d in expenses})==120
            assert sum(int(x["funded"]) for x in expenses)==b['bills']
            for i in range(10):
                rows=expenses[i*12:(i+1)*12]
                n=b['by_year'][i]
                assert [int(x['funded']) for x in rows]==[1]*n+[0]*(12-n)
                assert float(rows[-1]['reserve_left'])==0
                for j,x in enumerate(rows):
                    assert x['date'].startswith(f"{i+2016}-{j+1:02}-")
                    assert float(x["reserve_left"])>=0
    assert hit=={'IJS':38,'IJR':39}
    model=runpy.run_path(ROOT/'replay.py')
    base=model['COST']['base']
    # No phantom fee below a sale, one extra fee above it, no thirteenth payment.
    for available,want in [(39999,0),(40000,0),(44000,0),(44000.99,0),(44001.01,1),(88000,11),(88001.01,12),(125000,12)]:
        amount=D(str(available))
        x=(amount+base.fixed)/(1-base.side)
        n,remain,cash=model["reserve"](x,base,D(4000))
        assert n==want and cash==want*4000
    assert model['replay']([D(1)]*15,[D(1)]*10,model['COST']['free'])[0]['bills']==0
    assert not model['valid_all'](D(520000),D(4000),[D(1)]*10,model['COST']['free'],False,True)
    assert model['valid_all'](D(520000),D(4000),[D(1)]*10,model['COST']['free'],False,False)
    svg=ET.parse(ROOT/"Bills.svg").getroot()
    assert sum(1 for x in svg.iter() if x.get("width")=="6.600")==240
    assert sum(1 for x in svg.iter() if x.get("width")=="6.600" and x.get("fill")=="#076c62")==77
    png=(ROOT/"Bills.png").read_bytes()
    assert png.startswith(b"\x89PNG\r\n\x1a\n") and struct.unpack(">II",png[16:24])==(1280,732)
    ext=set()
    links=0
    for file in ROOT.rglob("*.md"):
        for raw in re.findall(r'\]\(([^)]+)\)',file.read_text(encoding="utf-8-sig")):
            if raw.startswith("https://"):ext.add(raw);continue
            dest=(file.parent/urllib.parse.unquote(raw.split("#")[0])).resolve()
            assert dest.is_file() or dest in [ROOT/'Checks.json',ROOT/'Release.json'],(file,raw)
            links+=1
    return dict(python_series='3.12',offline=names,calendar_input_years=50,h1_monthly_returns=12,
        monthly_ledger_rows=len(m),annual_ledger_rows=len(y),independent_fields=e["checks_against_lead"],
        independent_reproductions=e["reproductions_of_independent_objects"],paid_bills=hit,verified_svg_marks=240,
        adverse_and_base_annual_gain_classifications=40,sale_gate_examples=8,zero_return_cases=3,
        favorable_boundary_schedules=4096,required_deposit_cent_tests=8,
        local_document_targets=links,unique_web_references_counted=len(ext),
        live_trades=0,actual_fills=0,actual_payments=0,
        result='Absolute and relative claims failed. Initial annual-input mismatch under extended overlapping checks for IJS retained.')


if __name__=="__main__":
    assert sys.version_info[:2]==(3,12) and __debug__ and sys.dont_write_bytecode
    publishing=sys.argv[1:]==["publish"]
    receipt=audit()
    checked("Checks.json",encoded(receipt),publishing)
    files=sorted(str(f.relative_to(ROOT)).replace(chr(92),"/") for f in ROOT.rglob("*") if f.is_file() and f!=ROOT/"Release.json")
    checks={f:digest(f) for f in files}
    if publishing:
        now=datetime.now(UTC).isoformat()
        checked("Release.json",encoded(dict(utc=now,python=sys.version.split()[0],flags="-B -I -S",
             study="PIP-306",sha256=checks,contributors=["fund_reality","fund_mandate","fund_countercheck"])),True)
    else:
        assert read("Release.json")["sha256"]==checks
    print("Verified",len(files),"file hashes and",receipt["local_document_targets"],"local links")
    print("Payment count",receipt["paid_bills"])
