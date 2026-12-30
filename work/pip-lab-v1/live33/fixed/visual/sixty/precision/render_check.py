"""Read-only synthetic regression for the sibling renderer. Python 3.12 -B -I -S."""
from pathlib import Path
from runpy import run_path
import re

HERE = Path(__file__).resolve().parent
fixture = run_path(str(HERE / "fixtures.py"))
verify = run_path(str(HERE / "verify.py"))

STAGE = dict(repeat="Repeat", screen="Screening", size="Sizing", timing="Timing",
             entry="Entry", reverse="Resale", review="Review", verified="Verified", missing="Missing")
REASON = dict(repeat="Already seen", safety="Safety hold", migration="Pool proof missing",
              macro="Market trend hold", unknown="Cause unknown", below_floor="Below minimum",
              unsupported="Unsupported size", no_plan="No eligible plan", deadline="Deadline reached",
              expired="Expired evidence", timeout="Timed out", refused="Price refused",
              transport="Request failed", impact="Impact limit", mismatch="Details differ",
              unverified="Proof missing", late="Too late", matched="Both prices",
              unsent="No request sent", absent="No result")


def details(data, html):
    expected, order, matched = {}, [], []
    held = 0
    for pos in data["positions"]:
        n, state, slots = pos["position"], pos["state"], pos["slots"]
        row = f"screen-{n}"
        order.append(row)
        expected[row] = str(n) + state.capitalize()
        for j in range(1, 4):
            cell = f"slot-{n}-{j}"
            order.append(cell)
            if j > len(slots):
                text = "Unknown" if state in {"interrupted", "missing"} else "No pick"
            else:
                s = slots[j - 1]
                stage = s["stage"]
                held += int(not s["assigned"] and stage != "repeat")
                text = STAGE[stage]
                if stage in {"timing", "missing"}:
                    text += " · Assigned" if s["assigned"] else " · Held"
                text += REASON[s["reason"]]
                if stage == "verified":
                    assert s["minimum"] == 591153
                    matched.append(f"Screen {n}, slot {j} · 59.1153¢ minimum · 55.1153¢ after fees")
            expected[cell] = text
            expected[row] += text
    assert re.findall(r'id="((?:screen|slot)-[0-9-]+)"', html) == order
    expected["held"] = str(held)
    visible = verify["check_labels"](html, expected)
    assert "Synthetic preview only" in visible and "No public results" in visible
    closure = {"preflight": "Stopped before the first screen", "interrupted": "Interrupted example",
               "complete": "Completed example"}
    assert "Order only · " + closure[data["closure"]] in visible
    assert visible.count("after fees") == len(matched)
    assert ("2¢ each way" in visible) == bool(matched)
    assert all(text in visible for text in matched)


def run():
    render = run_path(str(HERE.parent / "render.py"))["render"]
    good, bad = fixture["cases"](), fixture["challenges"]()
    altered = 0
    for name, data in good.items():
        html = render(data)
        assert fixture["check"](data, html)
        details(data, html)
        for key, value in fixture["counts"](data).items():
            marker = f'id="{key}"'
            assert html.count(marker) == 1 and marker + ">" + value in html
            for changed in (html.replace(marker, "hidden"),
                            html.replace(marker + ">", marker + ">9"),
                            html.replace("</main>", f"<b {marker}>{value}</b></main>")):
                try:
                    fixture["check"](data, changed)
                except AssertionError:
                    altered += 1
                else:
                    raise AssertionError((name, key, "accepted altered label"))
    for name, data in bad.items():
        try:
            render(data)
        except ValueError:
            continue
        raise AssertionError((name, "accepted malformed record"))
    assert (len(good), len(bad), altered) == (7, 11, 126)
    return dict(valid=len(good), malformed=len(bad), altered=altered,
                screens=len(good) * 12, slots=len(good) * 36)


if __name__ == "__main__":
    print("PASS", run())
