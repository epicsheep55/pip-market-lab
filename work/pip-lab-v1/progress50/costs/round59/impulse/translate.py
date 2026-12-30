"""PIP-423. In-memory integrity checks for the closed PIP-415 synthetic set.

Only anonymized integer amounts leave this module. A matching translation is
provisional and unavailable. It cannot become an accepted observation.
"""
import json
from pathlib import Path
from runpy import run_path


FIELDS = {"batch", "id", "principal", "buy_min", "sale_input", "back", "state", "admissible"}
GAPS = ["no_absolute_clocks", "expiry_unreported", "no_provider_status",
        "no_market_and_risk_review", "no_observation_mapping", "no_independent_receipt"]


def _require(condition):
    if not condition:
        raise ValueError("Incomplete or inconsistent synthetic translation")


def _name(value):
    _require(type(value) is str and bool(value) and value == value.strip() and value.isprintable())
    return value


def _amount(text):
    _require(type(text) is str and 0 < len(text) <= 20 and text.isascii()
             and text.isdigit() and text[0] != "0")
    amount = int(text)
    _require(amount < 2**64)
    return amount


def validate(records, expected):
    """Require an exact bijection by batch and local identity, never by amount."""
    _require(type(records) is list and type(expected) is dict and len(records) == len(expected) > 0)
    for key, values in expected.items():
        _require(type(key) is tuple and len(key) == 2 and type(values) is tuple and len(values) == 3)
        _name(key[0])
        _name(key[1])
        _require(tuple(map(_amount, values))[0] == 500_000)
    seen = set()
    result = []
    for row in records:
        _require(type(row) is dict and row.keys() == FIELDS and all(type(k) is str for k in row))
        key = (_name(row["batch"]), _name(row["id"]))
        _require(key in expected and key not in seen)
        seen.add(key)
        _require(type(row["state"]) is str and row["state"] == "provisional"
                 and row["admissible"] is False)
        values = row["principal"], row["buy_min"], row["back"]
        principal, units, back = map(_amount, values)
        _require(values == expected[key] and units == _amount(row["sale_input"]))
        result.append(dict(principal=principal, units=units, back=back))
    _require(seen == expected.keys())
    return result


def _selected(events, candidate, leg):
    index = candidate[leg]
    _require(type(index) is int and 0 <= index < len(events))
    event = events[index]
    _require(event["candidate"] == candidate["id"] and type(event["raw"]) is int)
    body = json.loads(event["body"])
    _require(_amount(body["inAmount"]) == event["raw"])
    _amount(body["otherAmountThreshold"])
    return body["inAmount"], body["otherAmountThreshold"]


def _collect(batch, trace, archive, rows, expected, records):
    """Use only the original selected legs, including when an earlier try existed."""
    _name(batch)
    candidates, events = trace["candidates"], trace["events"]
    _require(len(events) == archive["starts"] and len(candidates) == len(rows))
    original, retained = set(archive["original"]), set(archive["retained"])
    _require(retained <= original and len(retained) == len(archive["retained"]))
    seen, completed, kept = set(), set(), set()
    for candidate, row in zip(candidates, rows, strict=True):
        local = _name(candidate["id"])
        _require(local not in seen)
        seen.add(local)
        _require(candidate["complete"] is (local in original))
        if candidate["complete"]:
            completed.add(local)
        _require(row["kept"] is (local in retained) and row["body_ok"] is row["kept"]
                 and row["admissible"] is False)
        if not row["kept"]:
            reason = "strict_hold" if candidate["complete"] else "not_completed"
            _require(row["state"] == "pair_incomplete" and row["reasons"] == [reason]
                     and "amounts" not in row and "facts" not in row)
            continue
        kept.add(local)
        _require(row["state"] == "provisional" and row["checker_state"] == "unavailable"
                 and row["reasons"] == GAPS)
        principal, buy_min = _selected(events, candidate, "buy")
        sale_input, back = _selected(events, candidate, "sale")
        old = archive["minima"][local]
        _require(principal == "500000" == str(candidate["principal"])
                 and buy_min == sale_input == old["token_units"] == str(candidate["tokens"])
                 and back == old["micro_usdc"] == str(candidate["back"]))
        values = row["amounts"]
        _require(values == {"principal":principal, "units":sale_input, "back":back})
        key = batch, local
        _require(key not in expected)
        expected[key] = principal, buy_min, back
        records.append(dict(batch=batch, id=local, principal=values["principal"], buy_min=buy_min,
                            sale_input=values["units"], back=values["back"], state=row["state"],
                            admissible=row["admissible"]))
    _require(completed == original and kept == retained)
    return len(completed)


