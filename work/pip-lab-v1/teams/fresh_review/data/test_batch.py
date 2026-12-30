"""Synthetic batch generation, tamper controls and reproducible test receipt."""
from collections import Counter
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import check as a
import test_data as f


def js(obj):
    return (json.dumps(obj,separators=(",",":"))+"\n").encode("ascii")


class Simulated:
    """Build a complete 168-record acquisition history with in-memory ZIPs."""
    def __init__(self):
        self.base=a.HERE/"synthetic"/"fresh2"
        files=self.files={}
        previous=[]
        rows=[]
        requests=0
        for k,(ym,sym) in enumerate((ym,s) for ym in a.MONTHS for s in a.SYMBOLS):
            name=a.filename(sym,ym)
            current=self.base/"archive"/name
            original=self.base.parent/"fresh"/("diagnosis" if k==9 else "archive")/name
            rec=dict(symbol=sym,month=ym,start_ns=10+2*k,end_ns=11+2*k)
            if k in (2,9,16):
                t={2:0,9:744,16:744+672}[k]
                hours=672 if k==9 else 744
                archive,ck=f.fixture([f.row(t),f.row(t+1)],ym)
                files[current]=archive
                files[current.with_suffix(".zip.CHECKSUM")]=ck
                if k<10:
                    files[original]=archive
                    files[original.with_suffix(".zip.CHECKSUM")]=ck
                if k==9:
                    self.diag=a.digest(archive)
                    rec=dict(symbol=sym,month=ym,source="diagnostic clock check")
                rec.update(status="verified",meta=dict(sha256=a.digest(archive),hours=hours,supplied=2,kept=2,
                           missing=hours-2,unaligned=0,partial=0,overlap=0,inactive=0,inconsistent=0))
            else:
                rec.update(status="unavailable",http=404,file="checksum" if k%2 else "archive")
            if k<9:
                before=js(rec)
                files[original.with_suffix(".zip.meta")]=before
                rec["original_meta_hash"]=a.digest(before)
                previous.append([name+".meta",a.digest(before)])
            if k>=10:requests+=1 if rec.get("file")=="checksum" else 2
            files[current.with_suffix(".zip.meta")]=js(rec)
            rows.append(rec)
        self.manifest=dict(pin=a.PIN,start=30,end=350,files=rows,requests=requests)
        self.reuse=dict(pin=a.PIN,previous=previous,diagnostic=self.diag)

    def read(self,path,cap):
        payload=self.files[path]
        if not 0<len(payload)<=cap:raise ValueError("unexpected synthetic payload")
        return payload

    def review(self,clock_only=False):
        with patch.object(a,"DIAGNOSTIC",self.diag):
            return a.inventory(self.manifest,self.base,{"utc_ns":29},self.reuse,read=self.read,clock_only=clock_only)

    def update(self,i,**fields):
        r=self.manifest["files"][i]
        r.update(fields)
        name=a.filename(r["symbol"],r["month"])
        self.files[self.base/"archive"/(name+".meta")]=js(r)


