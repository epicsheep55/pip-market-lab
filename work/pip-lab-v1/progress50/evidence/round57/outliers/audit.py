"""Compare the two archived displays with the sealed summary of intended 50¢ reviews."""
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[6]
P = "work/pip-lab-v1/progress50/"
SOURCES = {
    P+"execution/round55/Review.md":"faf8b142c37bbd68cbca13d22ed4a2a08b1d54a00d9b63b5dfcd633682df1b2c",
    P+"evidence/round52/Result.json":"547ce831736126281967742755f5b46c5c731b2da230993513baee5708243781",
    P+"steps/grouping/README.md":"d63176ef164365d7a2a1fa7b58000574a4d31c0b97802e32c06ac5fd043f5b3d",
}


def _read(name):
    key = P+name
    raw = (ROOT/key).read_bytes()
    if sha256(raw).hexdigest()!=SOURCES[key]:
        raise ValueError("Sealed summary changed")
    return raw.decode("utf-8")


def _counts():
    # Use only the qualification summary. Do not enumerate readings or model records.
    q = json.loads(_read("evidence/round52/Result.json"))["qualification"]
    subset = q["exact50"]
    source = _read("execution/round55/Review.md")
    grouping = _read("steps/grouping/README.md")
    for title,key in (("Reviews","rows"),("Verified market","verified"),
                      ("Also passed Migration and Rug Guard","preliminary"),
                      ("Both risk approvals","both_risk"),("Usable price pairs","usable")):
        if f"| {title} | {q['all'][key]} | {subset[key]} |" not in grouping:
            raise ValueError("Window count disagreement")
    def cells(title):
        row, = [s for s in source.splitlines() if s.startswith("| "+title+" |")]
        return tuple(int(n) for n in row.strip("|").split("|")[1:])
    n, markets, unavailable, buy, sale, usable = cells("Intended 50¢")
    passed, markets_passed, unpriced, b, s, pairs = cells("Preliminary at 50¢")
    if ((n,markets,passed,usable) != tuple(subset[k] for k in ("rows","markets","preliminary","usable"))
            or (b,s,pairs,unpriced)!=(buy,sale,usable,0)
            or n != unavailable+buy+sale+usable or n != subset["verified"]
            or n-markets != subset["repetitions"]):
        raise ValueError("Size-specific totals disagree")
    if ("Fifteen stopped on safety and one lacked a verified recent sale in the market." not in source
            or "All three reported excessive buy impact and explicitly skipped the sale." not in source
            or unavailable != 15+1 or buy != passed or sale != 0):
        raise ValueError("Review categories changed")
    return dict(all_reviews=q["all"]["rows"],all_preliminary=q["all"]["preliminary"],
                reviews_50=n,markets_50=markets,repeats_50=subset["repetitions"],
                matched_50=subset["verified"],safety_50=15,missing_recent_sale_50=1,
                preliminary_50=passed,preliminary_markets_50=markets_passed,
                buy_impact_50=buy,skipped_sale_50=buy,sale_impact_50=sale,
                usable_50=usable,both_risk_50=subset["both_risk"])


def proof(roadmap_html,scan_html):
    """Check display phrases only. No page scripts run and no scan payload is consulted."""
    result = _counts()
    model,_ = json.JSONDecoder().raw_decode(roadmap_html.split("const model=",1)[1])
    observation = model["steps"][0]["observation"]
    issues = []
    if (f"{result['all_preliminary']} of {result['all_reviews']} passed Migration and Rug Guard" not in observation
            or "None had both risk approvals or usable prices" not in observation
            or "All three preliminary 50¢ checks stopped at buy impact above 1%" not in observation):
        issues.append("Check the two populations. Eight of 60 passed the preliminary checks overall. "
                      "At 50¢ three of 19 passed, and all three stopped on buy impact.")
    if "19" not in observation:
        issues.append("Roadmap leaves out the 50¢ denominator. Suggested wording is “Of 19 checks at 50¢, "
                      "15 stopped on safety and one lacked a verified recent market sale. The remaining "
                      "three exceeded 1% buy impact. Each skipped the sale quote.”")
    # Examine only rendering instructions. The inline packet may contain original observations.
    code = "\n".join(s for s in scan_html.splitlines() if "const packet=" not in s)
    plain = ("replaceAll('_',' ')" in code and "title(r.quote_reason)" in code
             and "title(r.macro_reason)" in code)
    if plain and not re.search(r"verified recent (?:market )?sale|recent market activity",code,re.I):
        issues.append("ScanReview converts reason codes to generic words. Clarify “No sale” as "
                      "“No verified recent market sale” and “Impact” for these three checks as "
                      "“Buy impact above 1% · sale quote skipped”. Neither establishes a failed sale.")
    result["generic_reason_labels"] = plain
    result["scope"] = "Three buy refusals are three of 19 checks at 50¢ and all three preliminary passes. The skipped sales are those same checks."
    return dict(result=result,issues=issues)
