"""Exact offline preservation check for the four desk reports. No browser or disk writes."""
from ast import literal_eval
from base64 import b64encode
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
import sys

PINS = {
    "Pip.html": "8509bd2a22c8192d74effc687e2c6e4038cf7a9b1e15372769038a9f672ded5a",
    "Stocks.html": "b319ded36952fccec0c99ddf5e8377e1feb390da851b90da707cb27d25f3407b",
    "Holdings.html": "f2440ed114e78acd657e1e6d54ac6198fe31371ca9dc3e7cd1158a09f6b5e1b3",
    "Participation.html": "ac59aad7342d0f9adc501a2a79210cf8a4e61904dcb26f306cee79bc774a5edd",
}
LINK = '<a class="pulse-link" href="Pulse.html">Prices &amp; simulations</a>'
NAV = (
    ("overview", "Overview", "Overview"), ("stocks", "Stocks", "Stocks"),
    ("news", "Company news", "News"), ("crypto", "Crypto", "Crypto"),
    ("property", "Real estate", "Property"), ("income", "Other income", "Income"),
    ("lab", "Strategy lab", "Lab"), ("teams", "Teams & evidence", "Teams"),
)
NEIGHBORS = {
    "Pip.html": ["Holdings.html", "Stocks.html", "Stocks.html", "Participation.html"],
    "Stocks.html": ["Pip.html#stocks", "Holdings.html", "Participation.html", "Holdings.html", "Participation.html"],
    "Holdings.html": ["Pip.html#stocks", "Stocks.html", "Participation.html"],
    "Participation.html": ["Pip.html#income", "Stocks.html", "Stocks.html"],
}


def digest(data):
    return sha256(data).hexdigest()


def original(name, raw):
    """Undo the three authorized additive edits, then require the original digest."""
    assert type(raw) is bytes
    doc = raw.decode("utf-8")
    assert doc.count(LINK) == doc.count("Pulse.html") == 1, (name, "link count")
    before, after = doc.split(LINK)
    if name == "Pip.html":
        assert before.rstrip().endswith("Saved research</div>") and after.lstrip().startswith("</div>")
        assert '<div id="top">' in before.split('<main')[-1]
    else:
        target = "income" if name == "Participation.html" else "stocks"
        mark = f'<div class="pipbar"><a href="Pip.html#{target}">← Back to Pip</a>'
        assert before.rstrip().endswith(mark) and after.lstrip().startswith("<span>Research only")
    doc = before.rstrip() + after.lstrip()
    blocks = list(re.finditer(r"<style>([^<]+)</style>(?=\s*</head>)", doc))
    assert len(blocks) == 1, (name, "expected one final stylesheet")
    block = blocks[0]
    css = block[1]
    assert ".pulse-link" in css
    assert not re.search(r"@import|url\s*\(|visibility\s*:\s*(?:hidden|collapse)|opacity\s*:\s*0(?:\D|$)|pointer-events\s*:\s*none", css, re.I)
    for selector, rule in re.findall(r"([^{}]+)\{([^{}]+)\}", css):
        if re.search(r"display\s*:\s*none", rule, re.I):
            assert not re.search(r"pulse-link|(?:#top|\.pipbar)(?:$|\s*,|\s+a\b)", selector.strip()), selector
    token = "'sha256-" + b64encode(sha256(css.encode()).digest()).decode() + "'"
    prefix, suffix = doc[:block.start()], doc[block.end():]
    if name == "Holdings.html":
        assert "style-src 'unsafe-inline';" in prefix and token not in prefix
    else:
        style, = re.findall(r"style-src [^;]+", prefix)
        assert token in style and prefix.count(token) == 1, (name, "style permission")
        prefix = prefix.replace(" " + token, "", 1)
    # The previous style ended on its own line. Accept a newline on either side
    # of the added block, but no other whitespace or normalization changes.
    candidates = (prefix + suffix, prefix + suffix.removeprefix("\n"), prefix.removesuffix("\n") + suffix)
    for prior in candidates:
        if digest(prior.encode()) == PINS[name]:
            return prior
    raise AssertionError((name, "not the original release plus the approved additions"))


def packet(doc):
    raw, = re.findall(r'<script [^>]*type="application/json"[^>]*>(.*?)</script>', doc, re.S)
    return json.loads(raw)


def inventory(docs):
    for name, page in docs.items():
        refs = re.findall(r'href="([A-Za-z]+\.html(?:#[a-z]+)?)"', page)
        if name == "Pip.html":
            assert refs == ["Stocks.html", "Holdings.html", "Participation.html"]  # noscript
            refs = re.findall(r"action\('([A-Za-z]+\.html)'", page)
        assert refs == NEIGHBORS[name], (name, refs)
    page = docs["Pip.html"]
    tabs = literal_eval(re.search(r"^const tabs=(.+)$", page, re.M)[1])
    compact = literal_eval(re.search(r"^const compact=(.+)$", page, re.M)[1])
    assert tuple((k, label, short) for (k, label), short in zip(tabs, compact, strict=True)) == NAV
    for text in ('#nav a .full{display:none}.compact{display:inline}', 'href="#${k}" data-tab="${k}"',
                 "['after','After the news']", "['costs','Try trading costs']", "['solar','Rooftop solar']",
                 "const goalState={principal:'40000',target:'4000'}", "let move=14", "ticket:'8'",
                 "stock:'IL-LUMI'", "cryptoWindow:'archive'", "trial:'standard'", "fees:'Base'"):
        assert text in page, text
    data = packet(page)
    review = data["review"]
    assert Counter(r["country"] for r in review["stocks"]) == {"IL": 3, "US": 17}
    assert sum(len(r["checks"]) for r in review["stocks"]) == 240
    assert all(r["research_only"] and not r["orders"] and not r["ready_to_trade"] for r in review["stocks"])
    assert len(review["events"]) == 24 and len({e["id"] for e in review["events"]}) == 24
    assert len(data["cards"]) == 10 and len(data["paths"]) == 8 and set(data["tickets"]) == {"8", "15.85", "40000"}
    stocks = packet(docs["Stocks.html"])
    assert len(stocks["sources"]) == 6 and len(stocks["rows"]) == 11624
    assert Counter(r["group"] for r in stocks["rows"]) == {"market": 1368, "other": 3517, "unpriced": 6739}
    holdings = packet(docs["Holdings.html"])
    assert len(holdings["rows"]) == 9815 and sum(r[2] is not None for r in holdings["rows"]) == 2063
    calc = docs["Participation.html"]
    assert dict(re.findall(r'<input id="(\w+)"[^>]*? value="([^"]*)"', calc)) == dict(
        sales="300", pool="10", share="20", principal="50", cap="65", entry="1", collect="2")
    assert '<option value="2" selected>2 months</option>' in calc and '<option value="none">Never</option>' in calc
    return dict(tabs=len(tabs), reviews=len(review["stocks"]), events=len(review["events"]),
                stocks=len(stocks["rows"]), holdings=len(holdings["rows"]), sibling_links=sum(map(len, NEIGHBORS.values())))


def run(artifacts: dict[str, bytes]):
    assert set(artifacts) == set(PINS), "Expected exactly the four wrapped pages"
    docs = {name: original(name, artifacts[name]) for name in PINS}
    return dict(links=len(docs), **inventory(docs))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        pages = {n: (Path(sys.argv[1]) / n).read_bytes() for n in PINS}
    else:
        pages = run_path(str(Path(__file__).resolve().parents[1] / "wrap.py"))["pages"]()
    print("PASS", run(pages))
