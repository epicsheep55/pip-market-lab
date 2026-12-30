"""PIP-345. Verify retained public reports without running any discovery or pricing."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[3]
_BASE = "evidence/round25/Status.json"
_CHECKS = "evidence/round28/Checks.json"
_CURRENT = "evidence/round29/Status.json"
_CONTROLS = "evidence/round29/Controls.json"
_IMPACT = "steps/impact/Agreement.json"
_EXAMPLE = "execution/round27/critic/Note.md"
SOURCES = {
    _BASE: "c5fda3f63006c3bef5987ad59b45293fa4b922c416024206e254e79f1b5ba178",
    _CHECKS: "4cfcd8cae597c5b7c71452283eb493715b7c571d2763eff98f11dd8558e78ba0",
    _CURRENT: "0d437fae231edd372e80ff3652611877da844cdad3e120d9d7f44a34357037d2",
    _CONTROLS: "714ea799f42e4dd603ea4b14b265968d83cc50e11e52bf29745339b64fb19ace",
    _IMPACT: "7f067fb59a167b991bc194d96a626c0fe8c5101cb93aaa656df0748bad9e8399",
    _EXAMPLE: "e33c476a3510ba7bdc06c17991fbf8ff363ed6bd1ebe827c0c6b20314b2d56c1",
}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _match(obj, **fields):
    for field, value in fields.items():
        _require(type(obj) is dict and field in obj and type(obj[field]) is type(value)
                 and obj[field] == value, "Missing or reclassified evidence for " + field)


def _summarize(docs):
    """Only retained status supplies the displayed numbers. Controls test the reader."""
    _require(docs.keys() == SOURCES.keys(), "Incomplete evidence")
    base, checks, retained, controls, diagnostic, example = (
        docs[k] for k in (_BASE, _CHECKS, _CURRENT, _CONTROLS, _IMPACT, _EXAMPLE))
    _match(base, synthetic=False, verified_trades=0, live_authority=False)
    _match(base["steps"][0], step=1, gone=1, n=4)
    _match(base["steps"][3], step=4, gone=0, n=100)
    _match(base["record"], started=False, completed=0, open=0)
    _match(base["sample"], observations=41, qualifying=0, confirmed=False, selected=None,
           route_verified=False, costs_verified=False, trades=0)
    _match(controls["historical"], observations=41, qualifying=0, selected=None,
           verified_trades=0, live_authority=False)
    _match(diagnostic, verified_new_trades=0, execution_permitted=False)
    _match(diagnostic["cohorts"]["all"], rows=56, usable=0)
    target = diagnostic["cohorts"]["guard50"]
    _match(target, rows=7, pools=1, repeated_checks=6, usable=0)

    _require("An invented zero-cost review with a matching digest passed structurally."
             in example, "Missing custody counterexample")
    _match(checks, synthetic=True, checked=47, accepted_pairs=0, verified_trades=0,
           live_authority=False)
    _match(checks["sources"], **{_BASE: SOURCES[_BASE]})
    cases = checks["cases"]
    _require(len(cases) == checks["checked"] and dict(Counter(cases.values())) ==
             checks["reason_counts"], "Inconsistent synthetic case counts")
    _match(checks["reason_counts"], unconfirmed_source=6)
    _match(cases, **{"self-sealed": "unconfirmed_source",
                     "invented lower network cost": "unconfirmed_source",
                     "self-asserted approval": "cost_record_missing_or_invalid",
                     "review absent": "cost_record_missing_or_invalid"})
    examples = controls["synthetic_examples"]
    for control in examples.values():
        _match(control, synthetic=True, verified_trades=0, live_authority=False,
               price_pair=False, costs_verified=False)
        _require(not {"gone", "n"}.intersection(control), "Control carries a progress claim")
    _match(examples["sealed_synthetic"], accepted_index=0)
    _match(examples["exactly_90s"], accepted_index=0, matched=True)
    _match(examples["expired_first"], accepted_index=None, matched=False)
    _match(retained, synthetic=False, accepted_index=None, reviewed_ms=None,
           gone=base["steps"][0]["gone"], n=base["steps"][0]["n"],
           reason="No independently pinned discovery", verified_trades=0, live_authority=False,
           price_pair=False, costs_verified=False)
    return dict(gone=retained["gone"], n=retained["n"],
                diagnostic_50c_checks=target["rows"], distinct_pools=target["pools"],
                usable_pairs=target["usable"], synthetic_checks=checks["checked"],
                unconfirmed_source_cases=checks["reason_counts"]["unconfirmed_source"],
                synthetic_pairs_accepted=checks["accepted_pairs"],
                retained_discovery=False, verified_trades=retained["verified_trades"],
                fresh_target=base["steps"][3]["n"], live_authority=retained["live_authority"],
                finding="A self-reported fee passed a consistency check. No independently "
                        "retained qualifying observation supports a new trade or profit claim.")


def _review(raw):
    docs = {}
    for key, seal in SOURCES.items():
        data = raw.get(key)
        _require(type(data) is bytes and sha256(data).hexdigest() == seal,
                 "Missing or changed public proof " + key)
        docs[key] = data.decode("utf-8") if key == _EXAMPLE else json.loads(data)
    return _summarize(docs)


def proof():
    """Fail closed on missing proof. Never infer zero from a missing document."""
    try:
        return _review({name: (_ROOT / name).read_bytes() for name in SOURCES})
    except OSError as error:
        raise ValueError("Public proof unavailable") from error
