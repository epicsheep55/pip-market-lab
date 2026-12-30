"""Read-only replay of synthetic checks and static lab source pins. Never run study code."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import sys


HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[1]
SOURCE = {
    "operator/study/release.py":"4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897",
    "operator/study/Registered.md":"5bcb148fc0e7284ae4335fabe14f2c92fae6b748d6702473c566b28a19bf1c7d",
    "operator/study/compare.py":"2c96a1730d6f31cc045b671af98d969df0f8154140783ade3d3722bed3aa6ec4",
    "dataset/field/collector.py":"205554d8b1538b3b3ed04e3223f2405e601b4da931e1e3fc36490b48af1c8b7e"}
LOCAL = ("reader.py", "lead/fixture.py", "lead/check.py", "coverage/check.py", "critic/check.py",
         "critic/diagnostics.py", "Owners.json", "Handoffs.md", "Review.md", "verify.py")


def require(ok):
    if not ok:
        raise AssertionError("binding verification failed")


def proof():
    require(__debug__ and sys.version_info[:2] == (3,12) and sys.flags.no_site
            and sys.flags.isolated and sys.dont_write_bytecode)
    for name, digest in SOURCE.items():
        require(sha256((FIXED/name).read_bytes()).hexdigest() == digest)
    hashes = {name:sha256((HERE/name).read_bytes()).hexdigest() for name in LOCAL}
    require(hashes["reader.py"] == "1b50a53c86d5a6917e956d668767f9bb06ef2d6c4f45ac2b1b1f21843a6c0f8a")
    owners = json.loads((HERE/"Owners.json").read_bytes())
    require([v["id"] for v in owners] == ["dataset","coverage","critic"] and
            all(set(v) == {"id","file","task"} and v["file"] in hashes for v in owners))
    code = (HERE/"reader.py").read_text("utf-8")
    embedded = code.split("# BEGIN independent diagnostic checks\n")[1].split("# END independent diagnostic checks")[0]
    require(embedded.strip() == (HERE/"critic/diagnostics.py").read_text("utf-8").strip())
    audit = run_path(str(HERE/"reader.py"))["check"]
    fixture = run_path(str(HERE/"lead/fixture.py"))["fixture"]
    tests = {group:run_path(str(HERE/group/"check.py"))["check"](audit, fixture)
             for group in ("lead", "coverage", "critic")}
    rejected = sum(tests["lead"].values()) - tests["lead"]["accepted"]
    rejected += sum(tests["coverage"].values()) - tests["coverage"]["controls"]
    rejected += tests["critic"]["frame_rejections"]
    accepted = tests["lead"]["accepted"] + tests["coverage"]["controls"]
    require((accepted, rejected) == (24,247))
    return dict(files=hashes, sources=SOURCE, synthetic_only=True, transport_calls=0,
                decision_authority=False, packets_accepted=accepted, packets_rejected=rejected,
                tests=tests)


def encode():
    return (json.dumps(proof(), indent=2, sort_keys=True, allow_nan=False)+"\n").encode("ascii")


def verify():
    raw = (HERE/"Result.json").read_bytes()
    require(raw == encode())
    result = json.loads(raw)
    return dict(verified=True, reader_sha256=result["files"]["reader.py"],
                result_sha256=sha256(raw).hexdigest(), packets_accepted=result["packets_accepted"],
                packets_rejected=result["packets_rejected"])


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
