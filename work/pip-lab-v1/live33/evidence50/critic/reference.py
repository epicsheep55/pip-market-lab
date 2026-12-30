"""PIP-460. Audit the meaning and origin of one quoted number, without pricing."""
from hashlib import sha256
import json
from pathlib import Path


LAB = Path(__file__).resolve().parents[3]
SOURCES = {
    "live33/costs/next/Clarification.md": "179acf516bf2c383ce2b4f983d7e0697250092d4c36e8a1f4638692d9fa63e2f",
    "live33/costs/next/Reference.json": "92d43b7b5e22ebb151bfd8f3394a529f4840966763097be2c34e490b2dd17a3e",
}


def read(name):
    data = (LAB / name).read_bytes()
    if sha256(data).hexdigest() != SOURCES[name]:
        raise ValueError("Reference changed: " + name)
    return data.decode("utf-8-sig")


def identity(note, ref):
    if (set(ref) != {"source", "as_of_utc", "route", "summary"}
            or ref["source"] != "Operator-supplied public summary, no provider response retained here"
            or ref["as_of_utc"] != "2026-12-30T02:27:33Z" or ref["route"] != ["USDC", "WSOL", "USDC"]):
        raise ValueError("Different source, time or route")
    s = ref["summary"]
    if (set(s) != {"input_usdc", "quoted_return_usdc", "gap_pct", "indicative", "executed", "includes_wallet_fees"}
            or s["indicative"] is not True or s["executed"] is not False or s["includes_wallet_fees"] is not False
            or (s["input_usdc"], s["quoted_return_usdc"], s["gap_pct"]) != ("0.5", "0.499842", "0.0316")):
        raise ValueError("Unsupported quote or added settlement claim")
    for label in ("30 December 2026 02:27:33 UTC public summary", "0.499842 **quoted** return",
                  "It specifies neither minimum.", "Only the invented TOKEN tests have a supplied sale minimum."):
        if label not in note:
            raise ValueError("Lost distinction between an illustration and a minimum")
    return ref["source"], ref["as_of_utc"], tuple(ref["route"])


def proof():
    note = read("live33/costs/next/Clarification.md")
    ref = json.loads(read("live33/costs/next/Reference.json"))
    copies = [identity(note, ref) for _ in range(3)]
    if len(set(copies)) != 1:
        raise AssertionError("Copies were counted separately")
    bad = [dict(ref, summary=ref["summary"] | edit) for edit in (
        {"sale_minimum_raw": 499842}, {"buy_minimum": 499842}, {"booked_return_raw": 499842},
        {"executed": True}, {"includes_wallet_fees": True}, {"indicative": False})]
    bad.extend([dict(ref, route=["USDC", "TOKEN", "USDC"]), dict(ref, candidate_approved=True),
                dict(ref, fresh_observations=3), dict(ref, verified_trades=1)])
    for changed in bad:
        try:
            identity(note, changed)
        except ValueError:
            continue
        raise AssertionError("Substituted claim survived")
    return dict(checks=1+len(bad), rejected=len(bad), reference_summaries=len(set(copies)),
                quoted_return_usdc=ref["summary"]["quoted_return_usdc"], sale_minimum=None,
                buy_minimum=None, candidate_authenticated=False, new_observations=0,
                verified_trades=0, live_authority=False,
                decision="Keep 499842 as an indicative quote only. Both minimums are unspecified.",
                disproof="An earlier USDC–WSOL–USDC summary and repeated invented examples cannot attest a current candidate, guaranteed minimum or booked proceeds.")
