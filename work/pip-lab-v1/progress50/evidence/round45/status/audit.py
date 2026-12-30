"""Static comparison of the installed Roadmap and its saved QA matrix.

No web or browser access. Never follow a supplied link or run page scripts.
The source list is fixed independently of the document being checked.
"""
from hashlib import sha256
from html.parser import HTMLParser
from itertools import product
import json
from pathlib import Path
import posixpath
import re


ROOT = Path(__file__).resolve().parents[6]
PAGE = "outputs/Pip-Strategies/Roadmap.html"
PAGE_PIN = "1f6c84e55ab7896d29e9f9912a7d6a073d17a82b578f62cd351ef59340ff5124"
LAB = "work/pip-lab-v1/progress50/"
READER = LAB + "steps/milestones_layout.cjs"
QA = LAB + "steps/QA-1f6c84e55ab7-installed.json"
SOURCES = {
    QA: "644098c5bead9364d7c722cba49e1f47d4f3d98eabf8d80d0031a87a8e339543",
    READER: "49fbbe384b654c6539ba3a8995c7253d8fec8fad8bfc7bd2c9002843ca58a313",
    LAB+"steps/window/README.md": "8966129291f60d29f3233d2c2541c68e00deb1668e080f2feef85ec6433868c7",
    LAB+"ops/Ninth.md": "910ddd1c80134dc1ac5ad2b653d911d70d8424d2316ad588e7c84d12f245fdd8",
    LAB+"ideas/round25/Review.md": "3f31a8f3f5420e15c134f56c643bc113c08e987f6d719dd58acf577ba94ba3e4",
    LAB+"ideas/round27/Review.md": "85488bf926bcc985b82ff1790d5d96704c1632687b6a76b878dfe8f6ea33b80a",
    LAB+"ideas/round29/Review.md": "bc815fbb4068bc9fcb638ca0f315f35e99b57f330ad5ca92614c0c8aed98dbfe",
    LAB+"ideas/round31/Review.md": "f2959a1b4d7a907e7b5109cec3545e12a9eaf5fc98d93e5e7d260304c902f954",
    LAB+"ideas/round35/Review.md": "711ccbf2b1f188ba8c2bd8c38025af9fd377af8fda0c875974b881a29e406c7c",
    LAB+"ideas/round37/Review.md": "f9da5c80e8c9a7a3e690c9bf626d94768e794ba6e6fd10868c16103aa62d3885",
    LAB+"ideas/round41/Review.md": "fa766534d497d7d4356f848ac85d1a6d18a70aea833efd0fdabb90c460339552",
    LAB+"ideas/round43/Review.md": "729915b1e681215f7fc98967dfacb627790ed4b549c6030dee3cb50eabb9f5f4",
    LAB+"evidence/round41/Review.md": "39b6afe01a6daf22b1a4bf574fd7df4a534a5ed639c256821092caa402ff9918",
    LAB+"execution/round43/Review.md": "6b4fd8ffa4719ba89edea4be91e64478b4c730cc11ec5df8ee7b3a69a1b7d7aa",
    LAB+"costs/round43/Review.md": "fe7f46255124f338d314e2d29525af5fc13711fe2bd3b559a23fefc628c67483",
    LAB+"steps/size/README.md": "cbc93400baac434c58aef2849e847c7b705db609357e5bea2b12adb148dfe81d",
    LAB+"evidence/round25/Review.md": "6e51a1ebd4542b5c24405e94826435d2a139e5bbdba93c0cdddab994ed1c2db9",
    LAB+"evidence/round43/Review.md": "90b0a901ff11705e9125e691801168de1c8961c19f5e6c56b966b8064a5d1d10",
}
DESTINATIONS = {
    "growth":"outputs/Pip-Strategies/Growth.html", "plan":"PLAN.md", "work":"TASKS.md",
    "handoff":LAB+"evidence/round6/Review.md", "owners":LAB+"ops/Ninth.md",
    "proof":LAB+"steps/window/README.md", "case":LAB+"steps/size/README.md",
    "diagnosis":LAB+"execution/round43/Review.md", "charges":LAB+"costs/round43/Review.md",
    "hist0":LAB+"ops/Ninth.md", "histdaily":LAB+"evidence/round41/Review.md",
    **{"hist"+k: LAB+"ideas/round"+k+"/Review.md" for k in ("25","27","29","31","35","37","41","43")},
}


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _pinned(name):
    expected = PAGE_PIN if name == PAGE else SOURCES[name]
    path = ROOT / name
    _require(path == path.resolve() and path.is_relative_to(ROOT), "unexpected source location")
    raw = path.read_bytes()
    _require(sha256(raw).hexdigest() == expected, "changed source "+name)
    return raw.decode("utf-8")


