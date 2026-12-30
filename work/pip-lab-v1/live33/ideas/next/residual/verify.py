"""Only published study design documents, no ledgers or market series."""
from hashlib import sha256
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[3]
REFERENCES = (
    "teams/ratchet/Protocol.md", "progress50/transfer/Plan.md", "progress50/source/Plan.md",
    "progress50/robustness/round27/Scope.md", "progress50/ideas/round27/Plan.md",
    "progress50/ideas/round51/Plan.md", "progress50/robustness/round61/Scope.md",
    "progress50/lookup/README.md", "relay128/ideas/Plan.md", "relay128/dataset/Review.md",
    "relay33/evidence50/Review.md", "relay33/dataset/Review.md", "relay33/ideas/Review.md",
    "live33/ideas/Freeze.md",
)


def inventory():
    refs = {name: (LAB/name).read_bytes() for name in REFERENCES}
    round27 = refs["progress50/ideas/round27/Plan.md"].decode("utf8")
    assert all(term in round27 for term in ("nine-method", "nonempty", "receipt of both inputs",
                                            "independently determines eligibility", "24 hours"))
    assert b"PIP-426" in refs["progress50/robustness/round61/Scope.md"]
    assert b"PIP-440" in refs["live33/ideas/Freeze.md"]
    return {"scope_sha256":sha256((HERE/"Scope.md").read_bytes()).hexdigest(),
            "documents":{name:sha256(data).hexdigest() for name,data in refs.items()},
            "prices_read":0,"outcomes_calculated":0,"calendar_certified":False}


def verify():
    if not __debug__ or inventory()!=json.loads((HERE/"Sources.json").read_bytes()):
        raise ValueError("Source inventory requires review.")
    print("Prospective scope and 14 published design references verified.")


if __name__=="__main__":
    verify()
