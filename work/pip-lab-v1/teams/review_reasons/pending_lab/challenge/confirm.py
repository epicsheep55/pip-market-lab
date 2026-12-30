"""PIP-43 second review. Read synthetic output and static source only."""
from hashlib import sha256
from io import BytesIO, TextIOWrapper
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
base = run_path(str(HERE / "audit.py"))
require = base["require"]
content = (HERE.parent / "confirmed.json").read_bytes()
data = json.loads(content)


def chronology():
    count = 0
    for path in data["paths"].values():
        for i, record in enumerate(path):
            t = record["at"]
            require([record[k] for k in ("observed", "started", "reference", "at")] ==
                    [t - 22, t - 20, t - 1, 1400 + 400 * i], "chronology mismatch")
            if record["action"] == "FAILED_BUY":
                require(record["observed"] >= path[i-1]["at"] + 1 + 300, "cooldown")
            count += 1
    return count


def marker(newline):
    # Construct one synthetic record independently, using the timestamp for 1,400 seconds UTC.
    row = dict(utc="1970-01-01T00:23:20+00:00", at=1400, event="finalized",
               signature="example-1", cycle=1, run_id="fiction", mint="item", action="BUY",
               slot=1001, halted_stop=False, token_program="unit")
    stream = BytesIO()
    text = TextIOWrapper(stream, encoding="utf-8", newline=newline)
    text.write(json.dumps(row, separators=(",", ":")) + "\n")
    text.flush()
    line = stream.getvalue()
    cleared, merged = [], []
    for i in range(len(line) + 1):
        prefix = line[:i]
        if not prefix:
            cleared.append(i)
            continue
        try:
            require(json.loads(prefix.splitlines()[-1]) == row, "changed prefix")
        except json.JSONDecodeError:
            continue
        cleared.append(i)
        later = prefix + b'{"event":"second"}\n'
        try:
            json.loads(later.splitlines()[-1])
        except json.JSONDecodeError as error:
            require(error.msg == "Extra data", "unexpected error")
            merged.append(i)
    require(merged == [202], "merged prefix")
    return {"line_bytes": len(line), "prefixes_checked": len(line)+1,
            "incomplete_prefixes_blocking": len(line)+1-len(cleared),
            "cleared_prefix_lengths": cleared, "later_concatenation_errors": merged}


lf, crlf, default = marker("\n"), marker("\r\n"), marker(None)
require(default == crlf, "expected Windows newline convention in this review")
for k, value in lf.items():
    if k != "later_concatenation_errors":
        require(data["marker"][k] == value, (k, value))
merged = data["marker"]["without_separator"]
target = base["snapshot"](2, book=True, archive=True, marker=False, pending=True)
require(not base["differences"](merged["ending"], target), "merged record accounting")
require(merged["physical_lines_in_memory"] == 1 and merged["retries_still_pending"] == 2,
        "merged record outcome")
review = {
    "scope": "Synthetic in-memory reconstruction. No file append, application import or session access.",
    "input_sha256": sha256(content).hexdigest(),
    "source_sha256": base["source_checks"](),
    "verified": base["compare"](data["paths"]),
    "other_checks": base["compare_other"](data),
    "chronology_rows": chronology(),
    "negative_controls": base["negative_controls"](),
    "LF": lf, "CRLF": crlf, "default_in_memory_text_stream": "CRLF",
    "merged_record_economic_totals": target,
}
print(json.dumps(review, indent=2))
