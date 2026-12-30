"""PIP-375. Independent anonymous-window check. No app or scanner imports."""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

ROW_SIGNATURE = "52829081278f0f547443f057d0216cc813c76d46c4a193c3b141efaa08ab92e7"
RAW_SHA = "81d49f7f978b99bd64f951aad278a314aad99205b63a84b20fdb329cc15f91e5"


def signature(rows):
    payload = json.dumps(rows, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(payload.encode()).hexdigest()


def verified(r):
    # Reconstruct the source market test separately from quote status.
    flags = ("dex", "source", "confirmed", "same_mint", "same_pool", "covered")
    return (all(r[k] is True for k in flags) and r["asset"] != r["pool"]
            and r["migration_at"] is not None
            and 0 <= Decimal(str(r["at"])) - Decimal(str(r["migration_at"])) <= 90)


def guards(r):
    return verified(r) and r["migration"] is True and r["rug"] is True


def report_label(r):
    if r["quote_reason"] != "verified":
        return r["quote_reason"]
    if r["quote"] is False and r["macro_reason"] == "route_impact":
        return "verified_impact_held"
    assert r["quote"] is True and r["macro_reason"] == "cost"
    return "verified_cost_held"


def decision(r):
    return guards(r) and r["macro"] is True and r["veto"] is False


def counts(group):
    labelled = [r for r in group if r["quote_reason"] == "verified"]
    usable = sum(r["quote"] for r in group)
    assert usable == sum(r["quote"] for r in labelled)
    return dict(rows=len(group), markets_verified=sum(map(verified, group)),
                guard=sum(map(guards, group)), labelled=len(labelled), usable=usable,
                label_fraction=[len(labelled), len(group)], quote_fraction=[usable, len(group)],
                quote_given_label=[usable, len(labelled)],
                labels=dict(Counter(map(report_label, group))),
                macro_reasons=dict(Counter(r["macro_reason"] for r in group)),
                macro_yes=sum(r["macro"] for r in group), veto=sum(r["veto"] for r in group))


def check(rows):
    assert type(rows) is list and len(rows) == 179 and signature(rows) == ROW_SIGNATURE
    assert all(a["at"] <= b["at"] and a["cycle"] <= b["cycle"] for a,b in zip(rows, rows[1:]))
    held, quoted, changed, advances = [], [], [], []
    for i, r in enumerate(rows):
        assert r["i"] == i and r["macro_reason"] == r["inferred"]
        assert r["veto"] is (not (r["rug"] and r["macro"]))
        assert r["macro"] is False and r["veto"] is True
        if r["quote_reason"] == "verified":
            assert guards(r)
            if not r["quote"]:
                assert r["macro_reason"] == "route_impact"
                assert r["impact_kind"] == "none" and r["side"] == "unknown"
                held.append(i)
        if r["quote"]:
            assert r["quote_reason"] == "verified" and r["macro_reason"] == "cost"
            assert r["principal"] == r["amount"] == 500000
            assert r["back"] == 482295 and r["fee"] == 30000
            needed = (19 * r["principal"] + 19) // 20 + 2 * r["fee"]
            assert needed == r["threshold"] == 535000 and r["back"] < needed
            quoted.append(i)
        else:
            assert r["amount"] is r["back"] is r["ceiling"] is None
        # Stronger than any text-only repair. Even granting a quote flag cannot
        # replace the unchanged risk ballot. No synthetic amount is assigned.
        trial = dict(r, quote_reason=report_label(r))
        if trial["quote_reason"] != r["quote_reason"]:
            changed.append(i)
        if decision(trial):
            advances.append(i)
        assert not decision(r) and not decision(dict(trial, quote=True))
    assert held == [3,39,49,57,68,70,71,72,75,81,102,105,141,152,162,167]
    assert quoted == [132] and changed == sorted(held + quoted) and not advances
    protected = [r for r in rows if guards(r)]
    fifty = [r for r in protected if r["principal"] == 500000]
    assert len(protected) == 37 and len(fifty) == 18 and sum(map(verified, rows)) == 144
    sizes = {}
    for p, expected in ((500000, (18,8,1)), (750000, (3,2,0)), (820000, (16,7,0))):
        result = counts([r for r in protected if r["principal"] == p])
        assert (result["rows"], result["labelled"], result["usable"]) == expected
        sizes[str(p)] = result
    assert signature(rows) == ROW_SIGNATURE
    return dict(all=counts(rows), guard=counts(protected), by_guard_principal=sizes,
                original_labels=dict(Counter(r["quote_reason"] for r in rows)),
                impact_held_indices=held, cost_held_indices=quoted, cost_gap_micro=535000-482295,
                derived_labels_changed=len(changed), advanced=len(advances),
                impact_held_pools=len({rows[i]["pool"] for i in held}),
                limits="For the 16 impact holds only the reference size is known. Impact side, magnitude and sale minimum remain unavailable.")


if __name__ == "__main__":
    raw = (Path(__file__).resolve().parents[3] / "steps/window/Rows.json").read_bytes()
    assert sha256(raw).hexdigest() == RAW_SHA
    print(json.dumps(check(json.loads(raw)), sort_keys=True, allow_nan=False))
