"""Metadata-only first-page audit. No client, clock, article or external state."""
from collections import Counter, defaultdict
from datetime import datetime
import json
import re


PRIMARY = frozenset("AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split())
SEPARATE = frozenset(("TEVA", "SPY", "VNQ"))
LABELS = ("benzinga", "fiscal.ai")
FIELDS = {"id", "source", "created_at", "updated_at", "symbols"}
STAMP = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,9}))?(?:Z|\+00:00)")
DAY_NS = 86_400_000_000_000


def _ns(value):
    m = STAMP.fullmatch(value) if type(value) is str else None
    if not m:
        return None
    try:
        d = datetime.fromisoformat(m[1])
    except ValueError:
        return None
    seconds = (d.toordinal()*24 + d.hour)*3600 + d.minute*60 + d.second
    return (seconds - datetime(1970, 1, 1).toordinal()*86400) * 1_000_000_000 + int((m[2] or "").ljust(9, "0"))


def _source(row):
    label = row.get("source") if type(row) is dict else None
    if label is None or label == "":
        return "absent"
    if type(label) is not str or not re.fullmatch(r"[a-zA-Z0-9.-]{1,30}", label):
        return "malformed"
    return label if label in LABELS else "unfamiliar"


def _tags(symbols):
    if type(symbols) is not list or not 1 <= len(symbols) <= 256:
        return None
    if any(type(s) is not str or not re.fullmatch(r"[A-Z0-9.:-]{1,18}", s) for s in symbols):
        return None
    return tuple(sorted(set(symbols)))


def audit(records, *, seen, asof, more, status="ok"):
    """Summarize the observed page separately from whether it can support selection."""
    receipt, cutoff = _ns(seen), _ns(asof)
    page = type(records) is list and len(records) <= 50
    trusted = bool(page and type(status) is str and status == "ok"
                   and receipt is not None and cutoff is not None and 0 < receipt <= cutoff)
    reasons = set()
    if not page:
        reasons.add("missing_or_oversize")
    if status != "ok":
        reasons.add("unavailable")
    if receipt is None or cutoff is None or not 0 < receipt <= cutoff:
        reasons.add("clock")
    if more is not False:
        reasons.add("continuation_or_unknown")
    if page and len(records) == 50:
        reasons.add("at_limit")
    raw_sources = Counter(_source(r) for r in records) if page else Counter()
    history, quarantined, conflicts = defaultdict(set), set(), set()
    invalid = repeats = 0
    for row in (records if trusted else []):
        ident = row.get("id") if type(row) is dict else None
        if type(ident) is not int or not 0 < ident < 2**63:
            reasons.add("invalid_id")
            invalid += 1
            continue
        source = _source(row)
        created, updated = _ns(row.get("created_at")), _ns(row.get("updated_at"))
        tags = _tags(row.get("symbols"))
        if (set(row) != FIELDS or source not in LABELS or tags is None
                or created is None or updated is None or not 0 < created <= updated <= receipt):
            invalid += 1
            reasons.add("unverified_metadata")
            quarantined.add(ident)
            continue
        revision = source, created, updated, tags
        repeats += int(revision in history[ident])
        history[ident].add(revision)
    active, old, revisions, expired, unrelated = [], 0, 0, 0, 0
    warnings = dict(changed_tags=0, publisher_conflict=0, changed_publication=0, revision_conflict=0)
    for ident, versions in history.items():
        publisher = len({v[0] for v in versions}) > 1
        origin = len({v[1] for v in versions}) > 1
        tie = len({v[2] for v in versions}) != len(versions)
        warnings["publisher_conflict"] += int(publisher)
        warnings["changed_publication"] += int(origin)
        warnings["revision_conflict"] += int(tie)
        if publisher or origin or tie:
            conflicts.add(ident)
            reasons.add("conflicting_id")
        if ident in (conflicts | quarantined):
            continue
        latest = max(versions, key=lambda v: v[2])
        revisions += len(versions) - 1
        warnings["changed_tags"] += int(len({v[3] for v in versions}) > 1)
        if not (set(latest[3]) & (PRIMARY | SEPARATE)):
            unrelated += 1
            continue
        if cutoff - latest[1] > DAY_NS:
            old += 1
            expired += int(receipt - latest[1] <= DAY_NS)
            continue
        active.append(latest)
    coverage = "unknown" if not trusted else "partial" if reasons else "complete"
    counts = Counter(s for *_, tags in active for s in tags if s in PRIMARY)
    separate = Counter(s for *_, tags in active for s in tags if s in SEPARATE)
    observed = sorted(counts)
    remainder = sorted(PRIMARY - counts.keys())
    by_label = Counter(s for s, *_ in active)
    symbol_sources = {s: sorted({source for source, _, _, tags in active if s in tags})
                      for s in sorted(counts.keys() | separate.keys())}
    tracking = {}
    for s in sorted(PRIMARY | SEPARATE):
        n = counts[s] + separate[s]
        state = "observed" if n else "no_observed_hit" if coverage == "complete" else "unknown"
        tracking[s] = dict(role="primary" if s in PRIMARY else "reference", state=state, ids=n,
                           labels=symbol_sources.get(s, []))
    return dict(coverage=coverage, reasons=sorted(reasons), page_rows=len(records) if page else None,
                sources={k: raw_sources[k] for k in (*LABELS, "absent", "malformed", "unfamiliar")},
                records_by_source={k: by_label[k] for k in LABELS}, active_ids=len(active),
                repeats=repeats, superseded=revisions, old_ids=old, invalid_rows=invalid,
                expired_before_quote=expired, unrelated=unrelated, warnings=warnings,
                conflicts=len(conflicts), invalid_ids=len(quarantined), quarantined_ids=len(conflicts | quarantined),
                primary_tag_count=sum(counts.values()), primary_by_symbol=dict(sorted(counts.items())),
                symbol_sources=symbol_sources, other_tags=dict(sorted(separate.items())), tracking=tracking,
                outside_tag_count=sum(len(set(tags)-PRIMARY-SEPARATE) for *_, tags in active),
                observed=observed, selectable=observed if coverage == "complete" else [],
                no_observed_hit=remainder if coverage == "complete" else [],
                unresolved=remainder if coverage != "complete" else [])


