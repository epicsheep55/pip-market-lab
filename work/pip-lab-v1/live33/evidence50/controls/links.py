"""PIP-460. Audit named handoff links and claims only. Never open peer files."""
from pathlib import Path
import re


LIVE = Path(__file__).resolve().parents[2]
HANDOFF = LIVE / "evidence50/next/Handoff.md"
LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
LIMITS = {
    "evidence50": "same independently reviewed sale",
    "execution": "Neither certifies market time",
    "costs": "target’s identity, lot and cost records",
    "robustness": "needs fresh matching reports",
    "ideas": "Missing legs remain unresolved",
    "routing": "cannot establish a provider call",
    "opportunity": "require repeated comparable reviews",
    "validation": "cannot establish the chosen pair",
    "dataset": "adds no unseen date",
    "visual": "cannot verify a current quote",
    "challenge": "is a recheck",
}


def proof():
    checks = 0

    def check(ok, label):
        nonlocal checks
        if not ok:
            raise ValueError(label)
        checks += 1

    brief = (LIVE / "Brief.md").read_text(encoding="utf-8")
    handoff = HANDOFF.read_text(encoding="utf-8")
    assignments = re.findall(r"^\| (\d+) \| (\w+) \|", brief, re.M)
    leads = [lead for _, lead in assignments]
    check([int(number) for number, _ in assignments] == list(range(460, 471)), "assignment IDs")
    check(set(leads) == set(LIMITS), "assigned leads")
    labels = {"Evidence" if name == "evidence50" else name.title(): name for name in leads}
    rows = [line.strip("|").split("|") for line in handoff.splitlines()
            if line.startswith("| ") and not line.startswith("| Team |")]
    check(len(rows) == len(labels) and all(len(row) == 3 for row in rows), "handoff shape")
    check({row[0].strip() for row in rows} == set(labels), "distinct team rows")
    check("does not certify installation or live readiness" in handoff, "readiness limit")
    targets = set()

    def resolve(link, owner):
        check(not re.search(r"[:\\?#%]", link) and not link.startswith("/"), "local link")
        target = (HANDOFF.parent / link).resolve(strict=True)
        parts = target.relative_to(LIVE).parts
        check(parts[0] == owner and target.is_file(), "wrong owner or missing target " + link)
        check(target not in targets, "repeated target " + link)
        targets.add(target)
        return parts[1:]

    outside_next, plan_labels, limit_only = [], [], []
    for team, existing, followup in rows:
        lead = labels[team.strip()]
        refs = [LINK.findall(cell) for cell in (existing, followup)]
        check(all(len(group) == 1 for group in refs), "one link per evidence column " + lead)
        resolve(refs[0][0][1], lead)
        path = resolve(refs[1][0][1], lead)
        if path[0] != "next":
            outside_next.append(lead)
        if path[-1] in ("Plan.md", "Scope.md"):
            plan_labels.append(lead)
        text = LINK.sub(r"\1", existing + " " + followup)
        check(LIMITS[lead] in text, "missing reviewed limitation " + lead)
        check(not re.search(r"\b(ready|live|deployed|installed|operational|running|online)\b",
                            text, re.I), "recheck operational wording " + lead)
        # A wording count only. A limitation may still imply a useful next step.
        if not re.search(r"\b(needs?|requires?|lacks?)\b", followup, re.I):
            limit_only.append(lead)

    table_links = len(targets)
    outside = "\n".join(line for line in handoff.splitlines() if not line.startswith("|"))
    for _, link in LINK.findall(outside):
        check(resolve(link, "evidence50")[0] == "critic", "non-table reviewer link")
    check(table_links == 22 and len(targets) == 24, "all named links")
    return {
        "checks": checks,
        "teams": len(rows),
        "peer_links": table_links - 2,
        "evidence_row_links": 2,
        "critic_links": len(targets) - table_links,
        "links_resolved": len(targets),
        "followup_outside_next": outside_next,
        "plan_or_scope_filename": plan_labels,
        "limit_without_explicit_need_verb": limit_only,
        "decision": "Every team has distinct local links and a stated limitation. No row claims operational readiness.",
        "disproof": "A named plan, file or additional staged source cannot demonstrate deployment or supply missing candidate evidence.",
        "next_test": "Review direct evidence for each stated limitation before changing the readiness claim.",
        "limits": "Only named paths, team labels and handoff wording checked. The wording count uses need, require or lack. No inference about uncited files or peer results.",
    }
