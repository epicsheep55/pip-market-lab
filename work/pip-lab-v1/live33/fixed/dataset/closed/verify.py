"""Offline review of a single sealed window. No imports from the operator code."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import sys


HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[1]
STUDY = FIXED / "operator/study"
FILES = {
    "Detail.json": "a409dfc27a460d6098d73dc199f7bf66770ffb05c2e71d6f91f67dc5c8b4270f",
    "Observations.json": "fcf6386d1c9855cda1f732c2bddd09c509cc4ff65e0e98b8c87d364438cd4cb3",
    "Research.json": "b3d42a179cbcfc0a405af8da6d061b0c1b8bafde73db5a1c835e2e8682c3314c",
    "Round1.json": "56e5b2b6eb6e1a40dd053dd233c1b0dc59c50225ff372aecee0d44c2bf46e224",
    "Round2.json": "c786624f7134dc62c5dcbf7f6e677ff5232540a79b415724921aad985d688511",
    "Round3.json": "1630197367454ea60c47322aa4aeb8ff17d1aa1e90fff33715637c48a27aea05"}
REGISTRY = {
    "Preflight.json":"826872afd5d7d7b2af500f7d08e845b324de418d244751e3a686150c0528128e",
    "Seals.json":"c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8",
    "release.py":"4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897",
    "Registered.md":"5bcb148fc0e7284ae4335fabe14f2c92fae6b748d6702473c566b28a19bf1c7d"}
FROZEN = {
    "binding/reader.py":"1b50a53c86d5a6917e956d668767f9bb06ef2d6c4f45ac2b1b1f21843a6c0f8a",
    "audit/audit.py":"976abb00e3f626f4f3ad67d28f82e9aea65ef08a391f257aa9c521e0021c6652"}
ADAPTERS = dict(discover="opportunity/discovery/discover.py", safety="execution/screen/public_safety.py",
                observe="robustness/observations/public_observations.py", route="routing/control/dispatcher.py",
                collector="dataset/field/collector.py")
EVIDENCE = ("protocol/Protocol.md", "protocol/accounting.py", "protocol/controls/schedule.py",
            "field/Reader.json", "field/Input.md", "field/second.py", "field/controls/adapter.py")
LOCAL = ("lead/check.py","coverage/check.py","critic/check.py","verify.py","Owners.json","Review.md")


def need(value):
    if not value:
        raise AssertionError("closed evidence check failed")


def pinned(root, names):
    result = {}
    for name, expected in names.items():
        p = root/name
        need(p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root.resolve()))
        value = p.read_bytes()
        need(sha256(value).hexdigest() == expected)
        result[name] = value
    return result


def unique(pairs):
    result = dict(pairs)
    need(len(pairs) == len(result))
    return result


def parse(data):
    return json.loads(data, object_pairs_hook=unique)


def canonical(obj):
    return (json.dumps(obj, indent=1, ensure_ascii=True, sort_keys=True, allow_nan=False)+"\n").encode("ascii")


def proof():
    need(__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated
         and sys.flags.no_site and sys.dont_write_bytecode)
    files = pinned(STUDY/"one", FILES)
    registry = pinned(STUDY, REGISTRY)
    pinned(HERE.parent, FROZEN)
    pre, seals = parse(registry["Preflight.json"]), parse(registry["Seals.json"])
    need(seals == FILES and pre["network"] is False and pre["offline_pass"] is True)
    need(pre["negative_fields"] == 19 and len(pre["cases"]) == 22)
    release = pre["release"]
    need(release["code"] == REGISTRY["release.py"] and release["plan"] == REGISTRY["Registered.md"])
    need(release["pins"] == {k:sha256((FIXED/file).read_bytes()).hexdigest()
                             for k,file in ADAPTERS.items()})
    need(release["readers"] == {k:sha256((FIXED/"evidence50"/k).read_bytes()).hexdigest()
                                for k in EVIDENCE})
    research, detail, obs = (parse(files[k]) for k in ("Research.json","Detail.json","Observations.json"))
    # Bind the packet again by direct concatenation rather than relying on the
    # frozen reader's comparison in the opposite direction.
    stamp = research["sealed_us"]
    need(files["Research.json"] == canonical(dict(release, sealed_us=stamp, start_us=stamp+5_000_000,
                                                 until_us=stamp+1_805_000_000)))
    prior, ledger, requests = FILES["Research.json"], [], []
    for group in range(1,4):
        name = f"Round{group}.json"
        block = parse(files[name])
        need(block["previous"] == prior and block["halt"] is None and len(block["cycles"]) == 4)
        need([c["position"] for c in block["cycles"]] == list(range(group*4-3, group*4+1)))
        ledger.extend(block["cycles"])
        requests.extend(block["requests"])
        prior = sha256(files[name]).hexdigest()
    need(detail["terminal"] == prior and detail["halt"] is None and detail["authorization"] is False)
    need(canonical(requests) == canonical(detail["requests"]) and files["Observations.json"] ==
         canonical(dict(cycles=ledger, start_us=research["start_us"], until_us=research["until_us"])))
    packet = run_path(str(HERE.parent/"binding/reader.py"))["check"](files, release, seals=seals)
    timecheck = run_path(str(HERE.parent/"audit/audit.py"))["check"](obs["cycles"], detail["details"], requests)
    need(packet["ok"] and packet["seals_verified"] and packet["sha256"] == FILES and not packet["complete"])
    need(packet["counts"]["known_cycles"] == packet["counts"]["partial_screens"] == 12 and
         not any(packet["counts"][k] for k in ("unknown_rows","missing_diagnostics","missing_statuses")))
    need(timecheck["ok"] and timecheck["complete"] and timecheck["counts"] ==
         dict(rows=36, price=4, entry=5, sale=0, failures=5, pairs=0))
    owners = parse((HERE/"Owners.json").read_bytes())
    need([v["id"] for v in owners] == ["dataset","coverage","critic"])
    need([v["file"] for v in owners] == list(LOCAL[:3]))
    reviews = {group:run_path(str(HERE/group/"check.py"))["check"](files.copy())
               for group in ("lead","coverage","critic")}
    need(all(sha256(data).hexdigest() == FILES[k] for k,data in files.items()))
    hashes = {k:sha256((HERE/k).read_bytes()).hexdigest() for k in LOCAL}
    return dict(registry=REGISTRY, frozen=FROZEN, packet=packet, timing=timecheck,
                adapters_matched=len(ADAPTERS), protocol_files_matched=len(EVIDENCE),
                independent=reviews, review_files=hashes, network_calls_by_review=0, decision_authority=False)


def encode():
    return (json.dumps(proof(), sort_keys=True, indent=2, allow_nan=False)+"\n").encode("ascii")


def verify():
    raw = (HERE/"Result.json").read_bytes()
    known = parse(raw)["review_files"]
    need(known.keys() == set(LOCAL))
    pinned(HERE, known)
    need(encode() == raw)
    return dict(verified=True, result_sha256=sha256(raw).hexdigest(), files_checked=6,
                timing_complete=True, discovery_complete=False)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
