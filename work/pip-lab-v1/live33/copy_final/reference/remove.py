"""Three companion file-identity checks. No global filesystem hooks."""
import hashlib
import json
import os
import runpy
from pathlib import Path
from types import FunctionType


def verify():
    helper = Path(__file__).resolve().with_name("verify.py")
    expected = "88cd9a22172ba7d2dfe3b18217770081d033edba4e3145076a9f31ebea37821f"
    if helper.resolve() != helper or hashlib.sha256(helper.read_bytes()).hexdigest() != expected:
        raise ValueError("revision of evidence helper has changed")
    fixture = runpy.run_path(str(helper))
    require, original = fixture["require"], fixture["trial"]
    code = fixture["scope"]()
    rows = [original(code, True, "before_publish", fixture["BEFORE"])]

    class FixturePath(type(helper)):
        def unlink(self, *args, **kwargs):
            if self.name == "synthetic.txt" and self.parent.name == "candidate":
                require(self.resolve().parents[2] == helper.parent, "fixture root")
                owner = self.parents[1] / "independent.txt"
                require(owner.resolve() == owner and owner.read_bytes() == payload, "owner file")
                require(self.read_bytes() == fixture["AFTER"] and
                        fixture["identity"](self) != fixture["identity"](owner), "separate objects")
                os.replace(owner, self)
            return super().unlink(*args, **kwargs)

    trial = FunctionType(original.__code__, dict(original.__globals__, Path=FixturePath))
    for payload in (fixture["AFTER"], fixture["OTHER"]):
        rows.append(trial(code, False, "before_unlink", payload))
    require(all(row["new_manifest"] and row["rollback_manifest"] and not row["owner_retained"]
                for row in rows), "missing owner-loss witness")
    return dict(status="HOLD", synthetic_cases=rows, owner_losses=len(rows),
                installer_calls=0, restarts=0)


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
