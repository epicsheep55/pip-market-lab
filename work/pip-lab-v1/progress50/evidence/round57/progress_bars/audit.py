"""Offline link audit. Parse only the archived markup and navigation metadata."""
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[6]
LAB = "work/pip-lab-v1/progress50/"
DIR = "outputs/Pip-Strategies/"
ARC = LAB + "evidence/round57/archive/"
ROAD = LAB + "steps/Proof-648852dd22d3.json"
SCAN = LAB + "steps/grouping/Source-3fdf098623d9.json"
SOURCES = {
    ROAD: "83f63af6f49b6f22b0089b1ab9ae30af3d0b9838f620f701d3aa3b77988c95b7",
    SCAN: "c477369e069b26bcced1bfcc00747f708db0007c01832ec2259b5b0a5d9c6a66",
    ARC+"Roadmap.txt": "648852dd22d3b25ebfc9d33c4d6da84d62b25322daaa54a60e539ff2eb3e9b7f",
    ARC+"ScanReview.txt": "3fdf098623d9ddf641ecac7f0352efc0eb49a903f0442e688e7adabeaddcae28",
    ARC+"Growth.txt": "e25d267a754d333a636f6a99af625cdac6f25e29a671bab18812008472bd7c73",
}


def _need(ok, message):
    if not ok:
        raise ValueError(message)


def _read(key):
    raw = (ROOT / key).read_bytes()
    _need(sha256(raw).hexdigest() == SOURCES[key], "Changed link audit input")
    return raw.decode("utf-8")


class Markup(HTMLParser):
    def __init__(self, html, ids_only=False):
        super().__init__()
        self.ids_only = ids_only
        self.ids, self.links, self.current = [], {}, None
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        _need(tag != "base", "Unexpected change to the URL base")
        if "id" in a:
            self.ids.append(a["id"])
        if tag == "a" and not self.ids_only:
            _need(self.current is None and a.get("id") and a["id"] not in self.links,
                  "Missing, nested or duplicate anchor")
            self.current = a["id"]
            self.links[self.current] = [a.get("href"), ""]

    def handle_endtag(self, tag):
        if tag == "a":
            self.current = None

    def handle_data(self, data):
        if self.current is not None:
            self.links[self.current][1] += data


def _resolve(href, approved, pages):
    _need(type(href) is str and href and not re.search(r"[\x00-\x20\\?]|%2[ef]", href, re.I),
          "Invalid link text")
    u = urlsplit(href)
    path = unquote(u.path, errors="strict")
    _need(not (u.scheme or u.netloc or u.query) and path and not path.startswith("/")
          and not re.search(r"[:%\\?#\x00-\x1f]", path), "Not a relative project URL")
    parts = DIR.rstrip("/").split("/")
    for part in path.split("/"):
        if part == "..":
            _need(parts, "Link leaves the project")
            parts.pop()
        elif part not in ("", "."):
            parts.append(part)
    dest = "/".join(parts)
    _need(dest in approved, "Unlisted link target")
    if dest not in pages:
        f = ROOT / dest
        _need(f.resolve() == f and f.is_relative_to(ROOT) and f.is_file(), "Missing target")
    if "#" in href:
        fragment = unquote(u.fragment, errors="strict")
        _need(fragment and dest in pages and pages[dest].ids.count(fragment) == 1,
              "Invalid fragment target")
    return dest


def _field(html, name):
    return json.JSONDecoder().raw_decode(html.split('"'+name+'":', 1)[1].lstrip())[0]


def _bindings(html, scan):
    _need(len(re.findall(r"\bhref\s*=", html, re.I)) == (3 if scan else 11),
          "Unexpected link assignment count")
    if scan:
        _need("$('home').href=packet.links.home;" in html, "Missing roadmap return")
        pairs = [("home", "home", "")] + [
            (anchor, key, "") for anchor, pair in re.findall(
                r"\$\('(\w+)'\)\.href=fictional\?(packet\.links\.\w+:packet\.links\.\w+);", html)
            for key in re.findall(r"packet\.links\.(\w+)", pair)]
        _need([k for a, k, _ in pairs if a == "source"] == ["fake", "check"] and
              [k for a, k, _ in pairs if a == "protocol"] == ["contract", "method"],
              "Incorrect scan mode links")
        return pairs
    pairs = [(a, key, "") for a, key in re.findall(r"get\('(\w+)'\)\.href=model\.links\.(\w+);", html)]
    loop = re.search(r"for\(const id of \[([^\]]+)\]\)get\(id\)\.href=model\.links\[id\]", html)
    _need(loop and "get('method').href=model.links['hist'+ix]" in html
          and "get('read').href=model.links[s.link]" in html
          and "txt('read',s.proof+" in html, "Missing dynamic link assignment")
    pairs.extend((k, k, "") for k in re.findall(r"'(\w+)'", loop[1]))
    pairs.extend(("method", "hist"+k, "") for k in _field(html, "order"))
    pairs.extend(("read", s["link"], s["proof"]) for s in _field(html, "steps"))
    return pairs


def _label(text):
    words = re.findall(r"[a-z]+", text.lower())
    _need(len(words) >= 2 and " ".join(words) not in {"click here", "read more"},
          "Unhelpful link label")


def proof(roadmap_html, scan_html):
    road, scan = json.loads(_read(ROAD)), json.loads(_read(SCAN))
    pages = {DIR+"Roadmap.html": Markup(roadmap_html),
             DIR+"ScanReview.html": Markup(scan_html),
             DIR+"Growth.html": Markup(_read(ARC+"Growth.txt"), ids_only=True)}
    _need(road["source"][DIR+"Growth.html"] == SOURCES[ARC+"Growth.txt"]
          and road["source"][DIR+"ScanReview.html"] == scan["page"], "Wrong companion page")
    destinations, bindings, anchors = set(), 0, 0
    for name, html, seal, targets in (
            ("Roadmap", roadmap_html, road["page"], set(road["source"]) | {"PLAN.md", "TASKS.md"}),
            ("ScanReview", scan_html, scan["page"], set(scan["sources"]) | {DIR+"Roadmap.html"})):
        _need(sha256(html.encode()).hexdigest() == seal == SOURCES[ARC+name+".txt"],
              "Unexpected archived page")
        page = pages[DIR+name+".html"]
        links = _field(html, "links")
        pairs = _bindings(html, name == "ScanReview")
        anchors += len(page.links)
        _need(all("#" not in url for url in links.values()), "Unexpected fragment")
        _need({a for a, _, _ in pairs} == set(page.links) and {k for _, k, _ in pairs} == set(links),
              "Unbound anchor or omitted destination")
        for anchor, key, dynamic in pairs:
            fixed, label = page.links[anchor]
            _need(page.ids.count(anchor) == 1 and fixed is None, "Ambiguous anchor")
            _label(dynamic or label)
            destinations.add(_resolve(links[key], targets, pages))
            bindings += 1
    return dict(result=f"Across {anchors} anchors, all {bindings} link assignments resolve to {len(destinations)} local "
                       "destinations. The plan and task list are unpinned navigation links. "
                       "There are no URL fragments. The scan review links back to the roadmap. "
                       "The two scan labels stay the same in both modes. In fictional mode, "
                       "'Read the synthetic review' and 'Read the display contract' would be clearer.",
                issues=[])
