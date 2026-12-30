"""Isolated synthetic challenge. No observed records enter these checks."""
from copy import deepcopy
from decimal import Decimal, localcontext
from hashlib import sha256
from itertools import permutations, product
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
F = run_path(str(HERE / "inputs.py"))
row, tel_aviv, require = (F[k] for k in ("row", "tel_aviv", "require"))
CASES = dict(F["case_sets"]())


def packed(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False)


def result_key(rows, output):
    fields = (
        "country", "venue", "symbol", "scope", "listing_id", "security_id", "issuer_id",
        "issues", "price_conflict", "identity_conflict", "dual_listed",
        "duplicate", "price_usable", "prior_usable", "prior_conflict",
    )
    return sorted(packed([raw, [out[k] for k in fields]]) for raw, out in zip(rows, output, strict=True))


def permutations_check(resolve, canonical, cases):
    checks = 0
    results = {}
    for label, rows in cases.items():
        expected = None
        for indexes in permutations(range(len(rows))):
            inputs = [deepcopy(rows[i]) for i in indexes]
            before = deepcopy(inputs)
            actual = resolve(inputs)
            require(len(inputs) == len(actual) and inputs == before, label + " mutation")
            for raw, item in zip(inputs, actual, strict=True):
                own = canonical(raw)
                require(all(own[k] == item[k] for k in ("country", "venue", "symbol", "listing_id")),
                        label + " order")
                require(not item["prior_usable"] or item["price_usable"], label + " prior without price")
                require(not (item["price_conflict"] or item["identity_conflict"]) or not item["price_usable"],
                        label + " conflict usable")
            observed = result_key(before, actual)
            if expected is None:
                expected = observed
                results[label] = actual
            require(observed == expected, label + " order dependent")
            checks += 1
    require(resolve([]) == [], "empty input")
    return checks, results


def identities(canonical, resolve):
    fields = product(("US", "IL"), ("XNAS", "XNYS", "XTAE"),
                     ("LAB.A", "LAB-A", "LABA", "LAB", "123", "0123"))
    keys, mismatches = [], 0
    for c, v, s in fields:
        listing = row(country=c, venue=v, symbol=s)
        key = canonical(listing)["listing_id"]
        if (c == "IL") != (v == "XTAE"):
            require(not key and not resolve([listing])[0]["price_usable"], "market/MIC mismatch")
            mismatches += 1
        else:
            keys.append(key)
    require(len(keys) == mismatches == 18, "country matrix")
    require(all(keys) and len(set(keys)) == len(keys), "listing collision")
    for k in ("country", "venue", "symbol"):
        for bad in (None, False, 123, " ", []):
            result = resolve([row(**{k: bad}), tel_aviv()])
            require(not result[0]["price_usable"] and not any(o["dual_listed"] for o in result),
                    "incomplete listing " + k)
    require(not canonical(row(issuer_id="123"))["issuer_id"], "unqualified issuer")
    require(not canonical(row(issuer_id=None))["issuer_id"], "invented issuer")
    require(canonical(row())["issuer_id"] != canonical(row(issuer_id="other:issuer1"))["issuer_id"],
            "namespace dropped")
    bad = [None, 123, False, [], {}, "", F["ISSUE_A"], F["A"] + "0", F["A"][1:],
           "U$" + F["A"][2:], "Ｕ" + F["A"][1:], "Uſ" + F["A"][2:], F["A"][:-1] + "６"]
    for code in (F["A"], F["B"], F["C"]):
        require(F["valid_isin"](code), "fixture ISIN checksum")
        for digit in "0123456789":
            if digit != code[-1]:
                bad.append(code[:-1] + digit)
        correct = resolve([row(isin=code), tel_aviv(isin=code)])
        require(all(o["dual_listed"] for o in correct), "valid matching ISIN")
    for code in bad:
        require(not F["valid_isin"](code), "case accidentally valid")
        pair = resolve([row(isin=code, cusip=F["ISSUE_A"]), tel_aviv(isin=code, cusip=F["ISSUE_A"])])
        require(not any(o["dual_listed"] for o in pair), "invalid identifier linked")
    require(F["valid_isin"](F["BAD_INNER"]) and F["BAD_INNER"][2:11] != F["ISSUE_A"], "inner control")
    inner = resolve([row(isin=F["BAD_INNER"]), tel_aviv(isin=F["BAD_INNER"])])
    return dict(listing_keys=len(keys), country_mic_mismatch=mismatches, incomplete_rows=15,
                absent_or_malformed_isin=len(bad),
                outer_only_link=all(o["dual_listed"] for o in inner))


