"""Project an SEC archive in memory without retaining security identifiers or balances."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
import re
import zipfile


def encode(record):
    return (json.dumps(record,sort_keys=True,separators=(",",":"),ensure_ascii=True)+"\n").encode("ascii")


def project(archive):
    with zipfile.ZipFile(BytesIO(archive)) as z:
        members = z.infolist()
        if len(members) != 1 or members[0].is_dir() or members[0].file_size > 12_000_000:
            raise ValueError("member")
        with z.open(members[0]) as packet:
            payload = packet.read(12_000_001)
            if len(payload) != members[0].file_size:
                raise ValueError("length")
    lines = payload.decode("utf-8-sig",errors="replace").splitlines()
    if not lines or tuple(v.strip().upper() for v in lines[0].split("|")) != (
        "SETTLEMENT DATE","CUSIP","SYMBOL","QUANTITY (FAILS)","DESCRIPTION","PRICE"):
        raise ValueError("header")
    aliases = {}
    omit = Counter()
    out = bytearray()
    for i,line in enumerate(lines[1:],start=2):
        fields = tuple(v.strip() for v in line.split("|"))
        if len(fields) != 6:
            omit["non_record"] += 1
            continue
        day,identifier,symbol,balance,description,price = fields
        if not re.fullmatch("[A-Za-z0-9*@#]{9}",identifier):
            omit["identifier"] += 1
            continue
        if not re.fullmatch("[0-9]+",balance) or not balance.strip("0"):
            omit["no_positive_balance"] += 1
            continue
        if (not re.fullmatch("202611(?:1[6-9]|2[0-9]|30)",day)
                or not re.fullmatch("[A-Z0-9.-]{1,10}",symbol)
                or not description or not description.isascii()
                or not description.isprintable() or len(description)>100
                or identifier in description or symbol==identifier):
            omit["date_or_label"] += 1
            continue
        code = aliases.setdefault(identifier,len(aliases)+1)
        if not re.fullmatch(r"(?:[0-9]{1,10}(?:\.[0-9]{1,8})?|\.[0-9]{1,8}|\.)",price):
            omit["bad_price"] += 1
            price = None
        out += encode([i,day,code,symbol,description,price])
    return bytes(out),dict(raw_lines=len(lines)-1,aliases=len(aliases),
        projection_sha256=sha256(out).hexdigest(),projected=out.count(b"\n"),skips=dict(omit))


def capture(path, net):
    if not path.is_dir() or any(path.iterdir()):
        raise ValueError("require_empty_directory")
    receipt,archive = net["fetch"](net["FTD"])
    if archive is not None:
        try:
            body,counts = project(archive)
        except (ValueError,RuntimeError,zipfile.BadZipFile,OSError) as err:
            receipt["outcome"]="archive_rejected"
            receipt["code"]=str(err) if str(err) in {"length","member","header"} else "invalid"
        else:
            net["save"](path/"projection.jsonl",body)
            receipt.update(counts)
    net["manifest"](path/"input.receipt.json",receipt)
