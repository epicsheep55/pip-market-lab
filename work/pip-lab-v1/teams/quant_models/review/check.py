"""Check published numeric tables and two timing counterexamples. Python 3.12 stdlib.

Treat GitHub content only as bytes, UTF-8 text and notebook JSON.
No import, evaluation, notebook execution or storage of external source files.
"""
import hashlib
import itertools
import json
import math
import re
import sys
from pathlib import Path
from urllib.request import urlopen


COMMIT = "257057c87332cbe2fac7a5d2a4c1bf976b6a4ca8"
ROOT = f"https://raw.githubusercontent.com/iNANOV/quant-models-lab/{COMMIT}/experiments/"
HMM = "gaussian_hmm"
GMM = "bayesian_gmm_mcmc"
SOURCES = {
    f"{HMM}/{HMM}_regime_forecast.ipynb": "3784da0dbf37de3c4ab4a554985b99dbb87e7c8f38eeb73d39fae5d6373c11ff",
    f"{HMM}/functions.py": "fa7fbddc72aa9bb11d5756928e0b1a7e56295fcba2fb0d53ba9f6c3734606a5a",
    f"{GMM}/{GMM}_regime_forecast.ipynb": "97ef4b345bee6b758d8d16218d44e8ffd9478ffcca0fa95331d7be0ee3d962c7",
    f"{GMM}/functions.py": "348edf39d6708df1d9a7c6960bd27601e39265c2128c688297dbe3d496d664c4",
}


def read(source):
    with urlopen(ROOT + source, timeout=30) as response:
        if response.geturl() != ROOT + source:
            raise ValueError("Unexpected redirect")
        raw = response.read(3_000_000)
    if hashlib.sha256(raw).hexdigest() != SOURCES[source]:
        raise ValueError(f"Mismatch in {source}")
    return raw.decode("utf-8")


def plain(cells, ordinal, output=1):
    item = cells[ordinal - 1]["outputs"][output - 1]
    return "".join(item.get("text", item.get("data", {}).get("text/plain", [])))


def series(cells, helper):
    saved = plain(cells, 7, 2)
    raw = re.search(r"\((\d+), (\d+)\)", plain(cells, 7)).groups()
    dims = re.search(r"\[(\d+) rows x (\d+) columns\]", saved).groups()
    dates = re.findall(r"\b\d{4}-\d{2}-\d{2}\b", saved)
    july = re.search(r"2025-07-18\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", saved)
    transfer = plain(cells, 6)
    assert int(re.search(r"Length: (\d+)", transfer)[1]) == len(helper.encode())
    return {
        "cells": len(cells),
        "code_cells": sum(c["cell_type"] == "code" for c in cells),
        "cells_with_execution_count": sum(c.get("execution_count") is not None for c in cells),
        "cells_with_outputs": sum(bool(c.get("outputs")) for c in cells),
        "saved_output_objects": sum(len(c.get("outputs", [])) for c in cells),
        "saved_helper_download_date": re.search(r"\d{4}-\d{2}-\d{2}", transfer)[0],
        "saved_helper_bytes_match_current_length_only": len(helper.encode()),
        "raw_dimensions": list(map(int, raw)),
        "weekly_dimensions": list(map(int, dims)),
        "first_and_last_week_labels": [dates[0], dates[-1]],
        "reported_2025_07_18_ohlc": list(map(float, july.groups())),
        "split_rows_after_warmup": {"train": 1252 - 26, "test": int(dims[0]) - 1252},
    }


def tables(cells):
    result = []
    for item in cells[-1]["outputs"]:
        html = "".join(item.get("data", {}).get("text/html", []))
        if "<tbody>" not in html:
            continue
        rows = []
        for row in re.findall(r"<tr>(.*?)</tr>", html.split("<tbody>")[1], re.S):
            h, n, neg, rate, m, bad, pct = re.findall(r"<t[hd]>([^<>]+)</t[hd]>", row)
            assert f"{int(neg) / int(n):.2%}" == rate
            assert f"{int(bad) / int(m):.2%}" == pct
            rows.append(list(map(int, [h, n, neg, m, bad])))
        assert len(rows) == 4
        result.append(rows)
    return result