def check():
    """All examples here are synthetic. Actual metadata is supplied to audit()."""
    opts = dict(seen="2026-12-30T17:38:59.999999999Z", asof="2026-12-30T17:39:00+00:00", more=False)
    row = dict(id=41, source="fiscal.ai", created_at="2026-12-30T15:00:00Z",
               updated_at="2026-12-30T15:00:00Z", symbols=["AAPL", "MSFT", "SPY", "BRK.B"])
    other = row | dict(id=42, source="benzinga", symbols=["AAPL", "TEVA", "VNQ", "NYSE:ABC"])
    def test(rows, **overrides):
        report = audit(rows, **(opts | overrides))
        assert len(report["tracking"]) == 21 and set(report["tracking"]) == PRIMARY | SEPARATE
        assert set(report["selectable"]) <= PRIMARY
        assert set(report["observed"]) | set(report["no_observed_hit"]) | set(report["unresolved"]) == PRIMARY
        if report["coverage"] != "complete":
            assert not report["selectable"] and not report["no_observed_hit"]
        return report

    empty = test([])
    assert empty["coverage"] == "complete" and len(empty["no_observed_hit"]) == 18
    complete = test([row, other, row])
    assert complete["selectable"] == ["AAPL", "MSFT"] and complete["active_ids"] == 2
    assert complete["primary_tag_count"] == 3 and complete["outside_tag_count"] == 2
    assert complete["records_by_source"] == {"benzinga": 1, "fiscal.ai": 1}
    assert complete["symbol_sources"]["AAPL"] == ["benzinga", "fiscal.ai"]
    assert complete["other_tags"] == {"TEVA": 1, "SPY": 1, "VNQ": 1} and complete["repeats"] == 1
    assert complete["tracking"]["SPY"] == dict(role="reference", state="observed", ids=1, labels=["fiscal.ai"])
    nohit = test([row | dict(symbols=["BRK.B", "VNQ", "0001.HK"])])
    assert not nohit["observed"] and nohit["tracking"]["AAPL"]["state"] == "no_observed_hit"
    assert nohit["tracking"]["VNQ"]["state"] == "observed"
    unrelated = test([row | dict(symbols=["0001.HK", "NYSE:ABC"])])
    assert unrelated["unrelated"] == 1 and unrelated["active_ids"] == 0
    latest = row | dict(symbols=["GOOG","GOOGL"], updated_at="2026-12-30T15:00:00.000000001Z")
    changed = test([latest, other, row])
    assert changed == test([row, other, latest]) and changed["superseded"] == 1
    assert changed["selectable"] == ["AAPL","GOOG","GOOGL"] and "SPY" not in changed["other_tags"]
    assert test([row | dict(updated_at=opts["seen"])])["selectable"] == ["AAPL", "MSFT"]
    boundary = row | dict(created_at="2026-12-29T17:39:00.000000000Z")
    assert test([boundary])["active_ids"] == 1
    aged = test([row | dict(created_at="2026-12-29T17:38:59.999999999Z")])
    assert aged["active_ids"] == 0 and aged["old_ids"] == 1
    assert test([row | dict(created_at="2026-12-29T10:00:00Z", updated_at=opts["seen"])])["old_ids"] == 1

    labels = {"absent": [None, ""], "unfamiliar": ["Fiscal.ai", "Benzinga", "other"],
              "malformed": [[], False, 7, "fiscal.ai ", " benzinga", "a"*31]}
    for group, values in labels.items():
        for value in values:
            report = test([row, other, row | dict(source=value)])
            assert report["coverage"] == "partial" and report["sources"][group] == 1
            assert report["observed"] == ["AAPL"] and report["quarantined_ids"] == 1
    absent = test([{k:v for k,v in row.items() if k != "source"}])
    assert absent["sources"]["absent"] == 1 and absent["coverage"] == "partial"
    for edit in (dict(source="benzinga"), dict(symbols=["NVDA"]),
                 dict(created_at="2026-12-30T14:00:00Z")):
        r = test([row, row | edit])
        assert r["coverage"] == "partial" and not r["observed"] and r["conflicts"] == 1
    for bad_id in (0, -1, 41.0, True, "41", None, [], 2**63):
        assert test([row | dict(id=bad_id)])["coverage"] == "partial"
    for bad in (dict(created_at="2026-12-30T15:00:00.000000001Z"), dict(updated_at=opts["asof"]),
                dict(updated_at="2026-12-30T15:00:00"), dict(updated_at="2026-12-30T15:00:00.0000000000Z"),
                dict(updated_at="2026-02-30T15:00:00Z"), dict(symbols="AAPL"), dict(symbols=["aapl"]),
                dict(symbols=["AAPL","BTC/USD"]), dict(symbols=["A"*19]), dict(symbols=["AAPL"]*257)):
        assert test([row | bad])["coverage"] == "partial"
    upper = test([row | dict(id=2**63-1, symbols=["AAPL"]*255 + ["A"*18])])
    assert upper["coverage"] == "complete" and upper["primary_tag_count"] == 1
    assert upper["outside_tag_count"] == 1
    outside_conflict = test([row, row | dict(symbols=["AAPL", "MSFT", "SPY", "BRK-B"])])
    assert outside_conflict["conflicts"] == 1 and not outside_conflict["observed"]
    for more in (True, None, "false", 0):
        partial = test([row], more=more)
        assert partial["coverage"] == "partial" and partial["observed"] == ["AAPL","MSFT"]
        assert partial["tracking"]["NVDA"]["state"] == "unknown"
    records = [row | dict(id=n) for n in range(1,52)]
    assert test(records[:49])["coverage"] == "complete"
    assert test(records[:50])["coverage"] == "partial" and test(records)["coverage"] == "unknown"
    for options in (dict(status="timeout"), dict(status=None), dict(asof="2026-12-30T17:00:00Z"), dict(seen=None)):
        assert test([row], **options)["coverage"] == "unknown"
    assert test(None)["coverage"] == "unknown"
    assert test([row | dict(symbols=[])])["coverage"] == "partial"
    return dict(synthetic=True, primary=len(PRIMARY), reference=len(SEPARATE), accepted_labels=list(LABELS),
                label_controls=1+sum(map(len, labels.values())), conflicting_controls=4,
                complete_example=dict(active_ids=complete["active_ids"], tag_pairs=complete["primary_tag_count"],
                                      observed=complete["observed"], reference=sorted(complete["other_tags"])),
                page_50="partial", page_missing="unknown", cutoff_precision="nanoseconds")


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
