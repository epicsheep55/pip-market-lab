"""Offline, synthetic unit-agreement checks. Original release and tests remain separate."""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASE = dict(source="tase_data_hub",country="IL",venue="XTAE",symbol="LUMI",
            figi="BBG000BXB0V7",security_number="604611",kind="ordinary_share",
            currency="ILS",unit="agorot",price="1234.5",basis="official_unadjusted_close",
            session_date="2026-12-30",published_utc="2026-12-30T15:45:00Z",
            retrieved_utc="2026-12-30T16:10:00Z")
CUTOFF = "2026-12-30T16:20:00Z"
COLS = {"security_number":"number","session_date":"day","price":"per_share","unit":"units"}


def csv_args(row,columns):
    context = {k:v for k,v in row.items() if k not in columns}
    payload = (",".join(columns.values())+"\n"+",".join(row[k] for k in columns)+"\n").encode()
    return payload,dict(columns=columns,context=context)


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    assert sha256((ROOT/"adapter.py").read_bytes()).hexdigest() == (
        "54e71053c58db0174cea8e811dd6a3955340bdda68d2b96810dc3590a6c9d9e6")
    assert sha256((HERE/"check.py").read_bytes()).hexdigest() == (
        "73f57065e59fb57b16f383446872ec8d1979458e39c0cb685d1dcc266345cdd5")
    strict = run_path(str(ROOT/"strict.py"))
    counts = Counter()
    def examine(kind,row,*,proof="agorot",permission=True,expected=None,old=False,
                columns=None,omit=False,extra=None,now=CUTOFF):
        original = dict(row)
        options = dict(as_of_utc=now,permitted=permission)
        if not omit:
            options["documented_unit"] = proof
        if kind=="export":
            data, mapping = csv_args(row,dict(COLS if columns is None else columns))
            mapping["context"].update(extra or {})
            options.update(mapping)
        else:
            data = row
        try:
            value = strict["read_"+kind](data,**options)
        except ValueError:
            assert expected is None, (kind,"unexpected rejection",counts)
            counts[kind+"_rejected"] += 1
        else:
            assert expected is not None, (kind,"accepted unsupported evidence",counts)
            assert type(value["price_ils"]) is str and Decimal(value["price_ils"])==Decimal(expected)
            assert value["state"] == ("historical_close" if old else "latest_scheduled_close")
            assert value["unit"] == proof and value["session_date"] == row["session_date"]
            assert value["tradable"] is value["source_verified"] is value["realtime"] is False
            assert value["feed_delay_seconds"] is None and value["orders"]==0
            counts[kind+"_accepted"] += 1
        assert row == original

    major = BASE | dict(unit="ILS",price="12.345")
    for kind in ("close","export"):
        examine(kind,BASE.copy(),expected="12.345")
        examine(kind,major.copy(),proof="ILS",expected="12.345")
        examine(kind,BASE|dict(session_date="2026-12-29"),expected="12.345",old=True)
        examine(kind,BASE.copy(),now="2026-12-31T15:30:01Z",expected="12.345",old=True)
        examine(kind,BASE.copy(),omit=True)
        for proof in (None,"","ILS","AGOROT","agorot ",True,1,["agorot"]):
            examine(kind,BASE.copy(),proof=proof)
        examine(kind,major.copy(),proof="agorot")
        for flag in (False,"yes",1):
            examine(kind,BASE.copy(),permission=flag)
        for change in (dict(unit=""),dict(currency="USD"),dict(basis="repurchase_average"),
                       dict(security_number="604612"),dict(session_date="2026-12-31"),
                       dict(published_utc="2026-12-30T15:29:59Z")):
            examine(kind,BASE|change)
        examine(kind,BASE|dict(unit="major"),proof="major")
    examine("close",{k:v for k,v in BASE.items() if k!="unit"})
    # Original unlabelled CSV accepted a context-only scale. Neither interpretation
    # may pass on the revised path, even with permission and matching documentation.
    narrow = {k:v for k,v in COLS.items() if k!="unit"}
    for unit in ("agorot","ILS"):
        examine("export",BASE|dict(unit=unit),columns=narrow,proof=unit)
        examine("export",BASE.copy(),extra={"unit":unit})
    examine("export",BASE.copy(),columns={k:k for k in BASE},expected="12.345")
    return dict(**counts,synthetic=sum(counts.values()),observations=0)


if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True))
