"""Verify frozen inputs, known cases, month-end agreement and local document links."""
from pathlib import Path
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
import sys

here = Path(__file__).resolve().parent
assert sys.version_info[:2] == (3, 12)


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


assert digest(here / "Model.json") == "f7970d3bcb4c81dbd72a086c4400401f7d7781cbe83d21a95d257491a5f736ed"
assert digest(here / "Plan.md") == "946a26276f681861ca9f8ed59be02e967547641ac26623e26b1e16a69281771a"
assert digest(here / "challenge/Plan.md") == "595af034ec4beca0c0b87c48212076c2e436a0974635a6837d2ea4475d1c0239"
checks = read(here / "challenge/Results.json")
assert len(checks) == 13 and all(not r["difference"] for r in checks)
assert sum(r["group"] == "planted" and not r["library_agrees"] for r in checks) == 8
assert sum(r["group"] == "control" and r["library_agrees"] for r in checks) == 2
assert sum(r["group"] == "blind spot" and r["checklist_agrees"] for r in checks) == 1
separate = read(here.parent / "independent/Independent.json")["license"]
assert separate["input_sha256"] == digest(here / "Model.json")
base = read(here / "Economics.json")[0]
assert base["required_active"] == separate["limits"]["required_no_setup"] == 21
assert base["steady_economic"] == separate["limits"]["mature_ceiling_net"]
comparisons = 0
for left, right in zip(base["monthly"][:16], separate["base"]["months"], strict=True):
    assert left["month"] == right["month"]
    for a, b in [("active","active"), ("cash_balance","running_cash"), ("economic_balance","running_net"),
                 ("invoiced","accrued"), ("collected_after_fees","proceeds")]:
        assert abs(left[a] - right[b]) <= 0.005001, (left["month"], a)
        comparisons += 1
assert comparisons == 80
links = 0
for p in here.rglob("*.md"):
    for rel in re.findall(r"\]\(([^)]+)\)",p.read_text(encoding="utf-8")):
        if not rel.startswith("https://"):
            assert (p.parent / rel).resolve().is_file(), rel
            links += 1
files = {p.relative_to(here).as_posix():digest(p) for p in sorted(here.rglob("*"))
         if p.is_file() and p.name != "Verified.json"}
receipt = dict(as_of_utc=datetime.now(timezone.utc).isoformat(), python=sys.version.split()[0],
               matched_monthly_fields=comparisons, matched_checklist_examples=len(checks),
               independent_reproduction="Independent team's 16 base months only, not field accuracy or sales",
               checked_links=links, sha256=files)
(here / "Verified.json").write_text(json.dumps(receipt,indent=2) + "\n",encoding="utf-8")
print(comparisons, "monthly fields checked", links, "local links checked", len(files), "files hashed")
