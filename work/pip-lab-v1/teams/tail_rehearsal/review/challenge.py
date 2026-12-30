"""Finite independent reference language. Only local invented evidence and files."""
from collections import Counter
import itertools
import json
import os
from pathlib import Path
import sys
import tempfile
from types import ModuleType

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from legacy import verify_plan, digest, encoded, save_once

MODEL = "4beec7be8a3984bc76c378fbff4d438c6e8459fe55681cb206dc93936949fe3e"
M = ModuleType("synthetic_only")
source = HERE.parent / "model.py"
if not source.resolve() == source or digest(raw_source := source.read_bytes()) != MODEL:
    raise ValueError("reviewed model changed")
exec(compile(raw_source, "model.py", "exec"), M.__dict__)
NL = (b"\n", b"\r\n")
NAMES = ("purchase", "partial", "last", "fee_only")
BALANCES = ((7500000, 10000000, 0), (7000000, 9995000, 10), (7320000, 9990000, 5),
            (7520000, 9985000, 0), (7520000, 9980000, 0))


def check(ok, cause):
    if not ok:
        raise AssertionError(cause)


def marker(i):
    text = ('{"utc":"2000-01-01T00:00:0%d+00:00","at":%d,"event":"%s",'
            '"signature":"example-%d","cycle":%d,"action":"%s","slot":%d}')
    return (text % (i, 946684800+i, "finalized" if i < 4 else "failed", i, i,
                    NAMES[i-1], i+10)).encode("ascii")


def witness(i):
    table = dict(reservation=[], finalized=[], book=[], archive=[])
    for k in range(1, i+1):
        before, current = BALANCES[k-1:k+1]
        posted = dict(zip(("money", "native", "units"), current))
        prior = dict(zip(posted, before))
        money, native, units = (a-b for a,b in zip(current, before))
        ident = dict(ref="example-%d" % k, index=k, action=NAMES[k-1])
        table["book"].append(dict(**ident, **posted, postings=k))
        table["reservation"].append(dict(**ident, prior=prior, fee=-native, slot_floor=k+9))
        table["finalized"].append(dict(**ident, final=True, success=k<4, slot=k+10, money_delta=money,
                                       native_delta=native, unit_delta=units))
        table["archive"].append(dict(**ident, slot=k+10, success=k<4, money_delta=money, units_delta=units,
                                     fee=-native, after_money=current[0], after_native=current[1],
                                     after_units=current[2], marker=marker(k).decode("ascii")))
    check(encoded(table) == encoded(M.bundle(i)), "invented balances differ")
    check(marker(i) == M.marker(i), "invented object differs")
    return table


def language(i):
    """Enumerate all admitted documents without parsing any proposed document."""
    allow = {}
    for separators in itertools.product(NL, repeat=i):
        parts = [marker(k)+nl for k,nl in enumerate(separators, 1)]
        all_done, previous = b"".join(parts), b"".join(parts[:-1])
        allow[all_done] = b""
        allow[previous+marker(i)] = b"\n"
        allow[previous] = marker(i)+b"\n"
        if i > 1:
            allow[previous[:-len(separators[-2])]] = b"\n"+marker(i)+b"\n"
    return allow


def evidence_changes(obj):
    """Single omissions, value edits, row reorderings and Python equality aliases."""
    if type(obj) is dict:
        yield dict(obj, unexpected=False)
        for key, value in obj.items():
            yield {k:v for k,v in obj.items() if key != k}
            for modified in evidence_changes(value):
                yield {**obj, key:modified}
    elif type(obj) is list:
        yield obj*2
        yield []
        if len(obj) > 1:
            yield obj[::-1]
        for pos, v in enumerate(obj):
            yield obj[:pos]+obj[pos+1:]
            for changed in evidence_changes(v):
                yield obj[:pos]+[changed]+obj[pos+1:]
    elif type(obj) is bool:
        yield not obj
        yield int(obj)
    elif type(obj) is int:
        yield obj+1
        yield float(obj)
        if obj in (0, 1):
            yield bool(obj)
    elif type(obj) is str:
        yield obj+" "
    yield None


def damaged(i):
    lead = b"".join(marker(k)+b"\n" for k in range(1,i))
    final = marker(i)
    for term in (b"\r", b"\n\n", b"\r\r\n", b" ", b"\x00", b"\t", b"\xff",
                 b"\v", b"\f", b"\xc2\x85", b"\xe2\x80\xa8", b"\xe2\x80\xa9", b" \n"):
        yield lead+final+term
    for suffix in (final+final, final+b"\n"+final, b" "+final, b"\xef\xbb\xbf"+final,
                   final[:-1]+b',"slot":'+str(i+10).encode()+b"}",
                   final[:-1]+b',"slot":1}', final.replace(b'"slot":1', b'"slot":2'),
                   encoded(json.loads(final)), final.replace(b"example-", b"example--"),
                   b"{}\n"+final, final+b"\n\n"+final, b"[]", b"\xff"+final):
        yield lead+suffix
    for start in (b"\n", b"\r\n", b"incomplete", b"bad\n"+b" "*4097+b"\n"):
        yield start+lead+final+b"\n"
    if i > 1:
        yield lead[:-1]+final
        yield lead[:-1]+b"\r"+final
        yield final+b"\n"+lead
        yield lead.replace(b"example-1", b"example-8")+final
        yield lead.replace(b"\n", b"\n\n")+final