class Controls(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.anchors, self.buttons, self.selects = {}, [], {}
        self.selected = None
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        key = values.get("id")
        if tag == "a":
            _require(key and key not in self.anchors and "href" not in values, "unexpected anchor")
            self.anchors[key] = None
        if tag == "select":
            _require(key and key not in self.selects, "unexpected selector")
            self.selected = key
            self.selects[key] = []
        if tag == "option" and self.selected:
            self.selects[self.selected].append(values["value"])
        if tag == "button" and "data-fee" in values:
            self.buttons.append(int(values["data-fee"]))

    def handle_endtag(self, tag):
        if tag == "select":
            self.selected = None


def _links(model, html, controls):
    direct = dict(growth="growth",work="work",owners="owners",viewcase="case",
                  reasonslink="diagnosis",costlink="charges")
    _require(set(controls.anchors) == set(direct) | {"read","method"}, "anchor set changed")
    for element, label in direct.items():
        _require(f"get('{element}').href=model.links.{label};" in html, "misdirected control "+element)
    _require("get('method').href=model.links['hist'+ix];" in html and
             "get('read').href=model.links[s.link];" in html, "dynamic link wiring differs")
    _require([s["link"] for s in model["steps"]] == ["proof","growth","handoff","handoff","growth","plan"],
             "unexpected step link assignment")
    links = model["links"]
    _require(links.keys() == DESTINATIONS.keys(), "unexpected link keys")
    for label, name in DESTINATIONS.items():
        _require(links[label] == posixpath.relpath(name, posixpath.dirname(PAGE)), "destination mismatch "+label)
    unique = set(DESTINATIONS.values())
    return dict(keys=len(links), destinations=len(unique), pinned=len(unique & SOURCES.keys()),
                unverified=sorted(unique - SOURCES.keys()))


def _matrix(model, reader, report, controls):
    widths = json.loads(re.search(r"const widths=(\[[0-9,]+\])", reader).group(1))
    _require(len(widths) == len(set(widths)) == 14 and widths == report["widths"], "different widths")
    _require(report["reader"] == SOURCES[READER] and report["pin"] == PAGE_PIN, "wrong QA receipt")
    _require("i===0&&[390,1280].includes(w)" in reader and
             "(i===1||i===4)&&[1280,390].includes(w)" in reader, "changed QA branching")
    _require(controls.selects["period"] == ["full","restart"] and
             controls.selects["segment"] == ["all","exact50"] and
             controls.buttons == [30000,3647,0], "unexpected control options")
    _require(len(model["order"]) == len(model["history"]) and
             set(model["order"]) == set(model["history"]), "strategy choices differ")
    fields = ("capital_cents","tier_bps","size","bridge")
    options = [list(map(int,controls.selects[k])) for k in ("capital","tier","bytes","bridge")]
    sizes = [tuple(r[k] for k in fields) for r in model["sizes"]]
    _require(sorted(sizes) == sorted(product(*options)) and len(set(sizes)) == 24,
             "size controls do not cover 24 unique examples")
    # Two tested widths and two history steps. The size loop runs only on step one.
    history = [entry[p] for entry in model["history"].values() for p in controls.selects["period"]]
    tested = 2 * 2
    stage_count = sum(len(model["funnel"][s]) for s in controls.selects["segment"])
    fills = json.loads(re.search(r"for\(const v of (\[[0-9,]+\])\)\{\s*await p.locator\('#allowance'", reader).group(1))
    fees = [30000] + controls.buttons + fills
    expected = dict(coverage=len(widths)*len(model["steps"]), selections=tested*len(history),
                    checks=tested*sum(len(x["counts"]) for x in history),
                    segments=stage_count*len(widths), charges=len(fees)*len(widths))
    _require(all(type(report[k]) is int and report[k] == v for k,v in expected.items()), "QA count mismatch")
    return dict(expected, widths=len(widths), full_history_and_size_widths=[390,1280],
                fee_values_per_width=len(set(fees)), size_combinations=len(sizes), size_visits=2*len(sizes))


def _model(html):
    return json.loads(html.split("const model=",1)[1].split(";\nconst get=",1)[0])


def proof(model, html):
    if isinstance(html, bytes):
        html = html.decode("utf-8")
    _require(sha256(html.encode()).hexdigest() == PAGE_PIN and _model(html) == model, "wrong page or data")
    sources = {name:_pinned(name) for name in SOURCES}
    controls = Controls(html)
    matrix = _matrix(model, sources[READER], json.loads(sources[QA]), controls)
    links = _links(model, html, controls)
    funnel = model["funnel"]
    _require(funnel["all"][0] == 179 and funnel["pools"]["all"][0] == 43
             and funnel["repeats"]["all"][0] == 124 and "55 different market-and-size combinations"
             in sources[LAB+"evidence/round43/Review.md"], "repeat denominator differs")
    return dict(result="QA counts and link assignments match. Four destination files remain unverified.",
        matrix=matrix, links=links, issues=[
            "The all-sizes heading omits the repeat denominator. Use ‘43 markets · 55 market and size combinations · 124 repeat checks at the same size’.",
            "Steps 3 and 4 share an unpinned older handoff. Use ‘See the evidence rules’ with evidence/round25/Review.md and ‘See the verified count’ with evidence/round43/Review.md.",
        ])
