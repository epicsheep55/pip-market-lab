"""Synthetic wrapper challenge. Run with Python 3.12 -I -S -B."""
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from unittest.mock import patch
import sys

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
import test as fixture
import review


def related():
    rows = fixture.rows
    # One symbol change among 20 decisions creates 19 shared pairs in a union of 21.
    changed = rows("swapped").replace(b",ETH\n", b",BTC\n", 1)
    prior = fixture.cmp.parse(fixture.header + rows("first") + rows("nearby", 19)
                              + rows("unrelated", 20, "BTC") + rows("emptyprior", 0))
    data = fixture.header + rows("b") + rows("a") + rows("d", 18) + rows("c", 19) + changed + rows("quiet", 0)
    new = fixture.cmp.parse(data, prior)
    result = review.pairs(new, prior)
    all_sets = prior | new
    wanted = {}
    tested = 0
    for left, right in combinations(all_sets, 2):
        if left in prior and right in prior:
            continue
        tested += 1
        one, two = all_sets[left], all_sets[right]
        if not one or not two:
            continue
        n, d = len(one & two), len(one | two)
        if Fraction(n, d) >= Fraction(95, 100):
            wanted[tuple(sorted([left, right]))] = n, d, one == two
    got = {}
    for name, record in result.items():
        for relation in record["related"]:
            key = tuple(sorted([name, relation["other"]]))
            assert key not in got
            got[key] = relation["shared"], relation["union"], relation["identical"]
    assert wanted == got
    assert all(tuple(sorted(["c", other])) in got for other in ["a", "b", "first", "nearby"])
    assert ("first", "swapped") not in got
    assert result["quiet"]["action"] == "withhold empty list"
    assert fixture.rejects(lambda: review.pairs({"first": new["a"]}, prior))
    assert review.pairs(dict(reversed(new.items())), prior) == result
    print(tested, "cross-batch and within-batch pairs checked,", len(got), "relations found exactly once")
    print("Identical", sum(x[2] for x in got.values()), "near", sum(not x[2] for x in got.values()))


def owner_case(case):
    # Exercise verify() with controlled, mutually consistent synthetic receipts.
    # The original roster and calendar checks are tested independently in test.py.
    teams = fixture.teams
    pick = "costs/demo"
    author = "costs/reviewer"
    file = author + "/round2/Note.md"
    line = "| costs/demo | original | 19/20 | 8/12 | 2 | 2 |"
    body = ("| A | B | Shared nominations / union | Shared entries / union | Entries only A | Entries only B |\n"
            "|---|---|---:|---:|---:|---:|\n" + line)
    source, evidence = {}, {}
    for team in teams:
        ids = ["lead", "demo", "reviewer"] + [f"worker{i}" for i in range(7)]
        if team == "costs":
            if case == "unlisted reviewer":
                ids[2] = "someoneelse"
            if case == "unlisted candidate":
                ids[1] = "different"
        jobs = []
        for index, uid in enumerate(ids):
            fn = "Review.md" if index == 0 else f"{uid}/Note.md"
            jobs.append(dict(id=uid, file=fn))
            evidence[review.P / team / fn] = f"{team} work product {index}".encode()
        source[review.P / team / "Team.json"] = jobs
    altered = {
        "trailing newline": "costs work product 1\n",
        "cross team case and space": "  COSTS    work\tproduct\n1  ",
        "unicode spacing": "ＣＯＳＴＳ\u00a0work\u2009product 1",
        "empty product": "  \r\n\t",
    }
    if case in altered:
        evidence[review.P / "ideas/worker1/Note.md"] = altered[case].encode("utf8")
    if case == "wrong path":
        file = "costs/other/Note.md"
    if case == "wrong count":
        body = body.replace("19/20", "18/20")
    if case == "wrong candidate":
        body = body.replace(pick, "costs/other")
    if case == "duplicate evidence row":
        body += "\n" + line
    if case == "missing evidence row":
        body = "19/20 across the sample"
    if case == "reversed pair":
        body = body.replace("costs/demo | original", "original | costs/demo")
    if case == "example inside code fence":
        body = "```\n" + body + "\n```"
    if case == "different column meaning":
        body = body.replace("Shared nominations / union", "Tests completed")
    if case == "tilde fence":
        body = "  ~~~\n" + body + "\n  ~~~"
    if case == "duplicate header":
        body += "\n" + body.splitlines()[0]
    if case == "detached row":
        body = body.replace(line, "\n\n" + line)
    receipt = dict(leads=dict.fromkeys(teams, "lead"),
                   share_review=[dict(owner=author, names=[pick, "original"], evidence=file)],
                   overlap=dict(overlap=[dict(prior=pick, closest="original", common=19, union=20)]))
    source[review.HERE / "Verified.json"] = receipt
    evidence[review.P / file] = body.encode("ascii")
    with patch.object(review.owners, "parsed", source.__getitem__), \
            patch.object(review.owners, "check", lambda: deepcopy(receipt)), \
            patch.object(review.choices, "read", evidence.__getitem__):
        return review.verify()


def ownership():
    for case in ("valid", "reversed pair"):
        assert owner_case(case)[0]["owner"] == "costs/reviewer"
        print("ACCEPTED", case)
    for case in ("unlisted reviewer", "unlisted candidate", "wrong path", "wrong count",
                 "wrong candidate", "duplicate evidence row", "missing evidence row",
                 "example inside code fence", "different column meaning", "tilde fence",
                 "duplicate header", "detached row", "trailing newline", "cross team case and space",
                 "unicode spacing", "empty product"):
        assert fixture.rejects(lambda: owner_case(case)), case
        print("REJECTED", case)


if __name__ == "__main__":
    print("review.py", sha256(Path(review.__file__).read_bytes()).hexdigest())
    related()
    ownership()
