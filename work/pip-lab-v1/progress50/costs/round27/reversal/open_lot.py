"""An absent exit leaves one paid entry, one open lot and no cash recovery."""
from copy import deepcopy


def challenge(adapt, sample):
    base = deepcopy(sample())
    buy, sale, refund = base["events"]
    gap = dict(id="gap", kind="missing", asset=buy["asset"], at=sale["at"])
    base.update(role="missing", events=[buy, gap], due_at=None)
    count = 0

    for deposit in (buy["rent"], 1, 0):
        packet = deepcopy(base)
        entry = packet["events"][0]
        entry["rent"] = deposit
        if deposit == 1:
            entry["fees"] = dict(network=17, priority=5, setup=31, other=3)
        fees = entry["fees"]
        basis = entry["principal"] + sum(fees.values())
        cash = 8_000_000 - basis - deposit
        result = adapt(deepcopy(packet))
        assert result["held"] is True
        assert result["cash"] == cash and result["reserved"] == deposit
        assert result["net"] == result["returned"] == 0
        envelope = result["envelope"]
        case = envelope["case"]
        row, = case["rows"]
        assert row["id"] == base["signal"]["id"] and row["status"] == "open"
        assert row["exit"] is row["exit_ref"] is row["review_ref"] is None
        assert not {"refund_ref", "refund_refs", "returned", "refunds"}.intersection(row)
        assert row["before"] == 8_000_000 and row["after_entry"] == row["after"] == cash
        assert envelope["refunds"] == []
        claim = dict(trade_id=row["id"], refundable_setup=deposit, due_at=None)
        assert envelope["claims"] == ([claim] if deposit else [])
        assert set(case["receipts"]) == {row["costs_ref"]}
        proof = case["receipts"][row["costs_ref"]]
        assert proof["role"] == "costs"
        amounts = {key: item["amount"] for key, item in proof["items"].items()}
        assert amounts == dict(entry_fee=fees["network"] + fees["priority"] + fees["other"],
                               setup=fees["setup"], refundable_setup=deposit)
        assert row["before"] - row["after"] == entry["principal"] + sum(amounts.values())
        assert result["cash"] + result["reserved"] + basis == row["before"]
        count += 1

    def refuse(label, **changes):
        nonlocal count
        try:
            output = adapt(deepcopy(dict(base, **changes)))
        except ValueError:
            pass
        else:
            if output is not None:
                assert output.get("envelope") is None, label
                assert output.get("returned", 0) == 0, label
        count += 1

    refuse("refund before disposal", events=[buy, gap, refund])
    refuse("deposit due while open", due_at=gap["at"])
    refuse("gap labeled timed sale", role="timed")
    refuse("sale labeled missing", events=[buy, sale])
    refuse("purported sale proceeds", events=[buy, dict(gap, minimum=sale["minimum"])])
    refuse("appended sale after gap", events=[buy, gap, sale])
    refuse("invented refund reference", events=[buy, dict(gap, refund_ref="a"*64)])
    refuse("credited reserve while open", events=[buy, dict(gap, returned=buy["rent"])])
    return count
