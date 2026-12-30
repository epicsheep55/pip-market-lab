"""Read-only, isolated Python 3.12 replay. Run only synthetic validators and tests."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import sys


HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[1]
VERSIONS = {
    "trial02":"e18780133a9f52f95c71b879e39bf05c5a2494815548880fe36ce305a093dd04",
    "trial03":"0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6"}
STUDY = {
    "routing/control/dispatcher.py":"0cf3d80ac1f59472fdd3fc8836aae873f0e2cf7e9f754a34a50eab06a34f3af9",
    "operator/study/release.py":"4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897",
    "dataset/field/collector.py":"205554d8b1538b3b3ed04e3223f2405e601b4da931e1e3fc36490b48af1c8b7e"}
LOCAL = ("validator.py", "examples.py", "lead/check.py", "coverage/check.py", "critic/check.py",
         "critic/First.txt", "Owners.json", "Review.md", "verify.py")


def need(ok):
    if not ok:
        raise AssertionError("native-size audit failed")


def pinned(path, digest):
    data = path.read_bytes()
    need(sha256(data).hexdigest() == digest)
    return data


def static_sources(names):
    baseline = {}
    root = FIXED/"operator"
    for version, manifest in VERSIONS.items():
        files = json.loads(pinned(root/(version+".json"), manifest))
        for name in ("live/routes", *names):
            rel = name+".py"
            need(files[rel] == baseline.setdefault(rel, files[rel]))
            pinned(root/version/rel, baseline[rel])
    for name, digest in STUDY.items():
        pinned(FIXED/name, digest)
    need(len(baseline) == 14)
    return dict(versions=VERSIONS, common_files=len(baseline), study_sources=STUDY)


def proof():
    need(__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.flags.no_site)
    hashes = {name:sha256((HERE/name).read_bytes()).hexdigest() for name in LOCAL}
    need(hashes["validator.py"] == "5dc773713c078e58ab5ccf0dba66a89221ab8fbebe032a4b88f32016b8249156")
    need(hashes["examples.py"] == "f3e180bcaa191f8a36bbdecf441d32552e20374b8b19affa8ba68dcb7bd0c9a1")
    need(hashes["critic/First.txt"] == "d8458b72f925dfce1b8dbb7a8be05f0aa894cfb38862c3cad1cf94db5257442e")
    owners = json.loads((HERE/"Owners.json").read_bytes())
    need([o["id"] for o in owners] == ["dataset","coverage","critic"]
         and all(set(o) == {"id","task","file"} and o["file"] in hashes for o in owners))
    tests = {k:run_path(str(HERE/k/"check.py")) for k in ("lead","coverage","critic")}
    pins = static_sources(tests["coverage"]["FILES"])
    coverage = tests["coverage"]["check"]()
    audit = run_path(str(HERE/"validator.py"))["check"]
    samples = run_path(str(HERE/"examples.py"))
    example, encoded = samples["example"], samples["encoded"]
    lead = tests["lead"]["check"](audit, example, encoded)
    critic = tests["critic"]["check"](audit, example)
    positives = ("nonpair_controls", "matching_refusal_stage", "pair_controls", "bare_price_band",
                 "wire_controls", "synthetic_only_rebindings")
    accepted = sum(critic[k] for k in positives)
    rejected = sum(critic.values()) - accepted - critic["naive_target_joins"]
    need((accepted, rejected) == (20,692) and lead["status_rejections"] == 66
         and lead["order_threshold_controls"] == 76)
    results = {}
    for label in ("pair_order","pair_build","unsupported_40","unsupported_40_build","excluded_80",
                  "relabel_50","relabel_75","observed_claim","blocked_sale"):
        payload = encoded(label)
        result = audit(payload)
        need(result == audit(example(label)) and result["credit"] == 0 and
             result["observed"] is False and result["authority"] is False)
        results[label] = dict(sha256=sha256(payload).hexdigest(), result=result)
    return dict(synthetic_only=True, observed_records=0, credited_records=0, execution_authority=False,
                external_calls=0, hashes=hashes, pins=pins, lead=lead, critic=critic,
                critic_accepted=accepted, critic_rejected=rejected, coverage=coverage, examples=results)


def encode():
    return (json.dumps(proof(), indent=2, sort_keys=True, allow_nan=False)+"\n").encode("ascii")


def verify():
    raw = (HERE/"Result.json").read_bytes()
    expected = json.loads(raw)
    need(expected["hashes"].keys() == set(LOCAL))
    for name in LOCAL:
        pinned(HERE/name, expected["hashes"][name])
    need(raw == encode())
    return dict(verified=True, validator_sha256=expected["hashes"]["validator.py"],
                result_sha256=sha256(raw).hexdigest(), observed=0, credit=0)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