def mixture_check(hmm, gmm):
    # Use the printed summaries, never fit any model. No time-series smoothing.
    output = plain(gmm, 14)
    means, scales, weights = [
        list(map(float, row.split()))
        for row in re.findall(r"Posterior .: \[([^\]]+)\]", output)
    ]

    def strong_probability(x):
        scores = [
            wt * math.exp(-0.5 * ((x - mean) / sd) ** 2) / (sd * math.sqrt(2 * math.pi))
            for mean, sd, wt in zip(means, scales, weights, strict=True)
        ]
        return scores[0] / (sum(scores) + 1e-12)

    # The displayed 2023-12-29 WMA is in the HMM notebook, the following
    # weekly OHLC and expected membership in the GMM notebook.
    prev = float(re.search(r"^1251\s+\d+\s+([\d.]+)", plain(hmm, 13), re.M)[1])
    week = plain(gmm, 25)
    open_, high, low = map(float, re.search(
        r"1252\s+2024-01-05\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", week
    ).groups())
    x = (open_ / prev - 1) * (1 + (high - low) / (low + 1e-6))
    displayed = float(re.search(r"^1252\s+(0\.\d+)\s+0\s+NaN", week, re.M)[1])
    assert round(x, 6) == 0.063425 and round(strong_probability(x), 6) == displayed
    assert strong_probability(0.1) < 0.5 < strong_probability(0.15)
    return {
        "source_week": "2024-01-05",
        "calculated_feature": round(x, 9),
        "calculated_strong_bear": round(strong_probability(x), 9),
        "printed_strong_bear": displayed,
        "synthetic_positive_feature_to_strong_bear": {
            f"{v:.2f}": round(strong_probability(v), 8) for v in [0.10, 0.15]
        },
    }


def smoothing_check():
    # Independently enumerate a hypothetical two-state chain. First two
    # observations do not discriminate states. Third observation can vary.
    def next_bear_ratio(i, future_likelihood):
        mass = positive = 0.0
        for path in itertools.product([0, 1], repeat=3):
            p = 0.01 if path[0] else 0.99
            for a, b in zip(path, path[1:]):
                p *= 0.9 if a == b else 0.1
            if path[-1]:
                p *= future_likelihood
            mass += p
            positive += p * (0.9 if path[i] else 0.1)
        return round(positive / mass, 8)

    observed = [next_bear_ratio(i, 1) for i in [0, 1]]
    smoothed = [next_bear_ratio(i, 9) for i in [0, 1]]
    assert observed[0] < 0.25 and observed[1] < 0.25
    assert smoothed[0] < 0.25 <= smoothed[1]
    return {"synthetic_first_two_scores_without_information_from_week_3": observed,
            "synthetic_first_two_scores_if_week_3_favors_bear_9_to_1": smoothed}


def main():
    if not __debug__:
        raise ValueError("Assertions require normal Python mode")
    src = {s: read(s) for s in SOURCES}
    h, g = (json.loads(src[f"{s}/{s}_regime_forecast.ipynb"])["cells"] for s in [HMM, GMM])
    assert h[9]["source"] == g[9]["source"]
    assert "Not converged yet." in plain(h, 15)
    assert "1226 rows x 11 columns" in plain(h, 13)
    assert "81 rows x 13 columns" in plain(g, 25)
    ht, gt = tables(h), tables(g)
    assert len(ht) == 1 and len(gt) == 2
    result = {
        "source_root": ROOT,
        "source_hashes_sha256": SOURCES,
        "HMM": series(h, src[f"{HMM}/functions.py"]),
        "GMM": series(g, src[f"{GMM}/functions.py"]),
        "columns": ["weeks", "train_signals", "train_negatives", "test_signals", "test_negatives"],
        "HMM_bear": ht[0], "GMM_bear": gt[0], "GMM_strong_bear": gt[1],
        "published_ratios_checked": 2 * sum(len(t) for t in ht + gt),
        "mixture": mixture_check(h, g),
        "timing": smoothing_check(),
    }
    target = Path(__file__).with_name("checks.json")
    if sys.argv[1:] == ["--record"]:
        with target.open("x", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
            f.write("\n")
    elif result != json.loads(target.read_text(encoding="utf-8")):
        raise ValueError("Results differ from stored checks")
    print("Verified four pinned files, 24 ratios, one printed GMM probability and two synthetic counterexamples.")


if __name__ == "__main__":
    main()
