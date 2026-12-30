"""Exact population moments from published counts only. No individual ballots."""
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import json


PIN = "ff696f90c5edb0a4993f22f66f3197c290d9887c3a29cb0f5ffb89ca088d8b15"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def moments(hist, negatives, totals):
    n = totals["rows"]
    require(len(hist) == 13 and len(negatives) == 12 and sum(hist) == n, "dimensions")
    require(all(type(x) is int and 0 <= x <= n for x in [*hist, *negatives.values()]), "margins")
    ones = sum(k * f for k, f in enumerate(hist))
    require(ones == 12*n - sum(negatives.values()), "YES total mismatch")
    require(sum(hist[10:]) == totals["ten"], "threshold mismatch")
    if not n:
        return None
    mean = F(ones, n)
    observed = sum(freq * (k-mean)**2 for k, freq in enumerate(hist)) / n
    independent = sum(F(no*(n-no), n*n) for no in negatives.values())
    # Var(sum X_i) = sum Var(X_i) + 2 sum_{i<j} Cov(X_i, X_j).
    covariance = (observed-independent)/132
    second = observed + mean**2
    joint_yes = n*(second-mean)/2
    disagree = n*(12*mean-second)
    joint_no = 66*n-joint_yes-disagree
    require(all(x.denominator == 1 and x >= 0 for x in (joint_yes, disagree, joint_no)),
            "nonintegral pair counts")
    # Only the published both-veto-clear cell is used for this named pair.
    rg, mc = (n-negatives[k] for k in ("RUG_GUARD", "MACRO_CHIEF"))
    yy = totals["both"]
    named = dict(yy=yy, yn=rg-yy, ny=mc-yy, nn=n-rg-mc+yy)
    require(min(named.values()) >= 0 and sum(named.values()) == n, "impossible veto overlap")
    return dict(n=n, yes=ones, count_variance=observed, independent_variance=independent,
                variance_ratio=observed/independent if independent else None,
                mean_pair_covariance=covariance, jointly_yes=int(joint_yes), jointly_no=int(joint_no),
                disagreements=int(disagree), opportunities=66*n, agreement=1-disagree/(66*n),
                independent_joint_yes=joint_yes-66*n*covariance, rug_macro=named)


def proof():
    raw = (Path(__file__).resolve().parents[3]/"day"/"Summary-14.json").read_bytes()
    require(sha256(raw).hexdigest() == PIN, "published summary changed")
    full = json.loads(raw)["complete"]
    windows = full["windows"]
    require([w["index"] for w in windows] == list(range(14)) and not full["missing"], "window order")
    roles = full["negative"]
    require(all(set(w["negative"]) == set(roles) for w in windows), "role set changed")
    require(all(sum(w["negative"][k] for w in windows) == v for k, v in roles.items()), "role totals")
    hist = [sum(col) for col in zip(*(w["histogram"] for w in windows), strict=True)]
    pooled = moments(hist, roles, full["totals"])
    measured = {}
    empty = []
    for w in windows:
        out = moments(w["histogram"], w["negative"], w["totals"])
        if out is None:
            empty.append(w["index"])
        else:
            measured[w["index"]] = out
    require(len(empty) == full["empty"], "empty count")
    for key in ("n", "yes", "jointly_yes", "jointly_no", "disagreements"):
        require(sum(m[key] for m in measured.values()) == pooled[key], key)
    require(all(sum(m["rug_macro"][k] for m in measured.values()) == v
                for k, v in pooled["rug_macro"].items()), "mandatory pair")
    within = {k: sum(m[k]*m["n"] for m in measured.values())/pooled["n"]
              for k in ("count_variance", "independent_variance", "mean_pair_covariance")}
    require(within["count_variance"]-within["independent_variance"] ==
            132*within["mean_pair_covariance"], "within-window decomposition")
    require(roles["POSITION_SIZER"] == 0, "constant role witness")
    result = dict(windows=[dict(index=k, **v) for k,v in measured.items()],
                  empty_windows=empty, pooled=pooled, within_weighted=within,
                  positive_windows=sum(m["mean_pair_covariance"] > 0 for m in measured.values()),
                  repeats=full["totals"]["repeats"], pin=PIN,
                  disproof="A positive mean covariance cannot mean that every pair co-moves. Position Sizer never voted no, so all 11 of its pair covariances are zero and their correlations undefined.",
                  limit="The published joint cell and margins give the mandatory pair. Totals do not supply a full named correlation matrix, cause, vote independence, unique opportunities or proceeds. Empty windows have no estimate.")
    return json.loads(json.dumps(result, default=str))
