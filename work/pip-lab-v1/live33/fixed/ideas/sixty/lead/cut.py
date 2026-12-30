"""Optional anonymous digest for comparing the same nominal decision before and after review."""
from hashlib import sha256
from pathlib import Path
import json
import re

HERE=Path(__file__).resolve().parent
PIN="3b539b693e546dafa268e65afb8b5cff4146f1bea934eda96fa316f5f40e0838"


def cut(position,row,diagnostic,*,registration_sha256):
    """Equality only. A later self-reported digest cannot establish pre-request time."""
    if type(registration_sha256) is not str or not re.fullmatch("[0-9a-f]{64}",registration_sha256):
        raise ValueError("Missing registration digest")
    if type(row) is not dict or type(diagnostic) is not dict:
        raise ValueError("Incomplete decision")
    try:
        key=[position,row["slot"],row["coin"],row["pool"]]
        if any(type(v) is not int or v<1 for v in key):
            raise ValueError("Anonymous key")
        for k,v in zip(("position","slot","coin","pool"),key,strict=True):
            if k in ("position","slot") or k in diagnostic:
                if type(diagnostic[k]) is not int or diagnostic[k]!=v:
                    raise ValueError("Crossed keys")
        facts={k:diagnostic[k] for k in ("features","target_8","target_10","gas_micro","reason","method","bps")}
        record=dict(registration=registration_sha256,verifier=PIN,boundary="nominal_size_v1",key=key,
                    amount=row["amount"],preflight=row["preflight"],inputs=facts)
        data=json.dumps(record,sort_keys=True,ensure_ascii=True,allow_nan=False,separators=(",",":")).encode("ascii")
    except (TypeError,KeyError,OverflowError) as e:
        raise ValueError("Incomplete decision") from e
    return sha256(data).hexdigest()


def compare(expected,position,row,diagnostic,*,registration_sha256):
    if type(expected) is not str or not re.fullmatch("[0-9a-f]{64}",expected):
        raise ValueError("Missing original digest")
    if cut(position,row,diagnostic,registration_sha256=registration_sha256)!=expected:
        raise ValueError("Changed nomination")
    return True
