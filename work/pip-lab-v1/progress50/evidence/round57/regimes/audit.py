"""Static review of two archived HTML strings. No script or browser execution."""
import re


SOURCES = {}
_OPTIONS = {"feeRule": ["weak", "peer"], "feeWindow": ["restart", "full"],
            "feeOption": ["0", "200", "600", "30000"]}


def _switch(mode, current):
    """Expected selector behavior. The code fragments below are checked separately."""
    legal = [v for v in _OPTIONS["feeOption"] if mode != "peer" or int(v) <= 200]
    return current if current in legal else "0"


def proof(roadmap_html: str, scan_html: str) -> dict:
    issues, defaults = [], {}
    page = roadmap_html
    for name, expected in _OPTIONS.items():
        pattern = rf'<label>[^<>]+<select id="{name}">(.*?)</select></label>'
        block = re.findall(pattern, page, re.S)
        if len(block) != 1 or page.count(f'id="{name}"') != 1 or f'id="{name}"' in scan_html:
            issues.append(f"Check the unique label and page for {name}.")
            continue
        options = re.findall(r'<option value="([^"]+)"( selected)?>([^<]+)</option>', block[0])
        selected = [value for value, flag, _ in options if flag]
        if ([v for v, _, _ in options] != expected or len(selected) > 1
                or block[0].count("<option") != len(expected)):
            issues.append(f"Recheck the enabled options for {name}.")
            continue
        defaults[name] = selected[0] if selected else expected[0]
    if defaults != dict(feeRule="weak", feeWindow="restart", feeOption="600"):
        issues.append("Unexpected initial strategy, period or extra fee.")
    redraw = page.partition("function drawBudget(){")[2].partition("get('repeatProof')")[0]
    flow = ["const peer=get('feeRule').value==='peer';",
            "for(const opt of get('feeOption').options)opt.disabled=peer&&Number(opt.value)>200;",
            "if(get('feeOption').selectedOptions[0]?.disabled)get('feeOption').value='0';",
            "const win=get('feeWindow').value,charge=get('feeOption').value,rows=(peer?model.peer:model.reserved)[win][charge]",
            "panel.replaceChildren();", "panel.append(article);",
            "get('paidAttempt').hidden=peer||charge==='30000';",
            "if(peer){txt('proofText'", "return}", "const scenario=model.failures[win][charge];",
            "for(const k of ['feeRule','feeWindow','feeOption'])get(k).addEventListener('change',drawBudget);",
            "drawBudget();"]
    positions = [redraw.find(fragment) for fragment in flow]
    if -1 in positions or positions != sorted(positions):
        issues.append("Check rule restrictions, reset order, output replacement and change handlers.")
    if (len(re.findall(r"get\('fee(?:Rule|Window|Option)'\)\.value\s*=(?!=)", page)) != 1
            or "get('newchecks').hidden=i!==0&&i!==1;" not in page):
        issues.append("Recheck selector carryover and visibility when switching steps.")
    visibility = ("reserveFees", "verifyDates", "failureTest", "subtract")
    if (not all(f"get('{key}').hidden=peer;" in redraw for key in visibility)
            or "get('laterRule').hidden=!peer;" not in redraw
            or "Only the two tested cost levels are available.':baseText" not in redraw):
        issues.append("Check that the strategy description and evidence links switch together.")
    mobile = ('name="viewport" content="width=device-width,initial-scale=1"',
              '<details id="newchecks">', '<p role="status" id="proofText">',
              "output.setAttribute('aria-label',label+' final balance')",
              ":focus-visible{outline:", "#newchecks select{box-sizing:border-box;max-width:100%;width:100%;min-width:0;",
              "repeat(auto-fit,minmax(min(100%,170px),1fr))",
              "repeat(auto-fit,minmax(min(100%,162px),1fr))", "[hidden]{display:none!important}")
    if any(marker not in page for marker in mobile) or not re.search(
            r"#newchecks select\{[^}]*min-height:42px", page):
        issues.append("Recheck responsive selectors, focus visibility, status and output labels.")
    initial = defaults.get("feeOption")
    peer = _switch("peer", initial)
    return dict(result=dict(defaults=defaults, peer_options=["0", "200"],
                            weak_options=_OPTIONS["feeOption"].copy(),
                            default_round_trip=[initial, peer, _switch("weak", peer)],
                            carryover="The period and supported fee persist. An unsupported fee resets to zero and stays there when returning.",
                            suggestion="Show and announce the reset. This rule has two tested fee levels. The extra fee changed to None.",
                            limit="Static markup and source checks only. Mobile fit, touch behavior and spoken announcements remain unverified."),
                issues=issues)
