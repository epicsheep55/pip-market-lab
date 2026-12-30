"""Static release audit. Reconstruct both pages without following page links."""
from hashlib import sha256
import json
from pathlib import Path
import posixpath
import re


ROOT = Path(__file__).resolve().parents[6]
LAB = "work/pip-lab-v1/progress50/"
STEPS = LAB + "steps/"
PAGE = "outputs/Pip-Strategies/Roadmap.html"
PAGE_PIN = "38504e8bc0328dea0d68b115846da6514d88b9b169510eaec0751b3987f8c109"
PROOF = STEPS + "Proof-38504e8bc032.json"
INSTALLED = STEPS + "QA-38504e8bc032-installed.json"
DRAFT = STEPS + "QA-952b974b1d1d-draft.json"
TEMPLATE = STEPS + "Outcomes.html"
READER = STEPS + "outcomes_layout.cjs"
SOURCES = {
    PROOF:"b27fca4a51b8079b7fbceca6bdf2f22d478f528dec1542b0fe9a4a9598cfddc6",
    INSTALLED:"dce88d1c67c0f5982c5512b4ae1704427f7ca2c6b82c55629ebdfb0d197e1971",
    DRAFT:"7527fcb2de1f0c51e8b3620e6e004060562ab3b3cf9bcf0a5a7e2e743a3a490d",
    TEMPLATE:"3f14c1ecfc81cd7df54e8c96a7e46883bdcee03e5906767e08cf7340f146875e",
    READER:"f76e737bd548209d17de1c6c13a1d04ae8c32a565033b3467f24b8b3f1d06c36",
    LAB+"ops/Eleventh.md":"cdab59cc4e4d3a91bddbdc03342a4336166a61c4030cbcb6649e331b0129ae5e",
    LAB+"ops/Tenth.md":"3685e0e4eec9c4abcbd766b213412616403154fe72ffe676636508357d61cf7c",
    LAB+"ideas/round47/Review.md":"e88ef621ca7d195bd1f51957ec5d086364c8414a1e86664157eef9f59063f3f2",
    STEPS+"revisit/README.md":"3fac5d4ef32d2736e676d85b8195d6b40a355192c90d49b6796cee5431367f41",
}
DEST = {
    "owners":LAB+"ops/Eleventh.md", "hist0":LAB+"ops/Eleventh.md", "audit":LAB+"ops/Eleventh.md",
    "hist43":LAB+"ops/Tenth.md", "histdaily":LAB+"evidence/round41/Review.md",
    "revisit":STEPS+"revisit/README.md", "proof":STEPS+"window/README.md",
    "charges":LAB+"costs/round43/Review.md", "diagnosis":LAB+"execution/round43/Review.md",
    "case":STEPS+"size/README.md", "handoff":LAB+"evidence/round6/Review.md",
    "growth":"outputs/Pip-Strategies/Growth.html", "plan":"PLAN.md", "work":"TASKS.md",
    **{"hist"+str(i):LAB+f"ideas/round{i}/Review.md" for i in (25,27,29,31,35,37,41,47)},
}


def _need(ok, msg):
    if not ok:
        raise ValueError(msg)


def _read(name):
    pin = PAGE_PIN if name == PAGE else SOURCES[name]
    path = ROOT / name
    _need(path == path.resolve() and path.is_relative_to(ROOT), "unexpected source path")
    raw = path.read_bytes()
    _need(sha256(raw).hexdigest() == pin, "source changed " + name)
    return raw.decode("utf-8")


def _model(html):
    return json.loads(html.split("const model=",1)[1].split(";\nconst get=",1)[0])


def _links(model, template, release):
    origins = (posixpath.dirname(PAGE), STEPS)
    for field, origin in zip(("page", "preview"), origins):
        links = {k:posixpath.relpath(DEST[k], origin) for k in model["links"] if k in DEST}
        _need(set(links) == set(DEST) == set(model["links"]), "link keys differ")
        if field == "page":
            _need(model["links"] == links, "wrong installed link")
        payload = json.dumps(dict(model, links=links), ensure_ascii=False).replace("<", r"\u003c")
        rendered = template.replace("@@MODEL@@", payload).encode("utf-8")
        _need(sha256(rendered).hexdigest() == release[field], "cannot reconstruct " + field)
    for label in ("changeLink", "repeatProof"):
        key = {"changeLink":"audit", "repeatProof":"revisit"}[label]
        _need(f"get('{label}').href=model.links.{key};" in template, "unlinked new control")
    _need("get('method').href=model.links['hist'+ix];" in template
          and "get('rule').value=latest?'47':'0';" in template
          and "get('period').value=latest?'restart':'full';" in template, "shortcut target changed")
    names = set(DEST.values())
    not_pinned = names - release["source"].keys()
    _need(not_pinned == {"PLAN.md","TASKS.md"}, "unexpected missing destination pin")
    return dict(keys=len(DEST), unique=len(names), manifest_pins=len(names)-len(not_pinned),
                mutable_unopened=sorted(not_pinned))


