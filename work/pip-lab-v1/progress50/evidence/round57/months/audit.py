"""Static comparison with archived QA. No page execution or new layout measurements."""
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[6]
BASE = "work/pip-lab-v1/progress50/steps/"
ROAD = BASE + "QA-648852dd22d3-installed.json"
SCAN = BASE + "grouping/QA-3fdf098623d9-installed.json"
SOURCES = {
    ROAD: "47608b4c47b8016f27c43b2a1d116225531eba32a5b0eb051523326ef34e40c9",
    SCAN: "44b576dbfeab3da6db8201c0d0ed30933b71cfb3ae40b92d73b6b798cd43b1ee",
}


def _receipt(name, html):
    path = ROOT / name
    if not path.is_file() or path.resolve() != path:
        raise ValueError("Missing or redirected QA receipt")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != SOURCES[name]:
        raise ValueError("Changed QA receipt")
    qa = json.loads(raw)
    if sha256(html.encode("utf-8")).hexdigest() != qa["pin"]:
        raise ValueError("Page differs from its QA receipt")
    widths = qa["widths"]
    if len(set(widths)) != len(widths) or not {320, 390, 1280} <= set(widths):
        raise ValueError("Unexpected QA widths")
    return qa


def _static(roadmap, scan):
    for html in (roadmap, scan):
        markup = html.split("<script", 1)[0]
        if not re.search(r'name="viewport" content="width=device-width,\s*initial-scale=1"', markup):
            raise ValueError("Missing mobile viewport")
        if "[hidden]{display:none!important}" not in markup or ":focus-visible{outline:" not in markup:
            raise ValueError("Visibility or focus rule missing")
    road_checks = (
        "@media (max-width:735px){header{height:61px}.plan{display:flex;flex-direction:column",
        "#newchecks .halves{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,170px),1fr))",
        "#newchecks .cashout{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,162px),1fr))",
        "#newchecks select{box-sizing:border-box;max-width:100%;width:100%;min-width:0",
        "#newchecks .evidencebar{display:flex;flex-wrap:wrap", "#sizeList{display:grid;grid-template-columns:repeat(5,minmax(0,1fr))",
        '<details id="newchecks">', '<details id="sizeTrail">', "get('newchecks').hidden=i!==0&&i!==1",
        "get('sizeTrail').hidden=i!==0", "get('shortcuts').hidden=i!==0",
    )
    scan_checks = (
        "@media(max-width:660px)", ".stats{grid-template-columns:1fr 1fr",
        "#controls label{max-width:none;flex-basis:100%}", ".info{grid-row:2;grid-column:1/4}",
        '#differences>div:first-child{min-width:0;flex:1 1 350px}',
        "#goChanges{display:flex;flex:0 1 auto;align-items:center;flex-wrap:wrap",
        '<div id="differences" tabindex="-1" role="region"', '<div id="goChanges"',
        "$('differences').hidden=!n;links.hidden=!check.length", "button.focus({preventScroll:true})",
    )
    for text, required in ((roadmap, road_checks), (scan, scan_checks)):
        if any(token not in text for token in required):
            raise ValueError("Responsive or visibility logic differs from the archived version")


def proof(roadmap_html: str, scan_html: str):
    road = _receipt(ROAD, roadmap_html)
    scan = _receipt(SCAN, scan_html)
    if not {735, 736, 900, 901} <= set(road["widths"]) or not {659, 660, 661} <= set(scan["widths"]):
        raise ValueError("Missing boundary widths")
    if not (scan["no_requests"] is True and scan["privacy_mode"] is True):
        raise ValueError("Unexpected Scan Review QA settings")
    _static(roadmap_html, scan_html)
    return dict(result=f"Both archives match prior QA. Roadmap covered {len(road['widths'])} widths "
                f"and Scan Review {len(scan['widths'])}, both down to 320 px. The compact controls wrap "
                "and hidden sections have explicit CSS. Static checks only. No fresh layout measurement.",
                issues=[], roadmap_widths=sorted(road["widths"]), scan_widths=sorted(scan["widths"]),
                roadmap_additional=road["additional"], scan_views=scan["views"], scan_tested_rows=scan["tested_rows"])
