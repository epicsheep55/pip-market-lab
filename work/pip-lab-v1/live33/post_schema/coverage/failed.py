"""Retained negative controls. Each deliberately flawed reader must fail its fixture."""

import json
import runpy
from pathlib import Path


def check():
    m = runpy.run_path(str(Path(__file__).with_name("check.py")))
    n, line, status, inspect = (m[k] for k in ("N", "line", "status", "inspect"))
    cut = line(n)
    target = [line(c) for c in range(n + 1, n + 13)]
    published = [status(c) for c in range(n + 1, n + 13)]
    early = cut + b"".join(target[:-1])
    fixtures = (
        ("baseline_counted", early, published[:-1], "incomplete_publications"),
        ("replacement_cycle_counted", early + line(n + 13), published[:-1] + [status(n + 13)],
         "incomplete_publications"),
        ("unterminated_last_line", early + target[-1].rstrip(b"\r\n"), published, "pending_tail"),
    )
    errors = {}
    for name, raw, reports, expected in fixtures:
        # Failed original: count any twelve distinct parseable cycles. splitlines()
        # accepts a valid-looking JSON suffix without a committed delimiter.
        selected = {json.loads(row)["cycle"] for row in raw.splitlines()}
        if name != "baseline_counted":
            selected.discard(n)
        naive = len(selected) >= 12
        corrected = inspect(cut, reports, [{0: raw}])
        if not naive or corrected != expected:
            raise AssertionError(name)
        errors[name] = {"failed_reader": "complete", "fixed_reader": corrected}
    return {"false_completions": len(errors), "retained_failures": errors}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
