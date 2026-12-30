"""PIP-402. Read sealed lab artifacts only. Never run the PIP-392 witness."""
import ast
from hashlib import sha256
import json
from pathlib import Path

LAB = Path(__file__).resolve().parents[3]
WITNESS = LAB / "evidence/round47"
DETACHED = LAB / "execution/round49"
REPORT = "6b05bd5351be48f0314f9fbde35d226b026afb3866cf266641b781337d21edc7"
TEMPLATE = "f918d1174d17e9b196ae9fc66814538fc86e81283091c9e84c8204a25c2561bc"
OTHER = "aef6c1a80d13cbcf4183a69b83b86876bba9a2873f71e0c6b70adfb0fad239b0"


def pinned(base, name, digest):
    path = (base / name).resolve()
    assert path.is_relative_to(base) and path == base / name
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == digest, name
    return raw


def canonical(obj):
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return sha256(raw.encode("ascii")).hexdigest()


def check():
    result = json.loads(pinned(WITNESS, "Results.json", REPORT))
    assert result["task"] == "PIP-392" and result["template"] == TEMPLATE
    template = json.loads(pinned(WITNESS, "Template.json", TEMPLATE))
    assert len(result["code"]) == 20 and len(result["sources"]) == 28
    code = {name: pinned(WITNESS, name, pin).decode("utf8") for name, pin in result["code"].items()}
    for name, pin in result["sources"].items():
        pinned(LAB, name, pin)
    pinned(WITNESS, "progress_bars/Needs.json", result["requirements"])
    pinned(WITNESS, "Contributions.json", result["contributions"])
    assert result["result"] == dict(complete_hypothesis=True, reason="synthetic_complete",
        mode="synthetic-only", official_credit=0, live_authority=False, trusted=False, verified_trades=0)
    assert 'MODE = "synthetic-only"' in code["witness.py"]
    assert "verified_trades=0, official_credit=0, live_authority=False, trusted=False" in code["witness.py"]
    assert 'original = _verify(raw, review_at, fee)' in code["calculator/audit.py"]
    assert '_packed(example(body)) != _packed(independent)' in code["status/audit.py"]
    assert 'changed["independent"] = self.attest["example"](changed["body"])' in code["critic/test_audit.py"]
    assert template["mode"] == "synthetic-only"
    b, seals = template["body"], template["independent"]
    assert set(b) == {"rows", "selected", "handoff", "fee_packet", "review_at", "summary"}
    assert len(b["rows"]) == 2 and b["selected"] == seals["selected"] == 1
    first, row = b["rows"]
    assert first["veto"] is True and row["veto"] is False and seals["synthetic"] is True
    h, packet = b["handoff"], b["fee_packet"]
    for field, value in (("rows", b["rows"]), ("market", row), ("pair", h),
                         ("costs", packet), ("summary", b["summary"]), ("body", b)):
        assert canonical(value) == seals[field+"_ref"]
    binding = packet["binding"]
    assert binding["source_ref"] == seals["pair_ref"]
    assert packet["digest"] == canonical({k:v for k,v in packet.items() if k != "digest"})
    assert packet["validated_at"] == b["review_at"] == seals["review_at"] == 1000 < packet["expires_at"]
    s = h["screen"]
    assert row["asset"] == 1 and row["pool"] == 2 and row["covered"] is row["confirmed"] is True
    assert row["at_ms"] == s["at"] * 1000 == 1000000
    assert row["market_ms"] == row["migration_ms"] == s["migration_at"] * 1000 == 910000
    assert s["profile"] == "screen74" and s["reference_only"] is True and not s["approved"]
    assert s["entered"] is False and s["event"] == "skip" and s["vetoes"] == []
    assert len(s["votes"]) == 12 and {v["agent"] for v in s["votes"] if v["vote"] == "YES"} == {
        "MIGRATION", "RUG_GUARD", "MACRO_CHIEF"}
    assert s["dex"] == h["venue"] == binding["venue"] == "pumpswap"
    assert all(binding[k] == s[k] for k in ("mint", "pool", "quote_mint", "token_program"))
    # Match the fixed public profile without returning addresses.
    definitions = ast.parse(code["outliers/audit.py"]).body
    constants = {n.targets[0].id: ast.literal_eval(n.value) for n in definitions
                 if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in ("USDC", "PROGRAMS")}
    assert s["quote_mint"] == constants["USDC"] and s["token_program"] == constants["PROGRAMS"][0]
    for side, expected in (("buy", (500000,1000,993,940,941)), ("sale", (993,490000,486374,952,953))):
        q, r = s[side], h["receipts"][side]
        assert (q["input_raw"],q["output_raw"],q["minimum_raw"],r["requested_at"],r["received_at"]) == expected
        assert q["expires_at"] is None and r["requested_bps"] == 74 and len(q["steps"]) == 1
        assert r["side"] == side and q["at"] == r["requested_at"] and r["input_raw"] == q["input_raw"]
        assert all(r[k] == binding[k] for k in ("mint", "pool", "source", "venue"))
        assert q["steps"][0]["pool"] == s["pool"] and q["steps"][0]["label"] == "Pump.fun Amm"
    assert binding["principal"] == s["buy"]["input_raw"] == packet["terms"]["principal"]
    assert binding["lot"] == s["buy"]["minimum_raw"] == s["sale"]["input_raw"]
    assert binding["sale_minimum"] == s["sale"]["minimum_raw"] == packet["terms"]["sale_minimum"]

    # Read the other archive's recorded values only. Do not reproduce any queue or quote.
    other = json.loads(pinned(DETACHED, "Results.json", OTHER))
    assert other["synthetic_only"] is True and other["existing_raw_pairs_recovered"] == 0
    orig = pinned(DETACHED, "fixtures.py", other["pins_sha256"]["fixtures.py"]).decode("utf8")
    assert "principal=500000, tokens=992600" in orig
    separate_pins = json.loads(pinned(DETACHED, "Pins.json", other["pins_sha256"]["Pins.json"]))
    assert binding["source_ref"] not in separate_pins.values()
    pairs = list(other["examples"]["clean"]["minima"].values())
    assert len(pairs) == 3 and all(x == {"token_units":"992600", "micro_usdc":"486374"} for x in pairs)
    assert binding["lot"] != 992600 and binding["sale_minimum"] == 486374
    return dict(archived_task="PIP-392", code_pins=len(code), dependency_pins=len(result["sources"]),
                artifact_pins=4, canonical_references=6, fee_digest_checked=True,
                scope="Invented watch-only market, second row after first veto, three affirmative votes of twelve. No original wire responses or proof of independent custody.",
                fixture="500000 input, 993 minimum token units, 486374 sale minimum. The same handoff is bound to its own fee review.",
                external="The signal, its knowledge time, short source alias and first-party designation are external fixture assumptions. They do not originate in the witness. Review votes were recorded after the buy request.",
                detached="PIP-394 clean examples share the principal and final minimum but require 992600 token units. They cannot supply the witness lot, attribution or fees.",
                seal="Canonical content agreement cannot establish origin. A first-party fixture match is valid only against the pinned synthetic packet.",
                trusted=False, live_authority=False, official_credit=0, verified_trades=0,
                simulations_run=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
