"""Replay frozen PIP-81 cases. The only alternate staged location is the v4 prototype."""
from __future__ import annotations
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ARCHIVE = {
    "fixtures.py": "1c3d2f69535e7c006f65349d19b38368986cedfc55e59d446de98bc49fbc9bae",
    "matrix.py": "c07b2a2853264daa3ae791adbcb04ba6b2a39b21b4743e511a427070e44312d8",
    "contradictions.py": "1edcfaa2aab914406e75b78bd2f785118118f6c7b854e6be93db0ff3a0c97670",
    "v2.json": "5fdd3f0e5641ececd3184d059fc314455b90d2c416c8e28af1af8e75db88e112",
    "v3.json": "03f65a98fac78899214008d07cfc624736c9d8df14c78072d1d83ab9512c2225",
    "conflicts-v2.json": "03d382b0f96a92a11cb12ddd3cd20118e39dd028387c63fefe5d45518c23dd7a",
    "conflicts-v3.json": "98f29c2fb6c01f395e84a8c4574ba05d1ec9d0e144deb307789e755b5c6d208f",
    "prior_cases.py": "44bf1c5c9d769292e5e6373696510d233f9209cf7eef3108c43a816a880af7c1",
    "prior-v2.json": "1edbb1bb7708120ddcff527ce8c7f6bbccbb196952c03a7328a34e1463e6d229",
    "prior-v3.json": "fdfd9cba9d0c6a0ab05a6d028ec1fe1ecf02ea92949702b10f7caadc3c437bc7",
}


def audit_earlier():
    for name, pin in ARCHIVE.items():
        file = HERE / name
        if file.resolve() != file or sha256(file.read_bytes()).hexdigest() != pin:
            raise ValueError("preserved input changed")


async def replay(manifest_pin):
    audit_earlier()
    sys.path.insert(0, str(HERE))
    import contradictions as extra
    import prior_cases
    from matrix import expect, fx
    root = fx.NOTICE / "v4"
    manifest = (root / "Trial.json").read_bytes()
    expect(sha256(manifest).hexdigest() == manifest_pin, "v4 pin differs")
    files = json.loads(manifest)
    expect(len(files) == 332, "manifest count changed")
    pinned = fx.PINS | {"live/preflight.py": files["live/preflight.py"]}
    expect(all(files[k] == v for k, v in pinned.items()), "other required sources changed")
    fx.load(root / "scratch", pinned["live/preflight.py"])
    # Only redirect the harness loader. Keep the original positive criteria and input corpus fixed.
    extra.matrix.configure = lambda _: None
    first = await extra.matrix.run("v3")
    second = await extra.compare("v4")
    third = await prior_cases.cases("v4")
    expect(not first["discrepancies"] and not second["differences"] and not third["differences"],
           "unexpected descriptions")
    def saved(name):
        return json.loads((HERE / name).read_bytes())
    for version in ("v2", "v3"):
        a, b = saved(version + ".json"), saved("conflicts-" + version + ".json")
        c = saved("prior-" + version + ".json")
        expect(a["decisions_and_mock_requests_sha256"] == first["decisions_and_mock_requests_sha256"]
               and first["profiles"] == a["profiles"] and first["methods_per_probe"] == a["methods_per_probe"]
               and second["calls_and_decisions"] == b["calls_and_decisions"]
               and second["interventions"] == b["interventions"]
               and third["calls_and_decisions"] == c["calls_and_decisions"]
               and third["conditions"] == c["conditions"], "transport, decision or case drift")
    expect(first["results"] == saved("v3.json")["results"], "earlier classifications changed")
    expect(second["results"] == {"more": 204, "tracker unchanged": 8, "tracker increase": 16},
           "contradiction challenge failed")
    expect(third["results"] == {"more": 120, "tracker unchanged": 16, "tracker increase": 32},
           "individual amount challenge failed")
    expect(not fx.DENIED, "forbidden I/O")
    audit_earlier()
    return dict(version="PIP-81-v4", manifest=manifest_pin, preflight=pinned["live/preflight.py"],
                replay_sha256=sha256(Path(__file__).read_bytes()).hexdigest(), previous=ARCHIVE,
                original_cases=first["probes"], original_results=first["results"],
                original_comparison_hash=first["decisions_and_mock_requests_sha256"],
                conflict_cases=second["refusals"], conflict_results=second["results"],
                conflict_comparison_hash=second["calls_and_decisions"],
                prior_and_amount_checks=third, external_calls=0)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise ValueError("expected the approved version 4 manifest hash")
    print(json.dumps(asyncio.run(replay(sys.argv[1])), indent=2, sort_keys=True))
