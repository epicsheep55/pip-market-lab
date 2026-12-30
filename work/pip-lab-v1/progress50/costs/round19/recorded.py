"""Read archived account references without importing the lookup or replaying trades."""
import csv
from hashlib import sha256
import io
import json
from pathlib import Path

P = Path(__file__).resolve().parents[2]
RELEASE = "f0c4148b67071fc6071a84005b928ca8712c8c1a4494b09f5c6d4ff68854c044"
AGREEMENT = "4ededfd75edc1cf47b7312b2c9037189c600852a5ad6f5a5079fcedb87b861c5"


def read(name, digest):
    raw = (P / name).read_bytes()
    assert sha256(raw).hexdigest() == digest, name
    if name.endswith(".json"):
        return json.loads(raw)
    return list(csv.DictReader(io.StringIO(raw.decode("ascii")), strict=True))


def accounts(path, receipt):
    rows = read(path, receipt["files"][Path(path).name])
    result = {}
    for r in rows:
        if r.get("strategy", "plurality") != "plurality":
            continue
        key = (r["period"], r.get("omitted", "full"), r["micro"])
        assert key not in result and r["unresolved"] == "0" and int(r["sales"]) > 0
        result[key] = r
    return result


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    archive = read("lookup/Catalog.json", RELEASE)
    missing = read("continuation/Missing-agreement.json", AGREEMENT)
    restricted = read("continuation/Missing-receipt.json", missing["first"])
    pins = read("continuation/Missing-input.json", restricted["pins"])
    controls = read("support/Limited.json", pins["baseline"])
    agreement = read("continuation/Agreement.json", pins["agreement"])
    continuation = read("continuation/Receipt.json", agreement["operator"])
    frozen = read("continuation/Inputs.json", continuation["seal"])["frozen"]
    aligned = read("support/Agreement.json", frozen["support/Agreement.json"])
    daily = read("support/Receipt.json", aligned["ledger"])
    assert aligned["aligned"] and agreement["skipped_unresolved"] == 0
    method = read("support/Account-method.json", daily["seal"])
    availability = read("support/Availability-inputs.json", pins["picks"])
    stamp = frozen["support/Choices.json"]
    assert stamp == method["support/Choices.json"] == availability["inputs"]["Choices.json"]
    picks = read("support/Choices.csv", read("support/Choices.json", stamp)["lists"])
    schedules = read("support/Availability-schedules.csv", availability["files"]["Availability-schedules.csv"])
    registry = {(r["period"], r["label"]): r for r in archive["registry"]}
    assert len(registry) == len(archive["registry"]) == 98
    assert not any(r["new"] for r in registry.values())
    assert sum(len(r["continuation"]) for r in registry.values()) == 40
    assert sum(len(r["daily"]) for r in registry.values()) == 244
    base = accounts("support/Accounts.csv", daily)
    extended = accounts("continuation/Accounts.csv", continuation)
    limited = accounts("support/Limited-accounts.csv", controls)
    excluded = accounts("continuation/Missing-accounts.csv", restricted)
    assert base.keys() == extended.keys() and len(base) == 12
    assert limited.keys() == excluded.keys() and len(limited) == 32
    checked = set()
    for s in schedules:
        period, omit = s["period"], s["omitted"]
        assert period in ("early", "later")
        full = omit == "full"
        label = "plurality" if full else "blocked/" + omit.lower().replace("+", "_")
        entry = registry[period, label]
        assert entry["scope"] == ("all" if full else label)
        assert entry["signature"] == s["sha256"]
        if full:
            seq = [r["plurality"] for r in picks if r["period"] == period]
            assert sha256(",".join(seq).encode("ascii")).hexdigest() == entry["signature"]
            assert (len(seq), sum(map(bool, seq))) == (int(s["reviews"]), int(s["nominations"]))
            print(period, len(seq), "reviews,", sum(map(bool, seq)), "picks")
        fees = {"0", "200", "310", "3100"} if full else {"0", "200"}
        assert entry["daily"].keys() == entry["continuation"].keys() == fees
        for f in fees:
            key = period, omit, f
            assert key not in checked
            checked.add(key)
            assert entry["daily"][f] == ("support/Accounts.csv" if full else "support/Limited-accounts.csv")
            assert entry["continuation"][f] == ("continuation/Accounts.csv" if full else "continuation/Missing-accounts.csv")
            if full:
                assert extended[key]["control"] == base[key]["cash"]
            else:
                assert excluded[key]["daily"] == limited[key]["cash"]
                assert excluded[key]["full"] == extended[period, "full", f]["cash"]
    restarts = {("recent", "full", f) for f in ("0", "200", "310", "3100")}
    assert checked == (extended.keys() | excluded.keys()) - restarts and len(checked) == 40
    key = "later", "full", "200"
    assert base[key]["cash"] != extended[key]["cash"]
    for name, account in (("daily", base[key]), ("continuation", extended[key])):
        print(name, account["sales"], "sales,", account["cash"], "cash")
    print("saved difference", extended[key]["delta"], "matched", len(checked), "restart rows excluded", len(restarts))


if __name__ == "__main__":
    main()
