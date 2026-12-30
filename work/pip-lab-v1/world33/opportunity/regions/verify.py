"""Run from any directory. Offline, no changes to saved observations."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
FIRST = HERE / "first"
A = runpy.run_path(str(HERE / "adapter.py"))
Memory = runpy.run_path(str(HERE.parent / "verify.py"))["Memory"]


def fixtures():
    """Read-only checks using memory-backed projections and a fake monotone clock."""
    timer = [0]
    def wait(seconds):
        timer[0] += seconds
    def starting():
        return timer[0]
    def rejected(body, remaining):
        assert "start" not in body
        if body["micCode"] == "XLON":
            return {"raw": A["encode"]({"data":[{}],"next":"opaque","total":15})}
        return {"stop":"http_429"}

    root = Memory()
    receipt = A["capture"](root/"evidence", rejected, starting, wait)
    assert receipt["stop"] == "http_429" and len(receipt["calls"]) == 2 and timer == [13]
    assert b"opaque" not in b"".join(root.files.values())
    raw, text = A["reconstruct"](root)
    summary = json.loads(text)
    assert raw == b"" and summary["status"] == "unavailable"
    assert summary["venues"]["XLON"]["excluded"] == {"wrong_exchange":1}
    assert summary["venues"]["XTKS"]["status"] == "unavailable"
    assert summary["venues"]["XTSE"]["observed_records"] is None
    for change in [{"sent_ms":12999}, {"query":dict(A["query"]("XTKS"), start="hidden")}]:
        modified = A["decode"](root.files["/evidence/receipt.json"])
        modified["calls"][1].update(change)
        fake = Memory(dict(root.files))
        fake.files["/evidence/receipt.json"] = A["encode"](modified)
        try:
            A["reconstruct"](fake)
        except ValueError:
            continue
        raise AssertionError("malformed receipt accepted")
    def empty(body, remaining):
        assert "start" not in body
        return {"raw": b'{"data":[],"total":0}'}
    root = Memory()
    receipt = A["capture"](root/"evidence", empty, starting, wait)
    simulated = A["decode"](A["reconstruct"](root)[1])
    assert len(receipt["calls"]) == len(A["VENUES"]) == 16
    assert all(v["observed_records"] == v["rows"] == 0 for v in simulated["venues"].values())
    def slow(body, remaining):
        wait(remaining + 1)
        return empty(body, remaining)
    receipt = A["capture"](Memory(), slow, starting, wait)
    assert receipt["stop"] == "time_limit" and len(receipt["calls"]) == 1
    return 5


def verify():
    if not __debug__:
        raise RuntimeError("Assertions required")
    data, meta = A["reconstruct"](FIRST)
    assert data == (FIRST / "rows.jsonl").read_bytes() and meta == (FIRST / "source.json").read_bytes()
    source = A["decode"](meta)
    pins = json.loads((HERE/"Pins.json").read_bytes())
    assert pins == {name:sha256((FIRST/name).read_bytes()).hexdigest()
                    for name in ("rows.jsonl", "source.json", "evidence/receipt.json")}
    rows = [A["decode"](line) for line in data.splitlines()]
    independent = runpy.run_path(str(HERE/"critic/check.py"))["verify"]()
    assert independent["rows"] == source["rows"] == len(rows)
    assert independent["records"] == source["observed_records"]
    assert len(set(r["figi"] for r in rows)) == len(rows)
    assert all(r["country"] not in {"TW","US","IL"} for r in rows)
    assert all(r["price_kind"] == "none" and all(r[k] is None for k in (
        "volume","price","prior","currency","asof","prior_asof","isin","issuer_id","dual_listed"))
        for r in rows)
    plan = (HERE/"Plan.md").read_text(encoding="utf-8")
    reference = (HERE/"months/Market.md").read_text(encoding="utf-8")
    for mic,(country,codes) in A["VENUES"].items():
        assert f"| {mic} | {country} | {' or '.join(codes)} |" in plan
        assert any(line.startswith(f"| {mic} | {country} |") and f"| {' or '.join(codes)} |" in line
                   for line in reference.splitlines())
    owners = json.loads((HERE / "Owners.json").read_bytes())
    assert [x["id"] for x in owners] == ["opportunity","months","critic"]
    assert all((HERE / x["file"]).is_file() for x in owners)
    assert any(r["venue"] == "XTSE" and r["figi"] == "BBG000BB9KX2" and r["symbol"] == "AXU"
               for r in rows)
    prior = [A["decode"](line) for line in (HERE.parent/"first/rows.jsonl").read_bytes().splitlines()]
    assert len(prior) == 537 and any(r["figi"]=="BBG00Z2WSFL2" and r["symbol"]=="RADA" for r in prior)
    shared_classes = set(r["shareclass_figi"] for r in rows) & set(r["shareclass_figi"] for r in prior)
    return {"cases":fixtures(), "independent":independent, "class_ids_shared_with_il":len(shared_classes)}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
