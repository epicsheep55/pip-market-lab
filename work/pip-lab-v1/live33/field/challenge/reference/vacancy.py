"""Separate follow-up for the gap between displacing and publishing a file."""

import hashlib
import json
from pathlib import Path
import runpy


def verify():
    helper = Path(__file__).resolve().with_name("verify.py")
    expected = "f9982b50acd941bb41f965ca8f55e2992b7ac2920cfea0cc79719628694ec776"
    if helper.resolve() != helper or hashlib.sha256(helper.read_bytes()).hexdigest() != expected:
        raise ValueError("unexpected helper revision")
    fixture = runpy.run_path(str(helper))
    code = fixture["primitives"]()
    require = fixture["require"]
    rows = []
    for timing in ("vacant_publish", "vacant_rollback"):
        for tag in ("DIFFERENT", "PRIOR", "INCOMING"):
            row = fixture["trial"](code, True, timing, fixture[tag])
            require(row["owner_retained"] and not row["restore_returned"], "unprotected owner")
            require(row["publish_returned"] == (timing == "vacant_rollback"), "publish result")
            require(row["new_manifest"] == (timing == "vacant_rollback" or tag == "INCOMING"),
                    "published bytes")
            require(row["rollback_manifest"] == (tag == "PRIOR"), "restored bytes")
            rows.append(row)
    return dict(status="PASS vacancy preservation", source_sha256=fixture["PIN"],
                followup_cases=rows, owner_retained=len(rows), owner_losses=0,
                original_and_incoming_retained=len(rows), equal_prior_manifest_despite_refused_restore=2,
                installer_calls=0, restarts=0)


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
