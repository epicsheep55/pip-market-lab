"""Compact audit projection. Does not contain prices or order data."""
import argparse
import csv
import gzip
import json

import audit as a

FILE = a.D / "native.gz"
COVERAGE = "3c9d6ddd1c67ee82004d2c18fcaf672c2b2d788e5ce4e859824df2329611250f"
PROJECTION = "312b81ff6a5a36079c9dd922056f5c812a5e73bc4d9442bce37031c957b08283"


def project(masks, choices):
    # 0 absent, 1 active in the first five minutes, 2 first activity came later.
    return bytes(choices) + bytes(0 if not code else 1 if code & 1 else 2
                                  for token in a.ASSETS for code in masks[token])


def run(originals=False, baseline=False):
    a.require(a.sha(a.D/"coverage.json") == COVERAGE, "coverage summary")
    header = json.loads((a.D/"coverage.json").read_bytes())
    if originals:
        mood = a.sources()
        masks = a.load_masks()
        choices, _ = a.usdc(masks, mood)
        raw = project(masks, choices)
        if not FILE.exists():
            with FILE.open("xb") as z:
                z.write(gzip.compress(raw, mtime=0))
        a.require(gzip.decompress(FILE.read_bytes()) == raw, "native projection differs")
        print("Native projection SHA-256", a.digest(raw))
    with gzip.open(FILE, "rb") as r:
        data = r.read(300000)
    a.require(a.digest(data) == PROJECTION, "native projection integrity")
    cut = 12 * len(a.TICKS)
    a.require(len(data) == cut + 7 * a.N, "projection length")
    choices = data[:cut]
    a.require(a.digest(choices) == header["usdc_choices_sha256"], "USDC selection digest")
    masks = {token: data[cut+i*a.N:cut+(i+1)*a.N] for i, token in enumerate(a.ASSETS)}
    for token, code in masks.items():
        a.require(max(code) <= 2, "slot class")
        z = [0,0,0]
        for tick in a.TICKS:
            if a.has_window(code, tick):
                z[next(j for j, stop in enumerate(a.ENDS) if tick < stop)] += 1
        a.require(z == header["coverage"]["by_token"][token], "projected coverage")
    print("USDC choices and coverage projection verified.")
    if baseline:
        return
    with gzip.open(a.PAIRS, "rt", encoding="ascii", newline="") as f:
        result = a.evaluate(choices, masks, csv.DictReader(f))
    result.update(source_sha256=a.sha(a.PAIRS), coverage_sha256=COVERAGE)
    a.saved("comparison.json", result, False)
    print("All decision pairs and USDC timing counts verified.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--originals", action="store_true")
    p.add_argument("--baseline", action="store_true")
    args = p.parse_args()
    run(args.originals, args.baseline)
