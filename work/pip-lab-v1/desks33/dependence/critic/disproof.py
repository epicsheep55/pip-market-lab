"""Anonymous margins only. Missing roles in these files are never imputed."""
from collections import Counter
from hashlib import sha256
from math import sqrt
from pathlib import Path
import json


PINS = {
    "sample": "354b69a3f0d3db57eabf118116362720f24a5da8d5176b5633ed780b206ee7f2",
    "diagnosis": "0869eaee92e8429bfbf28b3c32b4ec57aa177cd54e16dc0b86836725219a4528",
    "impact": "815a4b5e9fa0ed60862216cc965f99b38c9c84da858949e1c50ac8e323f8a4c1",
    "window": "81d49f7f978b99bd64f951aad278a314aad99205b63a84b20fdb329cc15f91e5",
    "revisit": "b465c5720742ca359f0f752733572bfed9c7ac6abd1c9d49c61c8f50b2fd894f",
    "grouping": "feb8caee3973f0c3de8a39298deabbee574b8afd88e72ff12deb47aae0813b97",
    "amounts": "ec8aaa1600c010c3cf888a6855e4b3c50193b5e047fc221514ddf50736ad599d",
}


def table(pairs):
    cells = Counter(pairs)
    a, b, c, d = (cells[x, y] for x in (True, False) for y in (True, False))
    norm = (a+b)*(a+c)*(b+d)*(c+d)
    return dict(yy=a, yn=b, ny=c, nn=d, n=a+b+c+d, agree=a+d,
                phi=(a*d-b*c)/sqrt(norm) if norm else None)


def summarize(rows):
    fields = ("rug", "macro", "veto", "quote")
    if not all(type(row[k]) is bool for row in rows for k in fields):
        raise ValueError("an unknown result cannot count as no")
    pair = table((row["rug"], row["macro"]) for row in rows)
    return dict(n=len(rows), rug_yes=pair["yy"]+pair["yn"], macro_yes=pair["yy"]+pair["ny"],
                both_yes=pair["yy"], veto=sum(row["veto"] for row in rows),
                rug_macro=pair,
                rug_veto=table((r["rug"], r["veto"]) for r in rows),
                macro_veto=table((r["macro"], r["veto"]) for r in rows),
                either_no_rule_matches=sum(r["veto"] == (not (r["rug"] and r["macro"])) for r in rows),
                macro_no_rule_matches=sum(r["veto"] == (not r["macro"]) for r in rows),
                quote_true=sum(r["quote"] for r in rows),
                no_recorded_macro_reason=sum(r.get("macro_reason") is None for r in rows))


def counterexample(n):
    # Pure logic on n invented rows. Fill four otherwise unobserved binary
    # columns, leaving all evidence and the other unseen columns unchanged.
    if n % 2:
        raise ValueError("use an even-sized witness")
    x = [i % 2 == 0 for i in range(n)]
    toy = [[(b, b, not b, not b) for b in x], [(b, not b, b, not b) for b in x]]
    answers = []
    for rows in toy:
        if any(sum(r) != 2 for r in rows) or any(sum(col) != n//2 for col in zip(*rows)):
            raise AssertionError("changed a row or column total")
        answers.append(table((r[0], r[1]) for r in rows))
    if [r["phi"] for r in answers] != [1.0, -1.0]:
        raise AssertionError("hidden association did not reverse")
    return dict(synthetic_only=True, n=n, hidden_yes_per_row=2, yes_per_hidden_column=n//2,
                possible_pair_tables=answers,
                limit="Two completions of four withheld roles preserve all observed fields, hidden margins and row totals. They make no claim about which ballots the software could issue.")


def proof():
    source = Path(__file__).resolve().parents[3]/"progress50"/"steps"
    all_rows, first_rows, windows = [], [], {}
    previous_end = None
    for name, pin in PINS.items():
        raw = (source/name/"Rows.json").read_bytes()
        if sha256(raw).hexdigest() != pin:
            raise ValueError("projection changed")
        rows = sorted(json.loads(raw), key=lambda row: (row["at"], row["i"]))
        if previous_end is not None and rows[0]["at"] <= previous_end:
            raise ValueError("overlapping windows")
        previous_end = rows[-1]["at"]
        first = {}
        for row in rows:
            first.setdefault(row["asset"], row)
        windows[name] = dict(all=summarize(rows), first=summarize(list(first.values())))
        all_rows.extend(rows)
        first_rows.extend(first.values())
    total, initial = summarize(all_rows), summarize(first_rows)
    for counts in (total, initial):
        if not (counts["veto"] == counts["n"] == counts["either_no_rule_matches"]
                == counts["macro_no_rule_matches"] and counts["rug_macro"]["phi"] is None):
            raise AssertionError("mechanical-veto comparison no longer applies")
    marked = [r for r in all_rows if r.get("quote_reason") == "verified"]
    discordant = [r for r in marked if not r["quote"]]
    prices = [r for r in all_rows if r["quote"]]
    if not all(r["veto"] and not r["macro"] for r in prices):
        raise AssertionError("unexpected approved price")
    return dict(windows=windows, total=total, first_per_asset=initial,
                hypothetical_completions=counterexample(windows["diagnosis"]["all"]["n"]),
                price_conflict=dict(verified_text=len(marked), quote_false_despite_text=len(discordant),
                                    marked_route_impact=sum(r["macro_reason"]=="route_impact" for r in discordant),
                                    quote_true_amounts=sorted(r["amount"] for r in prices),
                                    quote_true_cost_flags=sum(r["macro_reason"]=="cost" for r in prices),
                                    sale_followup_denominator=0, realized_return=None),
                inference_limits=[
                    "Every Macro flag is explicitly false. Missing explanations are unknown causes. They are not evidence that a voter or a quote request ran.",
                    "Veto matches both a mandatory-pair rule and Macro alone. No row tests a Macro yes. High agreement on no cannot identify the rule or a correlation.",
                    "Only two role flags are retained. A migration flag, quote status and veto are not extra named ballots. No 12-role tally, full-ballot unanimity, independent confirmations or causal savings follow.",
                    "A quote flag is not a fill. Neither failed nor successful later sales are identifiable. First-per-asset counts reset each window."],
                checks=len(windows)+2+2+1)
