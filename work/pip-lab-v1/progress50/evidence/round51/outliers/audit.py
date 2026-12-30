"""Static check of the two published sample summaries. No observations are read."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[6]
P = "work/pip-lab-v1/progress50/"
PAGE = "38504e8bc0328dea0d68b115846da6514d88b9b169510eaec0751b3987f8c109"
MANIFEST = P+"steps/Proof-38504e8bc032.json"
SOURCES = {
    P+"steps/OutcomeReview.json":"f3546dc849202a885986fc56e68b4b68f98b3f3982ba6e51c6fe9af2b117b914",
    P+"steps/revisit/Agreement.json":"0fbb86de5379c2964b6d091abf34f4f743878b7f29ada810daa8155e96e5a378",
    P+"steps/revisit/README.md":"3fac5d4ef32d2736e676d85b8195d6b40a355192c90d49b6796cee5431367f41",
    P+"evidence/round46/Review.md":"85c0e433524345289b1fce4e28b58d3fed672025a967267299dd51138992333e",
    P+"steps/window/README.md":"8966129291f60d29f3233d2c2541c68e00deb1668e080f2feef85ec6433868c7",
}


def _require(ok):
    if not ok:
        raise ValueError("Published summary evidence does not agree")


def _summaries():
    raw = (ROOT/MANIFEST).read_bytes()
    _require(sha256(raw).hexdigest()=="b27fca4a51b8079b7fbceca6bdf2f22d478f528dec1542b0fe9a4a9598cfddc6")
    seal = json.loads(raw)
    _require(seal["page"]==PAGE)
    docs = {}
    for path, pin in SOURCES.items():
        data = (ROOT/path).read_bytes()
        _require(sha256(data).hexdigest()==pin==seal["source"][path])
        docs[path.removeprefix(P)] = json.loads(data) if path.endswith(".json") else data.decode()
    outcome = docs["steps/OutcomeReview.json"]
    _require(all(outcome["verified"][name]==SOURCES[P+name] for name in docs
                 if name!="steps/OutcomeReview.json"))
    return docs


def proof(model,html):
    docs = _summaries()
    outcome = docs["steps/OutcomeReview.json"]
    prior = docs["steps/window/README.md"]
    summary = docs["steps/revisit/README.md"]
    review = docs["evidence/round46/Review.md"]
    sealed = docs["steps/revisit/Agreement.json"]
    _require(sealed["review"]==SOURCES[P+"evidence/round46/Review.md"])
    _require("29 December 2026 UTC" in prior and "23:23 to 23:53 UTC" in prior
             and "30 December 2026" in summary and "00:10–00:25 UTC" in summary)
    _require("for strictly less than 120 seconds" in summary
             and "Hidden reviews cannot restart the timer" in summary
             and "The other hidden preliminary pass repeated an earlier pass" in review)
    scenario = sealed["scenario"]
    counts = scenario["totals"]
    original, kept, hidden = (counts[k] for k in ("all","retained","hidden"))
    overlap = scenario["overlap"]
    _require(scenario["reject"] is True and sealed["applied"] is False and sealed["first"] is None)
    _require(original["rows"]==original["veto"]==kept["rows"]+hidden["rows"]==90
             and original["both_risk"]==original["usable"]==sealed["verified_trades"]==0
             and hidden["rows"]==32 and hidden["preliminary"]==2 and scenario["hidden_changes"]==3
             and len(scenario["losses"]["first_preliminary"])==1)
    _require(overlap["hidden_seconds"]==overlap["mixed_seconds"]==24
             and overlap["hidden_only_seconds"]==0)
    delay = re.search(r"([0-9]+\.[0-9]+) seconds after the retained veto",review).group(1)
    _require(delay in summary and "All six encountered an impact warning" in review)
    prior_rows = [int(n) for n in re.findall(r"^\| [^|]+ \| (\d+) \| \d+ \|$",prior,re.M)]
    _require(prior_rows==[179,144,37,18,1,0] and "original cost veto remains" in prior)
    earlier = prior_rows[:3]+prior_rows[-2:]
    issues = []
    observed = model["steps"][0]["observation"]
    recent = html.partition('<details id="recentRecall">')[2].partition("</details>")[0]
    glance = [int(n) for n in re.findall(r"<span><b>(\d+)</b>",recent)]
    expected = [original[k] for k in ("rows","market","preliminary","usable")]
    if glance != expected or observed != outcome["notes"][0]:
        issues.append("The latest sample should show 90 reviews, 76 market matches, six preliminary passes and zero usable pairs.")
    if (model["funnel"]["all"] != earlier or "29 Dec · 30 min" not in html or "30 Dec" not in recent
            or model["links"]["proof"] != "../../"+P+outcome["sample"]
            or model["links"]["revisit"] != "../../"+P+"steps/revisit/README.md"):
        issues.append("Keep the 29 December 30-minute case and the 30 December 15-minute case separate, including their links.")
    if not all(term in recent for term in ("15 minutes", "two-minute", f"hidden {hidden['rows']} reviews",
                                          f"{round(Decimal(delay))} seconds", "delay was rejected")):
        issues.append("The rejected two-minute replay hid 32 reviews. The first preliminary improvement came after about 38 seconds.")
    if "risk approval followed" in observed or "passed the first screen" in observed:
        issues.append("Replace the latest note with “On 30 Dec, 00:10–00:25 UTC, 76 of 90 reviews matched "
                      "a market. Six passed Migration and Rug Guard. All six had impact warnings. "
                      "None had usable prices or both risk approvals. The 30-minute example below is from 29 Dec.”")
    if "market improved" in recent or "after each veto" in recent:
        issues.append("Replace the delay description with “Waiting two minutes after a retained veto for "
                      "the same market and amount would have hidden 32 reviews. A 50¢ check first passed "
                      "Migration and Rug Guard after about 38 seconds. It still showed an impact warning. "
                      "We rejected the delay. The replay cannot establish time saved.”")
    return dict(result=dict(earlier=earlier, latest=expected, all_vetoes=original["veto"],
                   both_risk_approvals=original["both_risk"], retained=kept["rows"], hidden=hidden["rows"],
                   changes_hidden=scenario["hidden_changes"], preliminary_hidden=hidden["preliminary"],
                   first_preliminary_hidden=len(scenario["losses"]["first_preliminary"]),
                   elapsed_seconds=delay, hidden_seconds=overlap["hidden_seconds"],
                   also_retained_seconds=overlap["mixed_seconds"], delay_applied=sealed["applied"],
                   time_saved=None, price_improvement=None),issues=issues)
