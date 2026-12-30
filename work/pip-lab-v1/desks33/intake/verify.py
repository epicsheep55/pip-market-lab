"""Self-contained offline checks. Uses fixed local files and in-memory fixtures."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
CUTOFF = "2026-12-30T16:14:00Z"


def local(name):
    return run_path(str(HERE/name))


def pack(array):
    return json.dumps(array,ensure_ascii=False,separators=(",",":")).encode("utf-8")


def cli():
    main = local("dry_run.py")["main"]
    example = str(LAB/"news33/dataset/Events.json")
    too_big = str(LAB/"world33/operator/Listings.json")
    expected = dict(duplicates=9,leads=0,pending_manual_review=0,
                    prior_records=24,rejected_batches=0,verified_new=0)
    negatives = ([],[example],[example,CUTOFF,"unexpected"],[example,"yesterday"],
                 [str(HERE/"Owners.json"),CUTOFF],[str(HERE/"intake.py"),CUTOFF],
                 [too_big,CUTOFF],["../untrusted.json",CUTOFF],["//invalid/remote.json",CUTOFF],
                 ["\\\\invalid\\remote.json",CUTOFF],["local.json:stream.json",CUTOFF])
    for arguments in ([example,CUTOFF], *negatives):
        capture = StringIO()
        with redirect_stdout(capture):
            status = main(arguments)
        lines = capture.getvalue().splitlines()
        assert len(lines) == 1
        counts = json.loads(lines[0])
        assert all(type(n) is int and n>=0 for n in counts.values())
        if arguments == [example,CUTOFF]:
            assert status==0 and counts==expected
        else:
            assert status==2 and counts=={"rejected_batches":1}
    return dict(replay_counts=expected,invalid_inputs_held=len(negatives))


def edge_cases():
    api = local("intake.py")
    ingest, previous = api["ingest"], api["previous_bytes"]()
    before = sha256(previous).hexdigest()
    old = json.loads(previous)
    assert len(old)==24 and len({e["id"] for e in old})==24
    old_copy = pack(old[::-1])
    run = ingest(old_copy,b"[]",CUTOFF)
    assert run["prior"]==old[::-1]
    assert run["prior_timeline"]==run["proposed_timeline"]
    assert {r["id"]:r["available_utc"] for r in run["prior_timeline"]} == {
        e["id"]:e["seen_utc"] for e in old}
    original = next(e for e in old if e["id"]=="us-amd-hpe-20261202")
    correction = original | dict(id="synthetic-only-correction", supersedes=original["id"],
            seen_utc="2026-12-30T16:13:00Z", published_date="2026-12-30", published_utc=None,
            url="https://ir.amd.com/synthetic-offline-only",
            headline="Artificial correction",fact="This is an offline control.",
            watch="Check the source and scoped identifier.")
    result = ingest(previous,pack([correction,correction]),CUTOFF)
    assert result["prior_timeline"]==run["prior_timeline"]
    assert len(result["review"])==1 and len(result["duplicates"])==1
    assert result["prior"]==old
    by_id = {r["id"]:r for r in result["proposed_timeline"]}
    assert by_id[original["id"]]["superseded_utc"]==correction["seen_utc"]
    assert by_id[original["id"]]["available_utc"]==original["seen_utc"]
    assert by_id[correction["id"]]["available_utc"]==correction["seen_utc"]
    counts = ingest(previous, pack([original]*api["MAX_EVENTS"]), CUTOFF)
    assert len(counts["duplicates"]) == api["MAX_EVENTS"]
    maximum = b"[]" + b" "*(api["MAX_BYTES"]-2)
    assert ingest(previous,maximum,CUTOFF)["prior"]==old
    malformed = [maximum+b" ", pack([original]*(api["MAX_EVENTS"]+1)),b"\xef\xbb\xbf[]",
                 pack([correction, original|{"fact":"changed"}]),
                 pack([correction, correction|{"seen_utc":"2026-12-30T16:12:59Z"}]),
                 pack([correction, correction | {"id":"competing", "url":"https://ir.amd.com/alternative"}]),
                 b'['*1024+b']'*1024,b'{"url":"ignored"}', b'[{"id":"x","id":"y"}]']
    for item in malformed:
        try:
            ingest(previous,item,CUTOFF)
        except ValueError as exc:
            assert "synthetic" not in str(exc)
        else:
            raise AssertionError("Unheld input")
    assert sha256(previous).hexdigest()==before and api["previous_bytes"]()==previous
    return dict(prior_digest=before,prior_records=len(old),exact_first_seen=len(old),
                pending_only_correction=True,bytes_boundary=len(maximum),events_boundary=api["MAX_EVENTS"],
                rejected=len(malformed))


def check():
    owners=json.loads((HERE/"Owners.json").read_bytes())
    assert [o["id"] for o in owners]==["routing","barriers","critic"]
    assert all((HERE/o["file"]).is_file() for o in owners)
    return dict(code={name:sha256((HERE/name).read_bytes()).hexdigest()
                      for name in ("intake.py","dry_run.py","first_intake.py")},
                local_entry=cli(),edge_cases=edge_cases(),
                scope=local("barriers/check.py")["check"](),
                independent=local("critic/check.py")["check"]())


if __name__=="__main__":
    answer=check()
    if json.loads(json.dumps(answer))!=json.loads((HERE/"Result.json").read_bytes()):
        raise ValueError("Changed offline check")
    print(json.dumps(dict(prior_records=answer["edge_cases"]["prior_records"],
                          independent_owners=2,verified_new=0,network_reads=0)))
