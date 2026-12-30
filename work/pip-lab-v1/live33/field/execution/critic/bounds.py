"""Invented anonymous timing rows only. No first() call or packet reads."""
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parents[1]


def row(cycle=8, at=116, observed=117, deadline=170, pairs=2,
        matched=2, fresh=1, projected=True):
    return dict(cycle=cycle,at=at,projected=projected,
                counts=dict(candidates=2,requested=pairs,complete=pairs,
                            fresh_until_ms=deadline*1000,now_ms=observed*1000),
                row_counts=dict(matched=matched,unmatched=2-matched,fresh_rows=fresh))


def check():
    original = HERE/"Initial.txt"
    assert sha256(original.read_bytes()).hexdigest() == "71fe2747ae59f1904b457f5d4e5be662850165ebff97939567acffd670be3396"
    old = runpy.run_path(str(original))
    code = runpy.run_path(str(HERE/"clocks.py"))
    extract,analyze,batch = (code[k] for k in ("extract","analyze","batch"))
    control = code["synthetic"]()
    assert control["multi_pair_limited"] == [1,2] and control["gap"] is None
    current = extract(row())
    nxt = row(9,140,141,0,0,fresh=0)
    later = extract(nxt)
    beyond = extract(row(9,169,171,0,0,fresh=0))
    future = extract(row(10,171,172,0,0,fresh=0))
    assert analyze(current,after=later)["next_read"] == [1,1]
    assert analyze(extract(row(fresh=2)),after=later)["next_read"] == [1,2]
    assert analyze(later)["status"] == "no_pair"
    for edits in (dict(projected=False),dict(matched=1),dict(fresh=0)):
        unlinked = extract(row(**edits))
        r = analyze(unlinked,after=later)
        assert not r["fully_linked"] and r["next_read"] == r["next_publication"] == [1,2]
        r = analyze(unlinked,after=beyond)
        assert r["next_publication"] == [1,2] and r["next_read"] == [0,0]
    missing = batch({8:current,10:future},8)
    assert missing[1] == dict(cycle=9,status="missing") and len(missing)==12
    for k in ("next_publication","next_read","next_cycle","next_publish_ms_left","next_read_ms_left"):
        assert missing[0][k] is None
    assert missing[0]["latest_entry_vs_previous_read"] == "unknown"
    assert missing[2]["status"] == "no_pair"
    for changed in ({"at":None},{"at":True},{"at":120}):
        try:
            extract(row()|changed)
        except (KeyError,ValueError):
            pass
        else:
            raise AssertionError("invalid publication admitted")
    try:
        analyze(current,after=future)
    except ValueError:
        pass
    else:
        raise AssertionError("gap interpolated")

    # Two matches plus one mismatch for only two candidates cannot certify linkage.
    inconsistent = row()
    inconsistent["row_counts"]["unmatched"] = 1
    previous = old["analyze"](old["extract"](inconsistent),after=old["extract"](nxt))
    assert previous["fully_linked"] and previous["next_read"] == [1,1]
    corrected = analyze(extract(inconsistent),after=later)
    assert not corrected["fully_linked"] and corrected["next_read"] == [1,2]
    # The original slot mismatch labeled cycle 8 as both observed and missing.
    original_slots = old["batch"]({7:old["extract"](row())},7)
    assert original_slots[0]["cycle"] == original_slots[1]["cycle"] == 8
    assert original_slots[0]["status"] == "pair" and original_slots[1]["status"] == "missing"
    try:
        batch({7:current},7)
    except ValueError:
        pass
    else:
        raise AssertionError("cycle 8 accepted as cycle 7")
    return dict(unlinked_variants=3,linked_bound=[1,1],uncertain_bound=[1,2],
                after_last_expiry=[0,0],gap_imputed=False,missing_publication_admitted=False,
                contradictory_link_before=previous["next_read"],contradictory_link_after=corrected["next_read"],
                previous_cycle_duplicated=True,wrong_slot_rejected=True,packet_reads=0,
                limit="An upper bound of two gives no proof of a surviving earlier pair.")


if __name__ == "__main__":
    print(json.dumps(check(),sort_keys=True))