def _matrix(model, reader, draft, installed, release):
    _need(installed["pin"] == release["page"] == PAGE_PIN and draft["pin"] == release["preview"]
          and installed["reader"] == SOURCES[READER]
          and dict(draft, pin=PAGE_PIN) == installed, "draft and installed receipts disagree")
    widths = json.loads(re.search(r"const widths=(\[[0-9,]+\])", reader).group(1))
    _need(widths == installed["widths"] and len(set(widths)) == len(widths) == 14
          and "w>900?1024:890" in reader and "(i===1||i===4)&&[1280,390].includes(w)" in reader,
          "unexpected QA dimensions")
    keys = set(model["history"])
    _need(len(keys) == len(model["order"]) == 11 and keys == set(model["order"])
          == set(model["periods"]) == set(model["cross"])
          and {"hist"+key for key in keys} == {k for k in DEST if k.startswith("hist")},
          "unpaired history, join or period")
    selections = checks = bars = 0
    for key in keys:
        for window, day_count, bar_count in (("full",487,4), ("restart",122,1)):
            batch = model["history"][key][window]
            joint = model["cross"][key][window]
            period = model["periods"][key][window]["bars"]
            n = 40 if key == "0" else 4
            _need(batch["cases"] == joint["n"] == n and batch["days"] == day_count, "history dimensions")
            _need(all(type(joint[x]) is int and 0 <= joint[x] <= n
                      for x in ("both","sale_only","month_only","neither","free"))
                  and sum(joint[x] for x in ("both","sale_only","month_only","neither")) == n
                  and joint["both"] + joint["sale_only"] == batch["counts"]["no_best"]
                  and joint["both"] + joint["month_only"] == batch["counts"]["no_month"],
                  "joint counts differ")
            _need(len(period) == bar_count and all(p["total"] == n and type(p["gain"]) is int
                  and type(p["loss"]) is int and 0 <= p["gain"] <= n - p["loss"] <= n for p in period),
                  "invalid period bars")
            selections += 1
            checks += len(batch["counts"])
            bars += len(period)
    # Each selection runs on steps 2 and 5 at two widths. Other widths do
    # not receive a full cross-product test of every rule and restart.
    runs = 2 * 2
    fees = re.findall(r"for\(const v of (\[[0-9,]+\])\)", reader)
    _need(len(fees) == 2 and "await checkPrice(30000)" in reader, "fee sequence differs")
    charges = 1 + sum(len(json.loads(group)) for group in fees)
    segments = sum(len(model["funnel"][part]) for part in ("all","exact50"))
    expected = dict(selections=selections*runs, joins=selections*runs, periods=bars*runs,
                    checks=checks*runs, coverage=len(widths)*len(model["steps"]),
                    segments=segments*len(widths), charges=charges*len(widths))
    _need(all(type(installed[k]) is int and installed[k] == amount for k,amount in expected.items()),
          "QA counter differs")
    return dict(expected, full_matrix_widths=[390,1280], widths=len(widths),
                dimensions=[[w, 1024 if w > 900 else 890] for w in widths],
                unique_rule_windows=selections, unique_period_rows=bars, unique_criteria=checks)


def proof(model, html):
    if isinstance(html, bytes):
        html = html.decode("utf-8")
    _need(sha256(html.encode("utf-8")).hexdigest() == PAGE_PIN and _model(html) == model, "different page")
    release = json.loads(_read(PROOF))
    for name, pin in SOURCES.items():
        if name not in (PROOF, INSTALLED):
            _need(release["source"][name] == pin, "unlisted evidence")
    saved = {path:_read(path) for path in SOURCES if path != PROOF}
    matrix = _matrix(model, saved[READER], json.loads(saved[DRAFT]), json.loads(saved[INSTALLED]), release)
    destinations = _links(model, saved[TEMPLATE], release)
    _need("[old nine-rule result](Tenth.md)" in saved[DEST["audit"]]
          and "Do the same cases pass both tests?" in saved[DEST["hist43"]]
          and "See how the cases overlap" in saved[TEMPLATE], "review the overlap link again")
    return dict(result="Both page fingerprints and QA matrices agree. No numerical mismatch.",
                issues=["The overlap link opens the ten-rule overview. Use ‘Read the ten-rule overview’ or put the 40-case overlap table there."],
                matrix=matrix, links=destinations)
