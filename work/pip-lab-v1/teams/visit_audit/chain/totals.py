"""Pure arithmetic cross-check. Pass aggregate dictionaries only. No file access."""
FIELDS = {"starts", "overlap", "reappeared", "first_available", "strict_chain", "any_chain",
          "other_mandatory", "all_history", "actual_pattern", "veto_return", "approval", "pools"}


def require(value, label):
    if not value:
        raise ValueError(label)


def valid_count(n):
    return type(n) is int and n >= 0


def verify(out, summary):
    """Check PIP-49 out against PIP-44 summary after the study runs its file and period checks."""
    names = ("focus", "others")
    require(set(out) == set(names) | {"checked", "unverified_or_no_time", "extra_slots"}, "block fields")
    all_rows = summary["all"]
    primary = summary["mandatory_except_holder"]
    require(all(valid_count(out[k]) for k in ("checked", "unverified_or_no_time", "extra_slots")), "totals")
    require(out["checked"] + out["unverified_or_no_time"] == all_rows["rows"] and
            out["checked"] <= all_rows["history_consistent"], "history coverage")
    for name in names:
        g = out[name]
        require(set(g) == FIELDS and all(map(valid_count, g.values())), "group fields")
        require(g["strict_chain"] <= g["any_chain"] <= g["first_available"] <= g["reappeared"] <= g["starts"],
                "chain subsets")
        require(g["approval"] <= g["actual_pattern"] <= g["other_mandatory"] and
                g["other_mandatory"] + g["veto_return"] <= g["strict_chain"], "final vote subsets")
        require(g["all_history"] <= g["strict_chain"] and
                g["all_history"] + g["other_mandatory"] - g["strict_chain"] <= g["actual_pattern"],
                "three history votes plus seven required")
        require(g["pools"] <= g["starts"] <= 4 * g["pools"], "20-minute spacing in 70 minutes")
        bound = primary["rows"] if name == "focus" else all_rows["rows"] - primary["rows"]
        require(g["starts"] + g["overlap"] <= bound, "available candidates")
    total = lambda k: sum(out[n][k] for n in names)
    require(out["extra_slots"] == 2 * out["focus"]["starts"], "hypothetical visits")
    require(total("starts") + total("overlap") <= out["checked"] and
            total("starts") <= 4 * all_rows["pools"], "start limit")
    require(out["focus"]["pools"] <= primary["pools"] and out["others"]["pools"] <= all_rows["pools"],
            "distinct pools")
    # Follow-up intervals are disjoint within a pool. A terminal can be the next anchor.
    minimum_pools = max(out[n]["pools"] for n in names)
    require(total("reappeared") + total("any_chain") + minimum_pools <= out["checked"], "follow-up capacity")
    for label, available in {"approval": all_rows["stored_approvals"], "actual_pattern": all_rows["actual_pattern"],
                             "other_mandatory": primary["rows"], "veto_return": all_rows["rows"] - all_rows["both_veto_yes"],
                             "all_history": all_rows["rows"] - max(all_rows["negative"][k] for k in
                             ("DEV_WATCHER", "X_SENTIMENT", "TG_SCANNER"))}.items():
        require(total(label) <= available, "terminal total " + label)
    return True