def alias_controls(canonical, resolve):
    samples = ("A/B", "A%2FB", "A:B", "A%3AB", "A B", "A%20B", "A.B", "A-B", "AB")
    symbols = {canonical(row(symbol=s))["listing_id"] for s in samples}
    require(all(symbols) and len(symbols) == len(samples), "punctuation collision")
    aliases = (
        [row(venue="NASDAQ"), row(venue="XNAS")],
        [row(venue="New York Stock Exchange"), row(venue="XNYS")],
        [tel_aviv(venue="TASE"), tel_aviv(venue="XTAE")],
    )
    for inputs in aliases:
        out = resolve(inputs)
        require(out[0]["listing_id"] == out[1]["listing_id"] and out[0]["listing_id"]
                and not any(o["dual_listed"] for o in out), "alias conflict")
    for candidate in (row(source="openfigi_xtae"), tel_aviv(source="us_directory")):
        out = resolve([candidate])[0]
        require(not out["listing_id"] and not out["price_usable"], "misplaced scoped source")
    for invalid in ("sec:cik:0000000000", "sec:cik:123", "sec:123", "issuer", "iss:", [], 42):
        out = resolve([row(issuer_id=invalid)])[0]
        require(not out["issuer_id"] and not out["price_usable"], "malformed issuer")
    return dict(escaped_symbols=len(samples), aliases=len(aliases))


