"""PIP-379. Reconcile only retained roadmap, rehearsal and independent summaries."""
from hashlib import sha256
import json
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[3]
_PLAN = "steps/Next.json"
_PRACTICE = "evidence/round22/Review.md"
_PRIOR = "evidence/round35/Status.json"
_TERMS = "evidence/round35/Evidence.json"
_REVIEW = "evidence/round35/Review.md"
_TESTS = "evidence/round35/Tests.json"
_RESULT = "evidence/round36/Result.json"
_WINDOW = "evidence/round36/Review.md"
SOURCES = {
    _PLAN: "302c3d4f1ce44e1352b5855a42d3f7cd3f9381037a443f78922e3a350e51a00b",
    _PRACTICE: "460be9283fe6059f94ddd125f9e1f835206be2aaaed3ce934818bf36c392cf84",
    _PRIOR: "19c039dfe1dadff25f3dbbfcafc02d7752933e863b041d2504442e8fe72199b5",
    _TERMS: "2f2c8fa1bb1dc6622732762ebfdd7c08227c3923662f9e780acc7499c02b5c34",
    _REVIEW: "cc3c848603636ad42b8d4c0e3cf9631025b833dc3e4d4e753cb2ec9b992f7dc4",
    _TESTS: "10c5892923e51b42bd2f73015eb0d2faa2c30d59c0a5562199cde7b6b1ec042e",
    _RESULT: "4372ef612f9429e393a0e90943ab8b08ec0136b3abaa503284187f243ce951ad",
    _WINDOW: "49e6fec6b69417da09f321b2f6a112b465bb649f9c7d2c161c239ad5c87e1eeb",
}


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _match(obj, **fields):
    for name, value in fields.items():
        _require(type(obj) is dict and name in obj and type(obj[name]) is type(value)
                 and obj[name] == value, "Retained claim mismatch for " + name)


def _read(key):
    p = _ROOT / key
    _require(p.resolve() == p and p.is_file() and p.stat().st_size <= 65536,
             "Missing public summary")
    data = p.read_bytes()
    _require(sha256(data).hexdigest() == SOURCES[key], "Changed public summary " + key)
    return json.loads(data) if key.endswith(".json") else data.decode("utf-8")


def _rehearsal(note):
    # Use the four adjudicated checks, never a reconstruction from practice quotes.
    verdicts = [line.split("|")[2].strip().split("**")[1].rstrip(".")
                for line in note.splitlines() if line.startswith("| ") and "| **" in line]
    _require(verdicts == ["Pass", "Pass", "Blocked", "Unknown"]
             and "No complete unseen 24-hour trade was documented." in note,
             "Rehearsal review changed")
    return dict(gone=verdicts.count("Pass"), n=len(verdicts))


def _audit(docs):
    steps, prior, checks = docs[_PLAN]["steps"], docs[_PRIOR], docs[_TESTS]
    _match(checks, status=SOURCES[_PRIOR], evidence=SOURCES[_TERMS], failed=0)
    _match(checks["retained_inputs"], **{_PLAN: SOURCES[_PLAN]})
    _match(prior, gone=1, n=4, accepted_index=None, accepted_pairs=0,
           funded_trial_ready=False, price_pair=False, costs_verified=False,
           verified_trades=0, synthetic=False, live_authority=False)
    _match(steps[0], gone=prior["gone"], n=prior["n"], measure="steps checked")
    _require([todo[0] for todo in steps[0]["todo"]] == ["done", "wait", "wait", "wait"],
             "Inconsistent first-step markers")
    _match(steps[3], gone=prior["verified_trades"], n=100, measure="fresh trades verified")
    _match(docs[_TERMS]["profile_boundary"], transferable=False, verified_trades=0,
           live_authority=False)
    _require(docs[_TERMS]["requirements"]["2"] == [
        "reviewed_market", "identity", "first_in_order", "within_90s",
        "migration", "rug_guard", "macro_chief", "no_veto"]
        and "at most 90 seconds at scan and review" in docs[_REVIEW]
        and "A later match cannot replace a stale first choice" in docs[_REVIEW],
        "Existing discovery requirements need review")
    result = docs[_RESULT]
    _require(SOURCES[_RESULT] in docs[_WINDOW], "Missing independent result pin")
    _match(result["coverage"], ok=True)
    _match(result, first=None, first_50=False, first_usable=False,
           qualified=[], verified_trades=0, live_authority=False)
    _match(result["all"], rows=179, markets_verified=144, approved=0, usable=1)
    _match(result["guard"], rows=37, approved=0, usable=1)
    _match(result["guard50"], rows=18, pools=8, approved=0, usable=1)
    _require(result["guard50"] == result["sizes"]["500000"]
             and sum(group["rows"] for group in result["sizes"].values()) == 37,
             "Mismatched size counts")
    return dict(
        market=dict(gone=prior["gone"], n=prior["n"]),
        rehearsal=_rehearsal(docs[_PRACTICE]),
        fresh=dict(gone=steps[3]["gone"], n=steps[3]["n"]),
        window=dict(observations=result["all"]["rows"], preliminary=result["guard"]["rows"],
                    preliminary_50=result["guard50"]["rows"], usable_50=result["guard50"]["usable"],
                    qualifying=len(result["qualified"])),
        accepted_index=prior["accepted_index"], accepted_pairs=prior["accepted_pairs"],
        verified_trades=prior["verified_trades"], live_authority=prior["live_authority"],
        next_proof=(
            "Independently review and retain the first qualifying PumpSwap observation in "
            "scan order. Verify the matching asset and distinct pool, market and migration "
            "ages at most 90 seconds at scan and review, yes votes from Migration, Rug Guard "
            "and Macro Chief, and no veto. Preserve rejects. Never replace an expired first match."),
        boundary=(
            "Only the market requirement counts. One usable indication lacked the required "
            "approvals. The separate rehearsal checked a buy and immediate resale. Routes "
            "were blocked and costs unknown. Fresh trade credit requires an unchanged rule, "
            "new signal, exact-size purchase and independently reconciled rule-timed sale."))


def proof():
    return _audit({key: _read(key) for key in SOURCES})
