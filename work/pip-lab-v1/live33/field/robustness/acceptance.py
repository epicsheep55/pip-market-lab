"""Offline release recheck, using only the sanitized operator receipts and staged code."""
import sys, json, hashlib, math
from pathlib import Path
from collections import Counter

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / "operator"
FIRST = 17738
EXPECTED = {
    "Baseline.json": "0fb7893892e0d3537234b1f094945bd8233d3eeb32f0d369352fa7c7b8c56fae",
    "trial02.json": "b730ee2beff8ba2f4b5ef48ea1a803f35bfad87aac26382e8862853cbb57bed0",
    "switch4.py": "88f605a749dce4938dd84b5d90103228597b8ef4d1bb26278b91a80cd91a75f8",
    "deploy_files3.py": "0538462e4c81738595d9dad188557279cd3c42c2f44371649936f462428e0686",
    "installed.json": "be10f8727ba692b7e2cc0cd337808e49437b19e39f19127da7fdbd4020b8e6c0",
    "First.json": "ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517",
    "ready.json": "6cedb76daab5af1edcda971cf12a08637c4fcc6ad728be8a058e3c1318509ac3",
    "tests02.json": "8b04e7f4e4f560a6c8432770a46696d723e88b65a8dc69b86ef8ad36c614a1d1",
    "screens/17738.json": "060a7ec875e2b32fa64526a41b89e37f5e7745093a59bd8d93d0aee35cc1b57d",
}

def check(ok, label):
    if not ok:
        raise ValueError(label)

def digest(name):
    return hashlib.sha256((DATA / name).read_bytes()).hexdigest()

def load(name):
    return json.loads((DATA / name).read_bytes())

def release():
    for key, h in EXPECTED.items():
        check(digest(key) == h, key)
    old, new = load("Baseline.json"), load("trial02.json")
    tests, install, first, ready = map(load, ("tests02.json","installed.json","First.json","ready.json"))
    check(len(old) == 330 and len(new) == install["verified_sources"] == 337 and old.keys() < new.keys(), "manifest counts")
    changed = {k for k in new if new[k] != old.get(k)}
    check(changed == set(install["changed"]) and len(changed) == len(install["changed"]) == 14, "diff")
    # Only these 14 changed public source files. No state or local configuration.
    for name in changed:
        check(name.startswith(("core/","data/","dashboard/","tests/")) and
              name.endswith((".js",".py")) and ".." not in name, "unexpected source")
        check(digest("trial02/" + name) == new[name], name)
    check(install["manifest"] == ready["verified"] == tests["manifest"] == EXPECTED["trial02.json"], "binding")
    check(all(install[k] is True for k in ("disarmed","stopped_between_scans","unchanged_account_while_copying")), "switch")
    check(install["before_cycle"] + 1 == first["cycle"] == ready["first_observed_cycle"] == FIRST, "pinned cycle")
    check(ready["independent_readiness"] is True and ready["watch_only"] is True and ready["cycle"] >= FIRST, "watch")
    check(install["prior_warning_count"] == ready["warnings"] == 104, "warning count")
    check(install["at"] < first["published"] <= first["at"] <= ready["at"], "sequence")
    screen = load(f"screens/{FIRST}.json")
    check(first["published"] == screen["at"] and first["cycle"] == screen["cycle"], "first screen")
    for k,v in first["counts"].items():
        if k != "now_ms":
            check(type(v) is type(screen["counts"][k]) and v == screen["counts"][k], "first "+k)
    check(first["counts"]["now_ms"] == math.ceil(1000*first["at"]) <= screen["counts"]["now_ms"],"sample order")
    check(first["approved"] == screen["row_counts"]["approved"] == screen["row_counts"]["entered"] == 0, "no entry")
    check(sum(first["vote_counts"]) == screen["row_counts"]["ballots"] == 36, "first ballots")
    check(first["skipped"] == screen["skipped"] and first["failed"] == screen["failed"],"checks")
    return dict(tests=install["tests"],source_hashes=len(changed),added=len(new)-len(old),
                replaced=len(changed)-len(new)+len(old), first=FIRST,ready=ready["cycle"],
                install_to_publish_s=round(first["published"]-install["at"],3),
                observe_to_ready_ms=round(1000*(ready["at"]-first["at"]),3),
                ready_healthy=ready["healthy"],first_quote_health=screen["quote_health"],
                first_technical_pass=screen["technical_pass"],first_vetoes=first["vetoed"])
