"""Read-only PIP-536 reproduction. Python 3.12 and Node.js, no downloads."""
from fractions import Fraction as F
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
from runpy import run_path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
ORIGINAL = ROOT.parent / "costs" / "revenue"


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def content(name):
    return (ROOT / name).read_text(encoding="utf-8")


class Audit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.links = []
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        assert len(values) == len(attrs)
        assert tag not in ("base","img","form","iframe","object","embed","link","audio","video")
        assert not any(k.startswith("on") or k in ("src","srcset","ping") for k in values)
        if "id" in values:
            name = values["id"]
            assert name and name not in self.ids and " " not in name
            self.ids.add(name)
        if "href" in values:
            assert tag == "a"
            self.links.append(values["href"])
            if values["href"].startswith("https:"):
                assert set(values["rel"].split()) == {"noreferrer", "noopener"}
        if tag=="script":
            self.scripts.append(values["id"])


def prior(vector, value):
    """Same team's sealed PIP-533 scenario in USD. Match earned periods to cash dates."""
    x = vector["input"]
    terms = dict(base="gross",capital=x["principal"],entry_pct=x["entry"],pool_pct=x["pool"],
                 share_pct=x["share"],cap=x["cap"],collection_pct=x["collect"],periods=12)
    rows = []
    last = 12 if x["stop"]=="none" else int(x["stop"])-1
    for i in range(1,13):
        due = i + int(x["delay"])
        rows.append(dict(period=i,gross=x["sales"],refunds="0",exclusions="0",due=due,
                         paid_at=due if due <= last else None,
                         default_at=due if last < due <= 12 else None))
    return value(terms, rows, 12)


def build():
    page = (ROOT / "Participation.html").read_bytes()
    builder = run_path(str(ROOT/"build.py"))
    assert page == builder["build"]()
    parsed = Audit()
    parsed.feed(page.decode("utf-8"))
    parsed.close()
    assert set(parsed.links)==set(builder["REFERENCES"].values()) | {"Stocks.html","#compare"}
    assert parsed.scripts == ["math","view"] and "compare" in parsed.ids
    for marker in (b"default-src 'none'",b"connect-src 'none'",b"form-action 'none'",b"No $8 deal"):
        assert marker in page
    assert digest(ORIGINAL/"Release.json") == "0b93d9348d40bd3b99d8310fa07f9d26ca118e30adc74e65f14636ebaf924e91"
    assert digest(ORIGINAL/"model.py") == "668caf5a05dc8d2aac9f9ce97a39f88e7853bead9a4565a27c70264ccf3d441b"
    original = run_path(str(ORIGINAL/"model.py"))["scenario"]
    vectors = run_path(str(ROOT/"reversal"/"parity.py"))["check_vectors"]()
    assert len(vectors) == 12
    embedded = page.decode().split('<script id="math">',1)[1].split('</script>',1)[0]
    assert embedded == content("math.js")
    cases = json.dumps([v["input"] for v in vectors])
    js = embedded + "\n" + content("critic/check.js") + "\n" + (
        "console.log(JSON.stringify([challenge(calculate),"+cases+".map(calculate)]))")
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Local Node.js needed for the independent JavaScript checks.")
    out = subprocess.run([node, "--no-addons", "-"],input=js,encoding="utf-8",capture_output=True,
                         timeout=10,check=True)
    checks, results = json.loads(out.stdout)
    assert checks==220 and len(results)==12
    for vector, actual in zip(vectors, results):
        earlier = prior(vector,original)
        expected = vector["expected"]
        assert earlier["outlay_recovered_at"]==actual["breakEven"]==expected["breakEven"]
        for key, value in expected.items():
            if key not in ("series","breakEven"):
                assert F(actual[key])==F(value), key
        pairs = {"gross":"gross_paid","cash":"cash_received","gap":"outlay_gap","net":"net_cash",
                 "fee":"collection_fee","outlay":"initial_outlay","profit":"surplus",
                 "recovered":"recovered_face","capLeft":"cap_remaining","capCash":"cap_net_of_collection"}
        for key, target in pairs.items():
            assert F(actual[key])==earlier[target], key
        assert F(actual["salesPct"])==100*earlier["individual_fraction_of_base"]
        assert len(actual["series"])==len(actual["monthly"])==12
        total = F(0)
        for index in range(12):
            paid = sum(x["cash_received"] for x in earlier["details"] if x["paid_at"] == index+1)
            total += paid
            assert F(actual["monthly"][index])==paid
            assert F(actual["series"][index])==F(expected["series"][index])==total
    render = json.loads(content("Rendering.json"))
    assert render["page"]==sha256(page).hexdigest()
    assert render["page_errors"]==render["external_requests"]==0
    assert sorted(case["width"] for case in render["widths"])==[320,390,768,1440]
    for name in ("Desktop.png","Phone.png"):
        assert render[name]==digest(ROOT/name)
    return dict(sha256=render["page"],independent_years=len(vectors),monthly_matches=len(vectors)*12,
                challenge_controls=checks,interactive_checks=sum(case["interactions"] for case in render["widths"]),
                sources=len(builder["REFERENCES"]),external_requests=0,fictional=True,example=results[0])


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and
            sys.flags.no_site and sys.dont_write_bytecode):
        raise SystemExit("Use Python 3.12 -B -I -S")
    release=json.loads(content("Release.json"))["files"]
    for name, expected in release.items():
        assert digest(ROOT/name)==expected, name
    owners = json.loads(content("Owners.json"))
    assert len(owners)==3 and all(o["file"] in release for o in owners)
    result=build()
    assert result==json.loads(content("Result.json"))
    print(json.dumps({key:value for key,value in result.items() if key!="example"}))
