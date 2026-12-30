"""Headless offline browser using only the project-local pipe harness."""
from pathlib import Path
from hashlib import sha256
from runpy import run_path
from contextlib import contextmanager
from tempfile import TemporaryDirectory
from base64 import b64decode
import json

HERE = Path(__file__).resolve().parent
api = run_path(str(HERE.parent/"closed/layout.py"))
PUB = api["MAP"].parent
LAB = "Lab.html"
COVERAGE, NATIVE = "Coverage.html", "NativeTest.html"
SIBLINGS = ["Roadmap.html","EightDollars.html","PriceComparison.html"]
PAGES = [LAB,COVERAGE,NATIVE]
FILES = PAGES+SIBLINGS
LINKS = {LAB:["Roadmap.html","PriceComparison.html",COVERAGE,NATIVE,"EightDollars.html"],
         NATIVE:["Roadmap.html","EightDollars.html",COVERAGE],
         COVERAGE:["PriceComparison.html","Roadmap.html"]}
digest = lambda raw: sha256(raw).hexdigest()


def read_sources():
    files = {name:(PUB/name).read_bytes() for name in FILES}
    for name,blob in files.items():
        assert b"default-src 'none'" in blob and b'<iframe' not in blob and b'<script src=' not in blob
    return {name:digest(v) for name,v in files.items()}


@contextmanager
def offline(log):
    log["sources"]=read_sources()
    with TemporaryDirectory(dir=HERE,prefix="qa-",ignore_cleanup_errors=True) as temp:
        b=api["Browser"](str(Path(temp)/"profile"))
        try:
            target=b.call("Target.createTarget",url="about:blank")["targetId"]
            b.session=b.call("Target.attachToTarget",targetId=target,flatten=True)["sessionId"]
            for module in ("Network","Runtime","Page","Accessibility"):
                b.call(module+".enable")
            b.call("Network.emulateNetworkConditions",offline=True,latency=0,downloadThroughput=0,uploadThroughput=0)
            b.call("Network.setCacheDisabled",cacheDisabled=True)
            log["browser"]=b.call("Browser.getVersion")["product"]
            yield b
            allowed={(PUB/k).as_uri() for k in FILES}
            urls={r["request"]["url"] for r in b.events["Network.requestWillBeSent"]}
            assert urls <= allowed and not b.events["Runtime.exceptionThrown"]
            assert read_sources()==log["sources"],"published copy changed during check"
            log.update(external_requests=0,exceptions=0)
        finally:
            b.close()


def open_page(b,name):
    assert name in FILES
    api["navigate"](b,PUB/name)
    assert b.evaluate("location.href")==(PUB/name).as_uri()


def shot(b,log,filename):
    b.evaluate("scrollTo(0,0)")
    layout=b.call("Page.getLayoutMetrics")["cssContentSize"]
    width,height=layout["width"],layout["height"]
    raw=b64decode(b.call("Page.captureScreenshot",format="png",captureBeyondViewport=True,
                        clip=dict(x=0,y=0,width=width,height=height,scale=1))["data"])
    (HERE/filename).write_bytes(raw)
    log.setdefault("images",{})[filename]=dict(sha256=digest(raw),width=width,height=height)