def load(exec_dir: Path) -> list[dict[str, int]]:
    """Run only the lead-pinned PIP-415 translation path. No verifier or reports."""
    _require(__debug__)
    source = run_path(str(exec_dir / "recheck.py"))
    archive = source["ARCHIVE"]
    pins = json.loads(source["prior"]("Pins.json"))
    examples = archive["examples"]
    seen, expected, records = set(), {}, []
    completed = 0
    for batch, trace, _ in source["FACTORY"]["examples"]():
        _require(batch in examples and batch in pins and batch not in seen)
        seen.add(batch)
        rows = source["isolated"](trace, pins[batch])
        completed += _collect(batch, trace, examples[batch], rows, expected, records)
    _require(seen == examples.keys() == pins.keys())
    _require(completed == archive["completed_original_pairs"] == 15
             and len(records) == archive["retained"] == 13)
    return validate(records, expected)


def tests():
    """Invented examples only. No source file access."""
    base = dict(batch="a", id="one", principal="500000", buy_min="321", sale_input="321",
                back="480000", state="provisional", admissible=False)
    triple = ("500000", "321", "480000")
    expected = {("a", "one"):triple}
    result = dict(principal=500_000, units=321, back=480_000)
    assert validate([base], expected) == [result]
    other = base | {"batch":"b"}
    assert validate([base, other], expected | {("b", "one"):triple}) == [result, result]

    def event(amount, minimum):
        body = json.dumps({"inAmount":str(amount), "otherAmountThreshold":str(minimum)}).encode()
        return dict(raw=amount, candidate="one", body=body)

    trace = dict(events=[event(500000, 123), event(500000, 321), event(321, 480000)],
                 candidates=[dict(id="one", complete=True, buy=1, sale=2, principal=500000,
                                  tokens=321, back=480000),
                             dict(id="two", complete=False), dict(id="three", complete=True)])
    archive = dict(starts=3, original=["one", "three"], retained=["one"],
                   minima={"one":dict(token_units="321", micro_usdc="480000")})
    kept = dict(kept=True, body_ok=True, admissible=False, state="provisional",
                checker_state="unavailable", reasons=GAPS[:],
                amounts=dict(principal="500000", units="321", back="480000"))
    withheld = dict(kept=False, body_ok=False, admissible=False, state="pair_incomplete")
    rows = [kept, withheld | {"reasons":["not_completed"]}, withheld | {"reasons":["strict_hold"]}]
    found, records = {}, []
    assert _collect("a", trace, archive, rows, found, records) == 2
    assert found == expected and records == [base] and validate(records, found) == [result]

    bad = [(validate, ([], expected)), (validate, ([], {})),
           (validate, ([base, base], expected | {("b", "one"):triple})),
           (validate, ([base], {("a","one"):list(triple)})),
           (validate, ([base], {("a","one"):("500000", "321", "480001")}))]
    for patch in (dict(principal="499999"), dict(buy_min="0321"), dict(sale_input="322"),
                  dict(back="+480000"), dict(back=480000), dict(batch=""), dict(id=" "),
                  dict(state="admitted"), dict(admissible=0), dict(extra=True)):
        bad.append((validate, ([base | patch], expected)))
    for patch in (dict(checker_state="available"), dict(reasons=GAPS[:-1]), dict(kept=False),
                  dict(amounts=kept["amounts"] | {"back":"480001"})):
        bad.append((_collect, ("a", trace, archive, [kept | patch, *rows[1:]], {}, [])))
    wrong = trace | {"candidates":[trace["candidates"][0] | {"buy":0}, *trace["candidates"][1:]]}
    bad.append((_collect, ("a", wrong, archive, rows, {}, [])))
    bad.append((_collect, ("a", trace, archive, [kept, rows[2], rows[1]], {}, [])))
    for fn, args in bad:
        try:
            fn(*args)
        except ValueError:
            continue
        raise AssertionError("Accepted a malformed synthetic case")
    return 4 + len(bad)
