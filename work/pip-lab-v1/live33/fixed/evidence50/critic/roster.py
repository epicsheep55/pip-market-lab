"""Check the two archived phases as files. No study program is imported."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import re


LIVE = Path(__file__).resolve().parents[3]
SOURCES = {
    "live33/fixed/Brief.md": "dd9d40248324e2fc8001079bcc65480900c53d1c5b0606a4265858c23444a9d1",
    "live33/operator/Roster.json": "7b9f5d653fbfd935ea5ab5bb5858ae6b5d5515473ddcc069cfb0b3ef0a9eb27d",
}
MANIFEST = "3fe72cb84ef16283e52609e9e48b029ff20af89058c4550e79aa56da8deaf691"


def require(condition, label):
    if not condition:
        raise ValueError(label)


def proof():
    for name, digest in SOURCES.items():
        require(sha256((LIVE.parent / name).read_bytes()).hexdigest() == digest, name)
    brief = (LIVE/"fixed/Brief.md").read_text(encoding="utf-8")
    roles = re.findall(r"^- (\w+), (\w+) and (critic) ", brief, re.M)
    r = json.loads((LIVE/"operator/Roster.json").read_bytes())
    teams = [(t["lead"], t["specialist"], t["critic"]) for t in r["teams"]]
    require(len(roles) == 11 and Counter(roles) == Counter(teams), "brief / roster")
    require(len({t[0] for t in teams}) == len({t["task"] for t in r["teams"]}) == 11,
            "lead or scope reused")
    require(r["roadmap_owner"] == "evidence50" and r["not_a_measure_of_concurrency"] is True,
            "scope or concurrency")
    phases = {"investigation": LIVE, "field": LIVE/"field"}
    require(r["delivery_phases"] == len(phases), "phase count")
    records = {(a["phase"], a["owner"]): a for a in r["records"]}
    require(len(records) == len(r["records"]) == 66, "repeated or missing role in phase")
    manifest, absent, owners = {}, [], Counter()
    direct, notes = 0, 0
    for lead, aide, critic in roles:
        names = {lead: "/root/"+lead, aide: "/root/"+lead+"/"+aide,
                 critic: "/root/"+lead+"/"+critic}
        for phase, root in phases.items():
            directory = root / lead
            listing = directory/"Owners.json"
            note = directory/"Handoffs.md"
            for src in (listing, note):
                if src.is_file():
                    manifest[src.relative_to(LIVE).as_posix()] = sha256(src.read_bytes()).hexdigest()
            entries = json.loads(listing.read_bytes())
            links = set()
            if note.is_file():
                text = note.read_text(encoding="utf-8", errors="replace")
                require(aide in text.lower() and critic in text.lower(), "unnamed roles in "+str(note))
                links = set(re.findall(r"\]\(([^)]+)\)", text))
                notes += 1
            else:
                absent.append(directory.relative_to(LIVE).as_posix())
            seen = set()
            for a in entries:
                owner = names.get(a["id"], a["id"])
                require(owner in names.values() and owner not in seen, "foreign or duplicate owner")
                seen.add(owner)
                record = records[phase, owner]
                path = (directory / a["file"]).resolve()
                require(path.is_relative_to(directory) and path.relative_to(LIVE).as_posix() == record["file"],
                        "misplaced proof")
                require(a["task"].strip() and a["task"] == record["task"], "task differs")
                require(path.is_file() and path.stat().st_size > 0 and
                        sha256(path.read_bytes()).hexdigest() == record["digest"], "proof differs")
                owners[owner] += 1
                direct += a["file"] in links
            require(seen == set(names.values()), "missing role")
    pin = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    require(pin == MANIFEST, "team metadata changed since review")
    require(len(owners) == r["distinct_assignments"] == 33 and set(owners.values()) == {2},
            "same team expected in both phases")
    for key in ("task", "file", "digest"):
        require(len({a[key] for a in records.values()}) == len(records), "duplicate "+key)
    return dict(checks=sum(owners.values()), teams=len(teams), roles=len(owners),
                phases=list(phases), distinct_proofs=len(records), owner_lists=len(manifest)-notes,
                handoff_notes=notes, missing_notes=absent, direct_proof_links=direct,
                decisions_verified=False, simultaneous_activity=None,
                decision="The two archived phases match the named roster and proof digests.",
                disproof="Two files per role cannot establish 66 contributors, concurrent activity or delivery in the fixed phase.",
                next_test="Check fixed-phase handoffs separately when that work is sealed.")