class Batch(unittest.TestCase):
    def test_clock_only_does_not_consult_prices(self):
        with patch.object(a,"parse_record",side_effect=AssertionError("data beyond time")):
            feed,log,skipped=Simulated().review(clock_only=True)
            self.assertTrue(all("kept" not in r and "inactive" not in r for r in log))
            self.assertFalse(any(feed.price))
            with TemporaryDirectory(dir=a.HERE) as folder:
                result=a.publish_clock(Path(folder),{},feed,log,skipped)
                self.assertEqual((result["full_clock_hours"],result["hours_without_full_clock"]),(6,122634))
                self.assertFalse(result["prices_checked"] or result["activity_checked"])
            rows=[f.row(f.FIRST,step=1),f.row(f.FIRST+1),f.row(f.FIRST+2,f1="NEVER_PARSE_A_PRICE")]
            flags,bars,meta,_=a.inspect_archive(f.SYM,"2018-02",*f.fixture(rows),clock_only=True)
            self.assertEqual((flags[:3],bars,meta["overlap"]),(b"MOV",None,2))

    def test_coverage_thresholds(self):
        feed=f.populated()
        # Set four histories for exactly 84 of the first 120 observations in April.
        # One fewer leaves the month below threshold while the overall still passes.
        for number,expected in ((84,True),(83,False)):
            start=a.offset("2018-04")
            def qualifies(sym,i):
                return sym in a.SYMBOLS[:3] or sym==a.SYMBOLS[3] and not start+6*number<=i<start+720
            with patch.object(feed,"eligible",side_effect=qualifies):
                report,_=a.coverage(feed,{})
            self.assertEqual(report["months"]["2018-04"],[number,120])
            self.assertEqual(report["eligible"],22+int(expected))
            self.assertTrue(report["coverage_pass"])

    def test_full_synthetic_manifest_and_reports(self):
        batch=Simulated()
        feed,log,skipped=batch.review()
        self.assertEqual(len(log),168)
        self.assertEqual(Counter(r["availability"] for r in log),{"archive_404":82,"checksum_404":83,"available":3})
        self.assertEqual(Counter(r["origin"] for r in log),{"new":158,"diagnostic":1,"original":9})
        self.assertEqual(sum(r["kept"] for r in log),6)
        self.assertFalse(skipped)
        self.assertEqual(feed.price.count(f.BARE),6)
        history=b"".join(js([i,None,[None]*7,[False]*7]) for i in a.DECISIONS)
        signed=a.digest(js(batch.manifest))
        months={month:[0,(end-start)//6] for month,start,end in zip(a.MONTHS[1:],a.BOUNDARIES[1:],a.BOUNDARIES[2:])}
        proof=dict(pin=a.PIN,archive=signed,binary=a.digest(feed.price),features=a.digest(history),
                   rows={s:6 if s==f.SYM else 0 for s in a.SYMBOLS},dates=2796,full=0,eligible=0,months=months,
                   complete_history={},index_days=0,coverage_pass=False)
        report,schedule=a.confirm_prepared(feed,{},signed,proof,feed.price,history)
        with TemporaryDirectory(dir=a.HERE) as folder:
            folder=Path(folder)
            anchors={"synthetic":True}
            result=a.publish(folder,anchors,feed,log,skipped,report,schedule,{})
            self.assertEqual(result["mood"]["required_prior_dates"],699)
            self.assertEqual(result["mood"]["missing_review_times"],2796)
            self.assertFalse(result["coverage"]["coverage_pass"])
            self.assertFalse(result["returns_reviewed"])
            self.assertEqual(len(result["outputs"]),7)
            for name,h in result["outputs"].items():self.assertEqual(a.digest((folder/name).read_bytes()),h)
            with (folder/"unavailable.csv").open(encoding="ascii") as fobj:
                self.assertEqual(sum(int(r["hours"]) for r in csv.DictReader(fobj)),122640-6)
        for edit,prices,features in (({"eligible":1},feed.price,history),({"archive":"other"},feed.price,history),
                                    ({},feed.price[:-1],history),({},feed.price,history[:-1])):
            with self.assertRaises(ValueError):
                a.confirm_prepared(feed,{},signed,{**proof,**edit},prices,features)

    def test_receipt_tampering(self):
        for target,key,value in (("manifest","start",28),("manifest","pin","changed"),("manifest","end",100),
                                  ("manifest","requests",0),("reuse","previous",[]),("reuse","diagnostic","wrong")):
            batch=Simulated()
            getattr(batch,target)[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):batch.review()
        batch=Simulated()
        batch.manifest["files"].reverse()
        with self.assertRaises(ValueError):batch.review()
        batch=Simulated()
        batch.manifest["files"].pop()
        with self.assertRaises(ValueError):batch.review()
        for i,edit in ((0,dict(original_meta_hash="wrong")),(10,dict(http=401)),(11,dict(start_ns=30)),
                       (16,dict(meta={})),(16,dict(file="archive")),(15,dict(file="not_found"))):
            batch=Simulated()
            batch.update(i,**edit)
            with self.subTest(i=i,edit=edit),self.assertRaises(ValueError):batch.review()
        batch=Simulated()
        batch.manifest["files"][50]["http"]=403
        with self.assertRaises(ValueError):batch.review()

    def test_cross_archive_overlap_rejected(self):
        state={}
        first=f.fixture([f.row(f.FIRST-1,step=1)],month="2018-01")
        second=f.fixture([f.row(f.FIRST)])
        a.inspect_archive(f.SYM,"2018-01",*first,state)
        with self.assertRaisesRegex(ValueError,"overlap between archives"):
            a.inspect_archive(f.SYM,"2018-02",*second,state)

    def test_all_prior_windows_and_four_available(self):
        feed=f.populated()
        hist=[0,0,0,0,0,100/101-1,1,.5,0,.5,0,0,0,0,4800]
        source={"2018-01-31":17,"2018-02-01":27}
        docs=(js([i,17 if i<768 else 27 if i<792 else None,[hist]*4+[None]*3,[False]*7]) for i in a.DECISIONS)
        proof,schedule=a.coverage(feed,source,docs)
        self.assertEqual((proof["dates"],proof["full"],proof["eligible"],proof["coverage_pass"]),(2796,2796,23,True))
        self.assertEqual(proof["complete_history"],dict.fromkeys(a.SYMBOLS[:4],2796))
        self.assertEqual(a.account_windows(schedule,source)["available_review_times"],8)
        self.assertEqual(sum(n for *_,n in a.exposure_grid(feed,schedule[:1])),3*4*2*4)
        endcases=a.exposure_grid(feed,schedule[-1:])
        self.assertEqual({r[-2] for r in endcases},{"window_end"})


if __name__=="__main__":
    suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(f))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(Batch))
    def cases(tests):
        for item in tests:
            if isinstance(item,unittest.TestCase):yield type(item).__name__+"."+item._testMethodName
            else:yield from cases(item)
    names=list(cases(suite))
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    ok=result.wasSuccessful() and result.testsRun==len(names) and not result.skipped
    summary=dict(stage="PIP-36 synthetic checks only",pin=a.PIN,original=a.ORIGINAL,
                 passed=ok,tests_run=result.testsRun,tests=names,real_archive_read=False,
                 real_index_read=False,returns_reviewed=False,
                 code_sha256={p.name:a.digest(p.read_bytes()) for p in (Path(a.__file__),Path(f.__file__),Path(__file__))})
    (a.HERE/"synthetic.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="ascii",newline="\n")
    raise SystemExit(int(not ok))