def decide(evidence, data):
    frozen = repr(evidence)
    answer = M.plan(evidence, data)
    check(repr(evidence) == frozen, "changed witness")
    check(answer is None or type(answer) is bytes, "unexpected output type")
    return answer


def append(p, chunk):
    if chunk:
        with p.open("ab") as f:
            check(f.write(chunk) == len(chunk), "short append")
            f.flush()
            os.fsync(f.fileno())


def file_check(directory, prefix, original, write, proof, allowed):
    """Start with two distinct files. The first preserves evidence. Reopen the second."""
    base = directory / (prefix+"a.bin")
    trial = directory / (prefix+"b.bin")
    for target in (base, trial):
        with target.open("xb") as f:
            f.write(original)
    frozen = encoded(proof)
    if write:
        choice = decide(proof, trial.read_bytes())
        check(choice and choice.startswith(write), "invalid first write")
        append(trial, write)
    pre = trial.read_bytes()
    check(pre == original+write, "changed bytes before restart")
    add = decide(proof, pre)
    check(add == allowed.get(pre), "restart decision")
    if add:
        append(trial, add)
    post = trial.read_bytes()
    check(base.read_bytes() == original and post == pre+(add or b""), "prefix or original changed")
    expected = None if add is None else b""
    check(decide(proof, post) == expected and allowed.get(post) == expected, "unstable restart")
    check(post == trial.read_bytes() and frozen == encoded(proof), "duplicate or changed state")
    if add is not None:
        check(post.splitlines() == [marker(j) for j in range(1,len(proof["book"])+1)],
              "duplicate marker")
    return ("held" if add is None else "added" if add else "done",
            digest(original), digest(pre), digest(post), digest(frozen))


def run():
    pin = verify_plan()
    traces = {}
    with tempfile.TemporaryDirectory(dir=HERE) as scratch:
        for i in range(1,5):
            v = witness(i)
            accepted = language(i)
            proper = b"".join(marker(k)+b"\n" for k in range(1,i+1))
            cutpoint = b"\r\n".join(marker(k) for k in range(1,i))
            tail = accepted[cutpoint]
            prior = marker(i)
            tests = {}
            def examine(group, data, part=b""):
                trials = tests.setdefault(group, [])
                label = f"{group}-{i}-{len(trials)}"
                trials.append(file_check(Path(scratch), label, data, part, v, accepted))
            for data in accepted:
                examine("legal", data)
            for data in damaged(i):
                check(data not in accepted, "bad negative fixture")
                examine("unusual", data)
            for cut in range(len(tail)+1):
                examine("interruption", cutpoint, tail[:cut])
            # The same number of retained bytes has to give the same result after reopening.
            for cut in range(1, len(prior)):
                data = proper[:-1-len(prior)]+prior[:cut]
                check(data not in accepted, "prefix incorrectly admitted")
                examine("partial", data)
            evidence_file = Path(scratch) / f"witness-{i}.bin"
            with evidence_file.open("xb") as f:
                f.write(proper[:-1])
            changes = []
            for item in evidence_changes(v):
                held = evidence_file.read_bytes()
                check(decide(item, held) is None and decide(item, proper) is None, "inconsistent evidence")
                changes.append(digest(encoded(item)))
            check(evidence_file.read_bytes() == proper[:-1], "mismatched attempt modified evidence")
            check(decide(v, None) is None and decide(v, bytearray(proper)) is None, "wrong data type")
            alias = 0
            for index, byte in enumerate(proper):
                for bit in (1,2,4,8,16,32,64,128):
                    candidate = proper[:index]+bytes([byte^bit])+proper[index+1:]
                    check(candidate not in accepted and decide(v, candidate) is None, "bit change passed")
                    alias += 1
            cases = {k:dict(counts=dict(Counter(z[0] for z in entries)),
                            sha256=digest(encoded(entries))) for k,entries in tests.items()}
            summary = dict(files=cases, allowed=len(accepted), evidence=len(changes),
                           evidence_digest=digest(encoded(changes)), single_bit=alias,
                           state=digest(encoded(v)), marker=digest(prior), posted=i)
            if i > 1:
                stale = witness(i-1)
                older = proper[:-1-len(prior)]
                check(decide(stale, older) == b"", "coherent stale control changed")
                summary["stale_looks_complete_without_external_index"] = True
            traces[str(i)] = summary
    return dict(plan=pin, model=MODEL, checker=digest(Path(__file__).read_bytes()), examples=traces)


if __name__ == "__main__":
    report = run()
    for key in ("legal","unusual","interruption","partial"):
        print(key, sum((Counter(q["files"][key]["counts"]) for q in report["examples"].values()),Counter()))
    for key in ("evidence", "single_bit"):
        print(key, sum(q[key] for q in report["examples"].values()))
    save_once("Challenge.json", report)
