"""Reproduce the critic's sealed stage comparison without a staged directory."""
from __future__ import annotations

import itertools
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
S = runpy.run_path(str(HERE / "stage.py"))
A, M, PUB, V, NOW = (S[k] for k in ("A", "M", "PUB", "V", "NOW"))
require = A["require"]
PINS = {
    "Validator1.txt": "d18b6fd591a352674922f6123b171e567cf26480d0106b11942e4af3c6ad217b",
    "Consumer1.txt": "884c5a65f35f194ef762d41f5e0d46850ca1688e39bb451aeae2cdc9137d0dbb",
    "Encode.txt": "8716c2ba4b903331a5c61a887b90fd2a606a7b662b244560626a6492b1f20f98",
}


def transport(validator_source, health_source, encode_source):
    """Use only the writer's pure summary & encoding functions, never its storage path."""
    validator, env = A["build"](validator_source, health_source, M)
    summarize = validator.__globals__["summarize_quotes"]
    codec = {"json": json, "__builtins__": A["BUILTINS"]}
    exec(compile(A["snippets"](encode_source, "encode"), "<frozen JSON encoder>", "exec"), codec)
    encode = codec["encode"]
    counts = {"matching": 0, "representation_changes_rejected": 0}
    variants = (lambda n: n, lambda n: float(n), lambda n: n + .125)
    for at_type, leg_type in itertools.product(variants, repeat=2):
        item = PUB["sample"](True)
        item.pop("quote_monitor")
        item["at"] = at_type(NOW - 1)
        first = leg_type(NOW - 40)
        item["scans"][0].update(quote_at=first, exit_quote_at=first+1)
        item["quote_monitor"] = summarize(item)
        restored = json.loads(encode(item))
        observed = validator(restored)
        require(observed == restored["quote_monitor"] and bool(observed), "type drift during transport")
        require(observed["fresh_until"] == first+60 and type(observed["at"]) is type(item["at"]),
                "summary identity or deadline")
        require(S["read_pair"](env, restored)[0]["jupiter_quote_state"] == "recent",
                "transported sample not recognized")
        counts["matching"] += 1
        for key in ("at", "fresh_until"):
            altered = json.loads(encode(restored))
            number = altered["quote_monitor"][key]
            if int(number) != number:
                continue
            altered["quote_monitor"][key] = float(number) if type(number) is int else int(number)
            require(validator(altered) == {}, "schema accepted numeric type substitution")
            require(S["read_pair"](env, altered)[0]["jupiter_quote_state"] == "invalid",
                    "invalid state did not survive bridge")
            counts["representation_changes_rejected"] += 1
    require(list(counts.values()) == [9, 12], "type challenge coverage")
    return counts


def verify():
    require(sys.version_info[:2] == (3, 12) and __debug__, "Use unoptimized Python 3.12")
    for file, pin in PINS.items():
        require(A["sha256"](A["bounded"](HERE / file)).hexdigest() == pin, "source mismatch " + file)
    validator, reader, encoder = (A["bounded"](HERE / file) for file in PINS)
    require(A["originals"]() == 31, "original count")
    oracle = runpy.run_path(str(HERE / "oracle_only.py"))["verify"]()
    require(oracle["quote_summary"]["match"] == 116 and V["verify_oracle"]() == 11,
            "consumer-only check changed")
    raw = A["evaluate"](validator, reader)
    require(raw == json.loads((HERE / "Unadapted.json").read_bytes()), "no-clock control drift")
    require(raw["quote_summary"]["false_negative"] == 7, "no-clock control")
    result = S["saved"]()
    require(result == json.loads((HERE / "Staged1.json").read_bytes()), "staged comparison drift")
    status = A["summary"](result)
    require(status["conflicts"] == ["equal_numeric_at"], "unexpected mismatch")
    require(status["quote_summary"] == {"match": 115, "false_negative": 1, "unspecified": 2,
                                        "malformed_positive": 0}, "freshness mismatch")
    require(status["validator_summary"] == {"match": 114, "conflict": 1, "unspecified": 3},
            "validator mismatch")
    require(not status["unsafe_validator_results"], "unexpected validator projection")
    malformed = [row for row in result["rows"] if row["valid"] is False]
    require(len(malformed) == 103 and all(row["accepted"] is False and row["observed"] is False
                                         for row in malformed), "malformed input accepted")
    original = json.loads((HERE.parent / "PublicBefore.json").read_bytes())
    before = {r["name"]:r for r in original}
    after = {r["name"]:r for r in result["public"]}
    for name, key in (("negative_label", "quotes"), ("nested_provider", "prices")):
        require(before[name][key] is True and after[name][key] is False, "label problem returned")
    return {"frozen_files": result["original_files"], "cases": len(result["rows"]),
            "malformed_rejected": len(malformed), "declared_mismatch": status["conflicts"][0],
            "public": len(result["public"]), "labels": len(result["labels"]),
            "transport": transport(validator, reader, encoder)}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
