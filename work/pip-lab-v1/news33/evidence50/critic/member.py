"""In-memory membership tests for two pinned shared-document exceptions."""
from copy import deepcopy
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
import json
import re


PINS = {"robustness": "32c46d5eae8896c2a44db1eb55e84819ea4820cee201da8bc8eb1191633df5fb",
        "execution": "f8af90f5e1bf1a45706b96b776bf51ddaa38492e5618ea577de5a43911069089"}


def proof(audit):
    failures, checks = [], 0

    def test(name, batch, accept=False):
        nonlocal checks
        checks += 1
        try:
            result = audit(deepcopy(batch), "2026-12-30T16:06:00Z")
        except ValueError:
            if accept:
                failures.append([name, "rejected original"])
        except Exception as error:
            failures.append([name, type(error).__name__])
        else:
            if not accept:
                failures.append([name, "accepted mutation"])
            elif ([r["id"] for r in result] != sorted(e["id"] for e in batch)
                  or any(r["available_utc"] != batch[0]["seen_utc"] for r in result)):
                failures.append([name, "changed membership or time"])

    for team, pin in PINS.items():
        raw = (Path(__file__).resolve().parents[2]/team/"Events.json").read_bytes()
        if sha256(raw).hexdigest() != pin:
            raise ValueError("membership inputs changed")
        events = json.loads(raw)
        test(team+" originals", list(reversed(events)), True)
        member, other = events[:2]
        earlier = datetime.fromisoformat(member["seen_utc"]) - timedelta(seconds=1)
        alternate = "https://reports.fixture.example/ordinary"
        changes = {
            "issuer_id": dict(listings=[member["listings"][0] |
                              {"instrument_id": other["listings"][0]["instrument_id"]}]),
            "id": dict(id="us-fictional-ordinary"),
            "earlier": dict(seen_utc=earlier.strftime("%Y-%m-%dT%H:%M:%SZ")),
            "fragment": dict(url=member["url"]+"#unverified"),
            "new_url": dict(url=alternate),
            "fact": dict(fact=other["fact"]),
            "source": dict(source="Ordinary issuer report"),
        }
        if team == "robustness":
            pattern = r"\b[0-9]{10}-[0-9]{2}-[0-9]{6}\b"
            replacement = re.search(pattern, other["fact"]).group()
            changes["accession"] = dict(fact=re.sub(pattern, replacement, member["fact"]))
        for label, patch in changes.items():
            edited = member | patch
            if edited == member:
                raise ValueError("ineffective mutation")
            test(team+" "+label+" singleton", [edited])
            test(team+" "+label+" shared", [edited, *events[1:]])
        # Two new documents with the same ordinary URL cannot inherit the
        # shared-link privilege simply by copying the archive's descriptions.
        copies = [e | dict(url=alternate, id="us-fictional-"+str(i), source="Ordinary issuer report")
                  for i, e in enumerate(events[:2])]
        test(team+" ordinary twins", copies)
    return dict(checks=checks, passed=checks-len(failures), failures=failures)
