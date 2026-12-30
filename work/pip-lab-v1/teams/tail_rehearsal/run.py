"""PIP-89. Deterministic disposable copies and interrupted writes, no external inputs."""
from collections import Counter
from itertools import product
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from controls import HERE, check, publish, sha, verify
from gate import gate
from model import marker, bundle, encoded
from rehearsal import exercise

ORIGINAL = "0a7d508af45f386776c9f284f3b95de4c47e7984372d4b483c42be5115819ec8"
EXPECTED = ((7000000, 9995000, 10), (7320000, 9990000, 5),
            (7520000, 9985000, 0), (7520000, 9980000, 0))


def digest(data):
    return sha(data) if data is not None else None


def run():
    verify()
    check(sha((HERE/"Original.json").read_bytes()) == ORIGINAL)
    summary, records, examples = Counter(), [], {}
    economic = []

    def test(label, n, start, goal, evidence, *, interrupt="", cut=None, disputed=False, sample=False):
        rows, final = exercise(n, evidence, start, interrupt=interrupt, cut=cut)
        check(final == goal, label+" ending")
        check(all(r.status not in ("io_error", "short_write") and r.count >= 0 for r in rows), label+" IO")
        check(sum(r.count for r in rows) == len(goal or b"")-len(start or b""), label+" byte count")
        check(rows[2].count == 0 and rows[2].digest == rows[1].digest, label+" second inspection")
        if disputed:
            check(all(r.pending for r in rows), label+" unsafe clear")
            if cut is None and not interrupt:
                check(all(r.status == "hold" and r.count == 0 for r in rows), label+" unsafe append")
        else:
            check(not rows[1].pending and not rows[2].pending, label+" failed recovery")
            check(gate(n, evidence, final) == b"", label+" failed validation")
            parts = final.splitlines()
            check(parts == [marker(i) for i in range(1, n+1)], label+" duplicate or missing marker")
        if cut is not None:
            check(rows[0].pending and rows[0].status == "interrupted" and rows[0].count == cut,
                  label+" wrong interruption point")
        if interrupt:
            check(rows[0].pending == (interrupt != "after_clear"), label+" early completion")
        entry = dict(label=label, event=n, cut=cut, phase=interrupt, proof=digest(evidence),
                     source=digest(start), result=digest(final),
                     trace=[[r.status, r.pending, r.count, r.digest] for r in rows])
        records.append(entry)
        summary[label] += 1
        if sample:
            examples[label] = entry

    for n in range(1, 5):
        proof = bundle(n)
        evidence = encoded(proof)
        book = proof["book"]
        check([(r["money"], r["native"], r["units"]) for r in book] == list(EXPECTED[:n]))
        check([r["postings"] for r in book] == list(range(1, n+1)))
        economic.append(dict(postings=n, book=sha(encoded(book)), witness=sha(evidence),
                             balances=EXPECTED[n-1]))
        current = marker(n)
        before = b"".join(marker(i)+b"\n" for i in range(1, n))
        full = before+current+b"\n"
        # LF and CRLF can occur in different positions in one valid history.
        for ends in product((b"\n", b"\r\n"), repeat=n):
            raw = b"".join(marker(i)+end for i, end in enumerate(ends, 1))
            test("already_complete", n, raw, raw, evidence)
        test("missing_current_separator", n, before+current, full, evidence, sample=n == 2)
        test("missing_current_record", n, before, full, evidence)
        seed = before[:-1] if n > 1 else b""
        if n > 1:
            test("missing_prior_separator", n, seed, full, evidence, sample=n == 2)
        # Each nonempty incomplete object must remain unresolved even after two reopens.
        for j in range(1, len(current)):
            partial = before+current[:j]
            test("fragment_hold", n, partial, partial, evidence, disputed=True, sample=n == 2 and j == 17)
        # Interrupt after each possible byte of a new append, including zero and the full suffix.
        suffix = (b"\n" if n > 1 else b"")+current+b"\n"
        for cut in range(len(suffix)+1):
            prefix = seed + suffix[:cut]
            incomplete = 0 < cut-int(n > 1) < len(current)
            name = "cut_hold" if incomplete else "cut_recovered"
            test(name, n, seed, prefix if incomplete else full, evidence, cut=cut, disputed=incomplete,
                 sample=n == 2 and cut in (1, 16))
        for stage in ("before", "before_sync", "after_sync", "before_clear", "after_clear"):
            test("phase_recovered", n, seed, full, evidence, interrupt=stage, sample=n == 3 and stage == "before_clear")
        for stage in ("changed_before", "changed_after", "changed_after_read"):
            test("dispute_latched", n, seed, seed if stage == "changed_before" else full, evidence,
                 interrupt=stage, disputed=True, sample=n == 3 and stage == "changed_after")

        for odd in (b"\r", b"\r\r\n", b"\t", b" ", b"\n\n", b"\n ", b"\x00", b"\x0b", b"\x0c",
                    b"\xc2\x85", b"\xe2\x80\xa8", b"\xff", b"\r\n\r", b"\n{}", b"\n"+current):
            strange = before+current+odd
            test("odd_ending_hold", n, strange, strange, evidence, disputed=True)
        changed = current.replace(b'"at":', b'"at":0,"at":')
        conflicts = [before+changed, before+current.replace(b'"slot":1', b'"slot":2'),
                     current+current+b"\n", b"\xef\xbb\xbf"+full, b"\n"+full, b"\x00"*4097+b"\n"+full,
                     before+b"{}"+current+b"\n", full+full, before+b'{"event":NaN}\n', None]
        if n > 1:
            conflicts.extend([b"", seed+current+b"\n", current+b"\n", before+marker(n-1)+b"\n"])
        for malformed in conflicts:
            test("journal_hold", n, malformed, malformed, evidence, disputed=True,
                 sample=n == 2 and malformed == seed+current+b"\n")

        # Validate all four histories, all rows, both final and earlier evidence.
        for kind in tuple(proof):
            for index in range(n):
                for mutation in ("drop", "duplicate", "bool", "float", "conflict"):
                    bad = bundle(n)
                    seq = bad[kind]
                    if mutation == "drop":
                        del seq[index]
                    elif mutation == "duplicate":
                        seq.append(seq[index].copy())
                    elif mutation == "bool":
                        seq[index]["index"] = True
                    elif mutation == "float":
                        seq[index]["index"] = float(index+1)
                    else:
                        seq[index]["ref"] = "mismatch"
                    test("witness_hold", n, seed, seed, encoded(bad), disputed=True)
        for absent in (None, b"", b"{}", b'{"book":null,'+evidence[1:], evidence[:-1]):
            test("witness_hold", n, seed, seed, absent, disputed=True)
        if n > 1:
            # A matching but stale history must never substitute for the independently pending event.
            stale = encoded(bundle(n-1))
            check(gate(n-1, stale, before) == b"")
            test("rollback_hold", n, before, before, stale, disputed=True, sample=n == 4)

    check(summary["fragment_hold"] == summary["cut_hold"] == sum(len(marker(i))-1 for i in range(1,5)))
    return dict(summary=dict(summary), original=ORIGINAL, total=len(records), examples=examples,
                sequence_digest=sha(encoded(records)), postings=economic,
                files={s:sha((HERE/s).read_bytes()) for s in
                       ("controls.py", "original.py", "model.py", "gate.py", "rehearsal.py", "run.py")})


if __name__ == "__main__":
    publish("Results.json", run())
