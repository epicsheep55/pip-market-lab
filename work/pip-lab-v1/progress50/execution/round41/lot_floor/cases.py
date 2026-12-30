"""Invented JSON objects only, generated lazily near the byte boundary."""
import ast
from hashlib import sha256
from pathlib import Path

LIMIT = 196608
CHUNK = 16384
PREFIX = b'{"priceImpact":0.25,"text":"'
SUFFIX = b'"}'


def _sized(size, symbol="x"):
    unit = symbol.encode("utf-8")
    n, tail = divmod(size-len(PREFIX)-len(SUFFIX),len(unit))
    assert n >= 1
    body = PREFIX + unit*n + b"x"*tail + SUFFIX
    assert len(body)==size
    return body


def _pinned_source():
    path = Path(__file__).resolve().parents[3]/"steps/screen/refined/data/market_checks.py"
    raw = path.read_bytes()
    assert sha256(raw).hexdigest()=="7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107"
    nodes = {n.lineno:n for n in ast.walk(ast.parse(raw)) if isinstance(n,ast.stmt)}
    assert nodes[32].value.value == LIMIT
    assert ast.unparse(nodes[83].value) == "bytearray()"
    assert nodes[84].iter.args[0].value == CHUNK
    assert ast.unparse(nodes[86].test) == "len(body) > _LIMIT"
    assert isinstance(nodes[87],ast.Raise)


def _examples():
    for name, body, ok in (
        ("empty",b"",False),("blank",b" \n\t",False),("empty_object",b"{}",True),
        ("trailing_space_at_limit",b"{}"+b" "*(LIMIT-2),True),
        ("trailing_space_over",b"{}"+b" "*(LIMIT-1),False),
        ("full_extra_chunk",_sized(LIMIT+CHUNK),False),
        ("missing_last_at_limit",_sized(LIMIT+1)[:-1],False),
        ("trailing_garbage_at_limit",_sized(LIMIT-1)+b"x",False)):
        yield name,body,ok
    for symbol in ("x","é","€","🟦"):
        width = len(symbol.encode())
        for delta in (-1,0,1):
            body = _sized(LIMIT+delta,symbol)
            if width>1:
                assert len(body.decode()) < LIMIT
            yield f"width{width}_size{len(body)}",body,delta<=0
    # Exactly one four-byte sequence crosses an internal read boundary.
    left = PREFIX+b"x"*(CHUNK-len(PREFIX)-1)
    for count in (1,2,3,4):
        wire = left+"🟦".encode()[:count]+SUFFIX
        yield f"chunk_utf8_{count}",wire,count==4
    for name,opening,closing in (("array",b"[",b"]"),("object",b'{"k":',b"}"),
                                 ("mixed",b'[{"k":',b"}]")):
        for depth in (8,96,4096):
            nested = b'{"d":'+opening*depth+b'0.1230'+closing*depth+b"}"
            yield f"{name}_{depth}",nested,depth<4096
        start = b'{"d":'+opening*32
        end = closing*32+b"}"
        yield name+"_missing_close",start+b"0"+end[:-1],False
        for key,bad in (("extra_close",b"0]"),
                        ("trailing_comma",b"0,"),("two_values",b"0 1")):
            yield name+"_"+key,start+bad+end,False


def cases():
    for name,body,ok in _examples():
        for kind in (bytes,bytearray):
            yield kind.__name__+"_"+name,kind(body),ok,ok


if __name__ == "__main__":
    import json
    from decimal import Decimal
    from collections import Counter
    _pinned_source()
    seen, reasons = set(),Counter()
    for name,body,old,new in cases():
        assert name not in seen and old is new
        seen.add(name)
        buf = bytearray()
        for i in range(0,len(body),CHUNK):
            buf.extend(body[i:i+CHUNK])
            if len(buf)>LIMIT:
                reason="overrun"
                break
        else:
            try:
                assert isinstance(json.loads(body,parse_float=Decimal),dict)
                assert isinstance(json.loads(buf,parse_float=Decimal),dict)
            except RecursionError:
                reason="depth"
            except ValueError:
                reason="malformed"
            else:
                reason="accepted"
        assert old == (reason=="accepted"),(name,reason)
        reasons[reason]+=1
    print(len(seen),dict(reasons))
