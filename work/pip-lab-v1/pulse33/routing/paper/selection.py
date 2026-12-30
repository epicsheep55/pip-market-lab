"""Compare independently counted metadata against the pinned opening selection."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "operator" / "paper"
ENTRY_SHA = "eafc7dce88e505e5bc7503057a352386628a2a67bfddb410e6d5f6d6efee2379"
SELECTION_SHA = "299545453c6ecaeaf7c8c16792bfabc91c87d2e9851aa9afd9c37ffd67b324c7"


def verify_snapshot(raw):
    if not __debug__:
        raise RuntimeError("Do not disable receipt checks.")
    assert sha256(raw).hexdigest() == ENTRY_SHA
    api = run_path(str(HERE / "evidence.py"))
    n = api["summarize"](raw)
    assert n["independent_agreement"] and n["envelope_valid"] and n["coverage"]=="complete"
    entry = json.loads(raw)
    rows = entry["news_page"]["news"]
    ns = api["ENTRY"]["ns"]
    intervals = sorted(ns(n["quote_seen"])-ns(r["created_at"]) for r in rows)
    assert len(rows) == len({r["id"] for r in rows}) == n["within_24h"] == 8
    assert all(r["source"] == "fiscal.ai" and r["created_at"] == r["updated_at"] for r in rows)
    assert 0 <= intervals[0] <= intervals[-1] <= 86_400_000_000_000
    assert n["source_counts"] == {"fiscal.ai":8,"benzinga":0}
    assert n["exact_repeats"] == n["superseded"] == n["conflict_ids"] == n["invalid_ids"] == 0
    assert n["omitted"] == n["older"] == n["unrelated"] == n["review_mentions"] == 0
    after_open = sorted(s for r in rows if ns(r["created_at"]) >= ns("2026-12-30T14:30:00Z")
                        for s in n["mentions"] if s in r["symbols"])
    assert after_open == ["MSFT"]
    # Inspect the operator result only after both metadata passes are complete.
    body = (SOURCE / "Selection.json").read_bytes()
    assert sha256(body).hexdigest() == SELECTION_SHA
    chosen = json.loads(body)
    assert chosen["research_only"] is True and chosen["orders"] == 0 and chosen["mode"] == "entry"
    assert chosen["observation_sha256"] == n["packet_sha256"] == ENTRY_SHA
    assert chosen["seen"] == n["quote_seen"]
    independent = dict(received=n["received"], observed=n["within_24h"], tags=n["mentions"],
                       complete_page=not n["partial"], omitted=n["omitted"],
                       publishers={k:v for k,v in n["source_counts"].items() if v},
                       invalid_ids=0, duplicate_revisions=n["exact_repeats"],
                       older=n["older"], unrelated=n["unrelated"])
    assert chosen["news"] == independent
    # Use the published order, without interpreting quote prices or assuming fills.
    passing = chosen["passed"]
    assert len(set(passing)) == len(passing) == 5
    assert set(passing) == {r["symbol"] for r in chosen["rows"] if r["accepted"] is True}
    eligible = [s for s in passing if s in n["selectable"]]
    assert eligible == ["AAPL","NVDA","AMZN","MSFT"]
    assert "GOOG" in n["selectable"] and "GOOGL" not in n["selectable"]
    assert "GOOGL" in passing and "GOOG" not in passing
    assert chosen["picks"] == {"all":passing[0], "tagged":eligible[0]} == {"all":"AAPL","tagged":"AAPL"}
    return dict(selection_sha256=SELECTION_SHA, matching_news_fields=True,
                tags_checked=len(n["mentions"]), primary_with_hits=len(n["selectable"]),
                observed_quote_passes=len(passing), tagged_in_operator_order=eligible,
                overlapping_selections=eligible[0], prices_recomputed=False,
                min_publication_age_ns=intervals[0], max_publication_age_ns=intervals[-1],
                news_to_quote_ns=ns(n["quote_seen"])-ns(n["news_seen"]),
                since_us_open=after_open)