def bridges(resolve):
    """Exhaust four identifier choices for each of two sources on each of two markets."""
    labels = (F["A"], F["B"], None, F["wrong_digit"](F["A"]))
    tested = supported = ambiguous = naive = 0
    for choices in product(labels, repeat=4):
        rows = [maker(source=source, isin=identifier)
                for (maker, source), identifier in zip(
                    product((row, tel_aviv), ("proofalpha", "proofbeta")), choices, strict=True)]
        output = resolve(rows)
        sides = [{code for code in pair if F["valid_isin"](code)}
                 for pair in (choices[:2], choices[2:])]
        certain = sides[0] == sides[1] and len(sides[0]) == 1
        naive += bool(sides[0] & sides[1])
        if certain:
            for index, code in enumerate(choices):
                if F["valid_isin"](code):
                    require(output[index]["dual_listed"], "lost supported dual")
            supported += 1
        else:
            require(not any(o["dual_listed"] for o in output), "unsupported dual")
        if any(len(side) > 1 for side in sides):
            ambiguous += 1
            for index, out in enumerate(output):
                if len(sides[index // 2]) > 1:
                    require(out["identity_conflict"] and not out["price_usable"], "ambiguous identity")
        tested += 1
    require((tested, supported, ambiguous, naive) == (256, 50, 60, 94), "oracle changed")
    return dict(matrices=tested, matrix_supported=supported, matrix_conflicted=ambiguous,
                naive_excess=naive - supported)


def price_mutations(resolve):
    marks = (None, True, False, 1, 0.1, Decimal("100"), {}, [], "", "0", "0.000", "-1", "+1",
             "1e99", "1e-99", "NaN", "Infinity", "-Infinity", ".25", "5.", "1_000",
             "100.00x", "١.٥", "１.２", "12,000")
    events = {
        "asof": (None, False, [], {}, 20261229, "", "2026-02-29", "20261229", "2026-12-29T00:00:00Z"),
        "price_kind": (None, False, [], {}, "", "none", "holding", "reference", "close_delayed"),
        "currency": (None, False, [], {}, "", "US", "USD/ILS", "ILa", "GBp", "GBX", "USD1", "ZZZ"),
    }
    for bad in marks:
        current, previous = [resolve([row(**{field: bad})])[0] for field in ("price", "prior")]
        require(not current["price_usable"] and not current["prior_usable"], "invalid mark " + repr(bad))
        require(not previous["prior_usable"], "invalid prior " + repr(bad))
    for field, values in events.items():
        for bad in values:
            mark = resolve([row(**{field: bad})])[0]
            require(not mark["price_usable"] and not mark["prior_usable"], field + " " + repr(bad))
    with localcontext() as ctx:
        ctx.prec = 3
        dots = "100." + "0" * 21
        same = resolve([row(), row(source="proofbeta", price=dots)])
        dust = resolve([row(), row(source="proofbeta", price=dots + "1")])
        require(not any(o["price_conflict"] for o in same), "same decimal")
        require(all(o["price_conflict"] and not o["price_usable"] for o in dust), "lost precision")
    return 2 * len(marks) + sum(map(len, events.values()))


def outcomes(groups):
    def flags(label, key):
        return [x[key] for x in groups[label]]

    for label in ("dual", "two_venues", "dual_no_mark"):
        require(all(flags(label, "dual_listed")), label + " lost dual")
        require(len(set(flags(label, "listing_id"))) == 2, label + " collapsed listings")
        require(len(set(flags(label, "security_id"))) == 1, label + " split security")
        require(not any(flags(label, "price_conflict")), label + " transferred prices")
    for label in ("same_ticker", "independent", "same_label", "class", "malformed_pair", "bridge"):
        require(not any(flags(label, "dual_listed")), label + " unsupported link")
    require(flags("dual_no_mark", "price_usable") == [True, False], "invented price")
    require(not groups["dual_no_mark"][1]["issuer_id"], "invented dual issuer")
    require(flags("source_gap", "prior_usable") == [True, False], "invented prior")
    require(all(flags("prior_conflict", "prior_conflict"))
            and not any(flags("prior_conflict", "prior_usable"))
            and all(flags("prior_conflict", "price_usable")), "prior-only disagreement")
    history = groups["history_conflict"]
    require(history[0]["price_usable"] and not history[0]["prior_usable"] and history[0]["prior_conflict"]
            and history[1]["price_conflict"] and not history[1]["price_usable"], "contradicted history")
    for label in ("history_agrees", "other_history"):
        require(groups[label][0]["prior_usable"] and groups[label][1]["price_usable"], label)
    for label in ("conflicting_issues", "cross_conflict"):
        require(all(flags(label, "identity_conflict")), label + " unreported identity conflict")
    require(flags("bridge", "identity_conflict") == [True, True, False, False], "bridge suppression")
    for label in ("different_values", "same_source_revised", "other_unit", "duplicate_and_conflict"):
        require(all(flags(label, "price_conflict")), label + " conflict missed")
    for label in ("equal_decimal", "exact_duplicate", "missing_mark", "different_day", "different_event"):
        require(not any(flags(label, "price_conflict")), label + " invented conflict")
    require(any(flags("exact_duplicate", "duplicate")), "duplicate missed")
    for label in ("prior_same_day", "future_prior", "prior_missing_date", "only_history"):
        require(not any(flags(label, "prior_usable")), label + " invented return")
    for label in ("dual", "different_event", "different_day", "leap_day", "two_venues"):
        require(all(flags(label, "price_usable")), label + " supported mark suppressed")
        require(all(flags(label, "prior_usable")), label + " supported prior suppressed")
    return dict(unsupported_dual_witnesses=6, supported_dual_witnesses=3)


def regression(resolve, canonical):
    first = HERE.parent / "first" / "identity.py"
    require(sha256(first.read_bytes()).hexdigest() ==
            "001ac399d90b3b0baadebde099fb3e7d97e85bdf7201e3fd2e1b879018aadef3", "archived resolver")
    old = run_path(str(first))["resolve"]
    seen = dict(F["scope_sets"]())
    before = {label: old(deepcopy(rows)) for label, rows in seen.items()}
    orders, after = permutations_check(resolve, canonical, seen)
    claimed = ("same_spelling", "same_mic", "venue_segment", "security_kind")
    for label in claimed:
        require(all(o["dual_listed"] for o in before[label]), "missing baseline " + label)
        require(not any(o["dual_listed"] for o in after[label]), "remaining false dual " + label)
    for label in ("same_spelling", "same_mic", "venue_segment", "scoped_figi"):
        keys = {o["listing_id"] for o in after[label]}
        require(len(keys) == 2 and all(keys), "scope erased " + label)
        require(not any(o["dual_listed"] for o in after[label]), "ambiguous scope " + label)
    for label in ("security_kind", "security_issuer"):
        require(all(o["identity_conflict"] and not o["price_usable"] for o in after[label]),
                "contradictory security " + label)
    for label in ("invalid_kind", "missing_kind"):
        require(before[label][0]["price_usable"] and not after[label][0]["price_usable"],
                "malformed type " + label)
    require(after["unknown_kind"][0]["price_usable"], "explicit unknown kind lost")
    require([o["dual_listed"] for o in after["three_venues"]] == [False, True, True],
            "unrelated scoped row suppressed true dual")
    return dict(first_false_duals=len(claimed), remaining_false_duals=0,
                regression_groups=len(seen), regression_permutations=orders)


def source_checks(resolve):
    """Keep an unsupported claim visible without treating it as another price."""
    third = HERE.parent / "third" / "identity.py"
    require(sha256(third.read_bytes()).hexdigest() ==
            "34587820d55e81e93ee40b0719a08affd76b16def9bc056746200784d35549bc", "source baseline")
    prior = run_path(str(third))["resolve"]
    tw = row(source="twse", country="TW", venue="XTAI", currency="TWD")
    inventory = row(source="us_directory", provider="nasdaq", price="101.00")
    pairs = [(row(), inventory), (tw, tw | {"currency": "USD"})]
    for real, unsupported in pairs:
        held = prior([real, unsupported])[0]
        require(held["price_conflict"] and not held["price_usable"], "source baseline lost")
        for ix, raw in enumerate(([real, unsupported], [unsupported, real])):
            out = resolve(deepcopy(raw))
            good, bad = out[ix], out[1 - ix]
            require(good["price_usable"] and good["prior_usable"] and not good["price_conflict"]
                    and not good["prior_conflict"], "unsupported mark entered comparison")
            require(not bad["price_usable"] and not bad["prior_usable"] and bad["issues"],
                    "unsupported source accepted")
    adverse = [
        inventory, inventory | {"provider": "sec"}, inventory | {"venue": "NYSE"},
        tel_aviv(source="openfigi_xtae"), tw | {"currency": "USD"},
        tw | {"price_kind": "delayed"}, tw | {"venue": "ROCO"}, row(source="twse"),
    ]
    for candidate in adverse:
        bad = resolve([candidate])[0]
        require(not bad["price_usable"] and not bad["prior_usable"], "supplier exception")
    controls = resolve([tw, tw | {"price": "101.00"}])
    require(all(o["price_conflict"] and not o["price_usable"] for o in controls), "real conflict erased")
    return dict(source_holds=len(adverse), third_false_holds=len(pairs), remaining_false_holds=0)


def check():
    team = run_path(str(HERE.parent / "identity.py"))
    canonical, resolve = team["canonical"], team["resolve"]
    counts = identities(canonical, resolve)
    counts.update(alias_controls(canonical, resolve))
    counts.update(bridges(resolve))
    clocked, groups = permutations_check(resolve, canonical, CASES)
    counts.update(groups=len(groups), permutations=clocked, invalid_price_fields=price_mutations(resolve))
    counts.update(outcomes(groups))
    counts.update(regression(resolve, canonical))
    counts.update(source_checks(resolve))
    return counts


if __name__ == "__main__":
    print(packed(check()))
