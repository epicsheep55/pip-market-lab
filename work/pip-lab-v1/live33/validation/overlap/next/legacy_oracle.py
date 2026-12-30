"""Strict legacy compatibility cases. The valid label set is enumerated, not parsed."""
from pathlib import Path
import runpy


TEAM = Path(__file__).resolve().parents[2]
FIXTURE = runpy.run_path(str(TEAM / "matrix.py"))
NOW = FIXTURE["NOW"]
SUFFIX = " · two-way quote"
POSITIVE = {f"{n}/{d} USD marks" for d in range(1, 11) for n in range(1, d+1)}
WITH_QUOTE = {s + SUFFIX for s in POSITIVE}
OK = "2/5 USD marks" + SUFFIX
MISSING = object()


def sample(label=OK, *, row=None, at=NOW-1, monitor=MISSING, **status):
    legacy = dict(cycle=8, source="live", at=NOW-2)
    if row is not None:
        legacy.update(row)
    state = FIXTURE["status"]([legacy], at=at, sources={"Jupiter": label})
    state.update(status)
    if monitor is not MISSING:
        state["quote_monitor"] = monitor
    return state


def cases():
    # Complete boundary grid. Positive marks and a recognized suffix are independent.
    for den in range(12):
        for num in range(12):
            for i, suffix in enumerate(("", SUFFIX)):
                text = f"{num}/{den} USD marks{suffix}"
                yield (f"grid_{num}_{den}_{i}", sample(text),
                       (text in POSITIVE or text in WITH_QUOTE, text in WITH_QUOTE))
    malformed = (
        "", "USD marks", "two-way quote", " · two-way quote", "unavailable" + SUFFIX,
        "waiting for finalized slot" + SUFFIX, "2/5 USD marks · two-way quotes",
        OK + SUFFIX, OK + " rejected", OK + "\n", "\n" + OK, OK + " ", " " + OK,
        OK + "\x00", "02/5 USD marks", "2/05 USD marks", "+2/5 USD marks",
        "-2/5 USD marks", "2.0/5 USD marks", "2e0/5 USD marks", "2/5.0 USD marks",
        "2 /5 USD marks", "2/5  USD marks", "2/5 USD mark", "2/5 usd marks",
        "2/5 USD marks / two-way quote", "2/5 USD marks· two-way quote",
        "2/5 USD marks · two‐way quote", "2/5 USD marks · Two-way quote",
        "２/５ USD marks", "٢/٥ USD marks", "2/5\u00a0USD marks", "2/5 USD marks\u200b",
        "2/5 USD marks\t" + SUFFIX, "02/5 USD marks" + SUFFIX,
        "2/05 USD marks" + SUFFIX, "２/５ USD marks" + SUFFIX,
        "9" * 5000 + "/5 USD marks" + SUFFIX, None, True, False, 25, 2.5, [OK], {"label": OK},
    )
    for index, item in enumerate(malformed):
        yield f"malformed_{index}", sample(item), (False, False)
    for name, row in (
        ("wrong_source", {"source": "mock"}), ("wrong_cycle", {"cycle": 7}),
        ("after_publication", {"at": NOW}), ("too_old", {"at": NOW-61}),
        ("missing_time", {"at": None}), ("text_time", {"at": str(NOW-2)}),
        ("explicit_skip", {"quote_status": "Quote skipped after a failed safety check"}),
        ("explicit_reject", {"quote_status": "entry no public Jupiter quote (HTTP 400)"}),
        ("empty_status", {"quote_status": ""}), ("null_status", {"quote_status": None}),
        ("not_covered", {"quote_coverage": False}), ("null_coverage", {"quote_coverage": None}),
        ("explicit_coverage", {"quote_coverage": True}),
    ):
        yield "row_" + name, sample(row=row), (True, False)
    yield "no_row", sample(scans=[]), (True, False)
    yield "exactly_sixty", sample(row={"at": NOW-60}, at=NOW-60), (True, True)
    yield "sixty_plus_fraction", sample(row={"at": NOW-60.125}, at=NOW-60.125), (True, False)
    yield "old_status", sample(row={"at": NOW-136}, at=NOW-136), (False, False)
    yield "wrong_process", sample(run_id="unlinked"), (False, False)
    yield "wrong_provider", sample(sources={"NotJupiter": OK}), (False, False)
    # Any monitor key disables recovery from older text, even when the object is invalid.
    zero = dict(cycle=8, at=NOW-1, skipped=1, requested=0, failed=0, complete=0, fresh_until=0)
    checked = dict(zero, skipped=0, requested=1, complete=1, fresh_until=NOW+40)
    for name, obj in (
        ("null", None), ("empty", {}), ("wrong_type", []), ("false", False),
        ("incomplete", {"cycle": 8}), ("skip", zero),
        ("failed", dict(zero, skipped=0, requested=1, failed=1)),
        ("expired", dict(checked, fresh_until=NOW-1)),
        ("wrong_cycle", dict(checked, cycle=7)), ("wrong_time", dict(checked, at=NOW-2)),
    ):
        yield "monitor_" + name, sample(monitor=obj), (True, False)
    verified = dict(quote_coverage=True, quote_status="Two-way quote checked")
    for index, label in enumerate(("0/5 USD marks", "unavailable", None, "bad" + SUFFIX)):
        yield f"verified_{index}", sample(label, row=verified, monitor=checked), (False, True)


def evaluate(env):
    outcomes = []
    for name, status, expected in cases():
        report = FIXTURE["report"](env, status)
        got = tuple(report[k] for k in ("jupiter_recent_prices", "jupiter_recent_quotes"))
        if any(type(item) is not bool for item in got):
            raise AssertionError((name, "boolean flags required"))
        outcomes.append((name, expected, got))
    return outcomes


def verify(env):
    results = evaluate(env)
    errors = [r for r in results if r[1] != r[2]]
    if errors or len({r[0] for r in results}) != len(results):
        raise AssertionError((len(errors), errors[:10]))
    return len(results)


if __name__ == "__main__":
    results = evaluate(FIXTURE["reader"]())
    print("Original reader comparison", len(results), "states,",
          sum(expected != got for _, expected, got in results), "differences")
