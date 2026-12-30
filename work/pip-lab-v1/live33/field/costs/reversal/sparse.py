"""Synthetic boundary tests for the sparse observer count reader.

An absent row_counts object supplies no counts. Within a dictionary each
omitted key defaults to zero. A vote count can exceed the number of scans.
"""


def tests(read) -> int:
    count = 0

    def accepted(row, expected):
        nonlocal count
        result = read(row)
        assert type(result) is tuple and result == expected
        assert all(type(n) is int for n in result)
        count += 1

    def rejected(row):
        nonlocal count
        try:
            read(row)
        except ValueError:
            count += 1
            return
        raise AssertionError("Incomplete or inconsistent counters were accepted")

    # Summary fields never substitute for the absent nested object.
    rejected({"cycle": 1})
    rejected({"cycle": 1, "matched": 2, "pair_50": 1, "cost_veto": 1})
    for invalid in (None, False, 0, [], "", [("matched", 1)]):
        rejected({"cycle": 1, "row_counts": invalid})
    rejected({"row_counts": {}})
    for invalid in (None, False, True, 0, -1, 1.0, "1"):
        rejected({"cycle": invalid, "row_counts": {}})

    accepted({"cycle": 1, "row_counts": {}}, (1, 0, 0, 0, 0))
    accepted({"cycle": 2, "row_counts": {"matched": 2}}, (2, 2, 0, 0, 0))
    accepted({"cycle": 3, "row_counts": {"matched": 3, "pair_50": 2, "pair_82": 1,
                                         "cost_veto": 3}}, (3, 3, 2, 1, 3))
    accepted({"cycle": 4, "row_counts": {"matched": 1, "cost_veto": 1}}, (4, 1, 0, 0, 1))
    accepted({"cycle": 5, "matched": -1, "other": False,
              "row_counts": {"matched": 2, "pair_82": 1, "ignored": []}}, (5, 2, 0, 1, 0))
    accepted({"cycle": 6, "row_counts": {"matched": 0, "pair_50": 0, "pair_82": 0,
                                         "cost_veto": 0}}, (6, 0, 0, 0, 0))
    accepted({"cycle": 7, "row_counts": {"matched": 1, "pair_50": 1,
                                         "cost_veto": 2}}, (7, 1, 1, 0, 2))

    for key in ("matched", "pair_50", "pair_82", "cost_veto"):
        for invalid in (None, True, False, -1, 0.0, 1.0, "1"):
            row = {"matched": 2}
            row[key] = invalid
            rejected({"cycle": 8, "row_counts": row})
    for key in ("pair_50", "pair_82", "cost_veto"):
        rejected({"cycle": 9, "row_counts": {key: 1}})
        rejected({"cycle": 9, "row_counts": {"matched": 0, key: 1}})
    for key in ("pair_50", "pair_82"):
        rejected({"cycle": 10, "row_counts": {"matched": 1, key: 2}})
    rejected({"cycle": 11, "row_counts": {"matched": 1, "pair_50": 1, "pair_82": 1}})
    rejected({"cycle": 12, "row_counts": {"matched": 4}})
    return count
