"""Read-only replay of six retained pages, independent proof and offline adversarial probes."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import runpy
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
FIRST = HERE / "first"
A = runpy.run_path(str(HERE / "adapter.py"))
ROW_PIN = "7af93726b71227f1a7613e128abcced26df9542bb2940c44d77613cf439ef58b"
META_PIN = "076c736d27bb546454063e4b318f5c7665d61f8a014720ec0c0d69ad951a6434"


class Memory:
    """No temporary files, requests, or writes to the observation during tests."""
    def __init__(self, files=None, filename=""):
        self.files = {} if files is None else files
        self.filename = filename

    def mkdir(self):
        pass

    def __truediv__(self, key):
        return Memory(self.files, self.filename + "/" + key)

    def write_bytes(self, data):
        assert self.filename not in self.files
        self.files[self.filename] = data

    def read_bytes(self):
        return self.files[self.filename]


def guards():
    item = A["decode"]((FIRST / "evidence/page-01.json").read_bytes())["data"][0]
    invalid = [
        dict(exchCode="IL"), dict(micCode="XNAS"), dict(securityType2="ETF"),
        dict(securityType="Preferred"), dict(marketSector="Index"),
        dict(name=""), dict(ticker=""), dict(ticker=True), dict(shareClassFIGI=None),
        dict(figi=item["compositeFIGI"]), dict(figi=item["shareClassFIGI"]),
        dict(compositeFIGI=item["shareClassFIGI"]), dict(figi=item["figi"][:-1] + "8")]
    assert A["normalize"]([item, item]) == ([], {"repeated_figi": 2})
    for changes in invalid:
        assert not A["normalize"]([item | changes])[0]
    invalid_payloads = [
        b'{"data":[],"total":0,"total":0}', b'{"data":[],"total":true}',
        b'{"data":[],"total":0,"next":"x"}', b'{"data":[],"total":0,"a":NaN}',
        b'{"data":[],"total":0,"a":Infinity}', b'{"error":"x"}',
        b'{"data":[true],"total":1}', b'{"data":[{}],"total":0}',
        b" " * (A["MAX_BYTES"]+1), b"\xff"]
    for payload in invalid_payloads:
        try:
            A["check_page"](payload)
        except ValueError:
            continue
        raise AssertionError("accepted malformed payload")
    for code in (301, 302, 307, 308, 401, 403, 429, 503):
        with patch("http.client.HTTPSConnection") as tls:
            response = tls.return_value.getresponse.return_value.__enter__.return_value
            response.status = code
            store = Memory()
            status = A["capture"](store)
            assert status["stop"] == f"http_{code}" and status["calls"] == 1
            tls.assert_called_once_with("api.openfigi.com", timeout=15)
            assert tls.return_value.request.call_count == 1 and not response.read.called
            assert A["reconstruct"](Memory({"/evidence"+k:v for k,v in store.files.items()}))[0] == b""
    clock = [0]
    def wait(sec):
        clock[0] += sec
    def repeated(body, remaining):
        assert ("start" in body) == (clock[0] > 0)
        return {"raw": A["encode"]({"data":[item], "total": 3, "next": "synthetic-cursor"})}
    memory = Memory()
    status = A["capture"](memory, repeated, lambda:clock[0], wait)
    assert status["stop"] == "repeated_cursor" and status["calls"] == 2 and clock == [13]
    assert b"synthetic-cursor" not in b"".join(memory.files.values())
    def slow(body, remaining):
        wait(remaining + 1)
        return {"raw": A["encode"]({"data":[item], "total":1})}
    status = A["capture"](Memory(), slow, lambda:clock[0], wait)
    assert status["stop"] == "time_limit" and not status["pages"]
    return {"row_rejections":len(invalid)+1,"malformed_pages":len(invalid_payloads),
            "redirects_or_http_failures":8,"repeated_cursor_and_deadline":2}


def verify():
    if not __debug__:
        raise RuntimeError("Assertions required")
    observed, source = A["reconstruct"](FIRST)
    assert (FIRST / "rows.jsonl").read_bytes() == observed and sha256(observed).hexdigest() == ROW_PIN
    assert (FIRST / "source.json").read_bytes() == source and sha256(source).hexdigest() == META_PIN
    receipt = A["decode"]((FIRST / "evidence/receipt.json").read_bytes())
    times = [datetime.fromisoformat(p["received_utc"]) for p in receipt["pages"]]
    assert all((b-a).total_seconds() >= 13 for a,b in zip(times, times[1:]))
    assert len(times) == receipt["calls"] == 6 and receipt["stop"] == "end"
    assert [p["records"] for p in receipt["pages"]] == [100]*5+[39]
    assert all(p["total"] == 539 and p["bytes"] <= A["MAX_BYTES"] for p in receipt["pages"])
    rows = [A["decode"](line) for line in observed.splitlines()]
    assert {x["symbol"] for x in rows if "-" in x["symbol"]} == {"RAYG-M","GVEL-M","IBIS-M","STRK-M"}
    owners = json.loads((HERE / "Owners.json").read_bytes())
    assert [x["id"] for x in owners] == ["opportunity","months","critic"]
    assert all((HERE / x["file"]).is_file() for x in owners)
    independent = runpy.run_path(str(HERE / "critic/check.py"))["verify"]()
    units = runpy.run_path(str(HERE / "months/verify.py"))["verify"]()
    assert independent["rows"] == len(rows) == 537 and units["observed_rows"] == 0
    return dict(independent=independent, unit_checks=units, guards=guards())


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
