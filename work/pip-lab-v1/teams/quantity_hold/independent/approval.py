"""Pin an explicitly released public archive manifest without opening any bars."""
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
VENUE = LAB / "venue_public"
COINS = "BNB BTC ETH SOL TAO XRP ZEC".split()


def verify(test, error):
    if not test:
        raise ValueError(error)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def save(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(data, out, indent=2, sort_keys=True)
        out.write("\n")


def read_metadata(name, expected):
    content = (VENUE / name).read_bytes()
    verify(sha256(content).hexdigest() == expected, "manifest or collection protocol changed")
    return json.loads(content)


def main():
    verify(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "use Python 3.12 -B")
    verify(len(sys.argv) == 2, "specify the approved manifest hash")
    approved = sys.argv[1]
    verify(len(approved) == 64 and len(bytes.fromhex(approved)) == 32, "manifest hash format")
    manifest = read_metadata("Manifest.json", approved)
    protocol = read_metadata("Freeze.json", manifest["seal"])
    first = json.loads((VENUE / "Started.json").read_bytes())
    sealed = json.loads((HERE / "Seal.json").read_bytes())
    replica_ms = int(datetime.fromisoformat(sealed["frozen"]).timestamp() * 1000)
    verify(first["seal"] == manifest["seal"] and replica_ms <= protocol["time"] <= first["time"],
           "calculation must predate collection")
    verify(protocol["files"]["collect.py"] == digest(VENUE / "collect.py"), "collector changed")
    verify(sorted(manifest["files"]) == [coin + ".csv" for coin in COINS], "membership")
    verify(all(0 <= manifest["missing"][coin] <= 12504 for coin in COINS), "hour counts")
    expected = {coin: manifest["files"][coin + ".csv"] for coin in COINS}
    verify(all(len(value) == 64 and len(bytes.fromhex(value)) == 32 for value in expected.values()),
           "CSV hashes")
    key = "teams/quantity_hold/independent/Seal.json"
    if key in protocol["protocols"]:
        verify(protocol["protocols"][key] == digest(HERE / "Seal.json"), "independent seal changed")
    save(HERE / "Approved.json", expected)
    saved = dict(at=datetime.now(UTC).isoformat(), manifest=approved, collector=manifest["seal"],
                 calculated_ms=replica_ms, protocol_ms=protocol["time"], collection_ms=first["time"],
                 independent_seal_in_collection_protocol=key in protocol["protocols"],
                 csv_hashes=digest(HERE / "Approved.json"), missing=manifest["missing"],
                 stopped=manifest["stopped"], script=digest(Path(__file__)))
    save(HERE / "Approval.json", saved)
    print(saved)


if __name__ == "__main__":
    main()
