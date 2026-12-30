"""Check saved controls offline. Never invoke the paper reader or request observations."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
ENTRY = HERE.parents[1] / "operator" / "paper" / "Entry.json"
OBSERVED = HERE / "Observed.json"


def controls():
    if not __debug__:
        raise RuntimeError("Use Python without optimization.")
    owners = json.loads((HERE/"Owners.json").read_bytes())
    assert len(owners) == len({r["task"] for r in owners}) == 3
    assert all((HERE/r["file"]).is_file() for r in owners)
    tests = ("lead.py","barriers/check.py","barriers/mixed.py","critic/check.py","evidence.py")
    return dict(synthetic_only=True, research_only=True, orders=0,
                results={name:run_path(str(HERE/name))["check"]() for name in tests})


def retained():
    """Only operator-sanitized, local entry metadata. No read of any exit."""
    if not ENTRY.is_file() or not 2 <= ENTRY.stat().st_size <= 2_000_000:
        raise ValueError("No bounded local entry receipt")
    raw = ENTRY.read_bytes()
    report = run_path(str(HERE/"evidence.py"))["summarize"](raw)
    comparison = run_path(str(HERE/"selection.py"))["verify_snapshot"](raw)
    return dict(packet_sha256=sha256(raw).hexdigest(), news=report, comparison=comparison)


def check():
    actual = controls()
    assert actual == json.loads((HERE/"Synthetic.json").read_bytes())
    if not OBSERVED.exists():
        return dict(controls="passed", observed="not_attested", orders=0)
    pin = json.loads(OBSERVED.read_bytes())
    assert retained() == pin
    news = pin["news"]
    recount = run_path(str(HERE/"critic"/"actual.py"))["check"]()
    assert recount["permutations"] == 40320 and recount["articles"] == news["within_24h"]
    assert recount["tags"] == {s:v for s,v in news["mentions"].items() if v}
    assert recount["receipt_gap_ns"] == pin["comparison"]["news_to_quote_ns"]
    assert recount["min_age_at_quote_ns"] == pin["comparison"]["min_publication_age_ns"]
    assert recount["max_age_at_quote_ns"] == pin["comparison"]["max_publication_age_ns"]
    return dict(controls="passed", observed=news["coverage"], orders=0,
                observed_ids=news.get("within_24h"), selectable=len(news["selectable"]))


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True, allow_nan=False))
