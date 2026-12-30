"""Offline proof on synthetic decisions and pinned source definitions only."""
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
TRIAL = HERE.parent / "operator/trial01"
SOURCES = {
    "core/storage.py":"05aa5782f3628dc4530c3799d7a5dad59d0d677362c491d23f39671079b49948",
    "data/entry_quotes.py":"2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
    "agents/risk.py":"71896e665a3c56ad2041e4660cf2f9c9a3b78d2a449cd0d8f53035d0b15d7dee",
}


def need(ok):
    if not ok:
        raise AssertionError("linkage proof mismatch")


def run(name):
    return run_path(str(HERE / name))


def verify():
    need(sys.version_info[:2] == (3,12) and sys.dont_write_bytecode
         and sys.flags.no_site and sys.flags.isolated)
    owners = json.loads((HERE / "Owners.json").read_bytes())
    need(len(owners) == 3 and {r["id"]:r["file"] for r in owners}
         == {"dataset":"validator.py", "coverage":"coverage/check.py", "critic":"critic/check.py"})
    for ref in re.findall(r"\]\(([^)]+)\)", (HERE / "Review.md").read_text("utf-8")):
        need((HERE / ref).resolve().is_relative_to(HERE.parent) and (HERE / ref).is_file())
    for name, pin in SOURCES.items():
        need(sha256((TRIAL / name).read_bytes()).hexdigest() == pin)
    reader = (TRIAL / "data/entry_quotes.py").read_text("utf-8")
    need("c, USDC, c.mint, int(units)" in reader and "c, c.mint, USDC, tokens" in reader)
    source = run("coverage/check.py")["check"]()
    probe = run("critic/check.py")["check"]()
    need(source["market_cases"] == probe["source_control"]["reference_cases"] == 18)
    need(probe["controls"] == 6 and probe["rejected"] == 110)
    first = HERE / "First-conflict.txt"
    need(sha256(first.read_bytes()).hexdigest() ==
         "3f55ae1070a9c9d325540a11094226ed92c0e4cd3185f13d9b108f7c2c96c976")
    fixture = run("fixtures.py")
    old = run(first)["summarize"]
    current = run("validator.py")["summarize"]
    row, target = fixture["example"]()
    at = row["at"]
    for key in ("migration_mint","migration_pool"):
        other, _ = fixture["example"]("B")
        other["evidence"][key] = row["evidence"][key]
        lines = list(map(json.dumps, (row,other)))
        need(old(lines,target,at)["linked"] == 1 and current(lines,target,at)["linked"] == 0)
    line = json.dumps(row)
    need(current([line],target,at + 54)["linked"] == 1)
    need(current([line],target,at + 54.001)["linked"] == 0)
    # Positive risk votes do not mean that the whole committee approved.
    row["votes"][0]["vote"] = "NO"
    row.update(yes=9, approved=False, event="skip")
    skipped = current([json.dumps(row)],fixture["anchor"](row),at)
    need(skipped == {"linked":1,"approved_in_linked_row":0,"provider_pairs_verified":0,
                     "fresh_sales":0,"live_authority":False})
    return {"matrix_cases":18, "independent_controls":probe["controls"],
            "independent_rejections":probe["rejected"], "migration_conflicts_fixed":2,
            "authenticated_pairs":0, "fresh_sales":0, "authority":False}


if __name__ == "__main__":
    print(json.dumps(verify(),sort_keys=True))
