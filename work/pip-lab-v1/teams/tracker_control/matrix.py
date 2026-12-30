"""Independent PIP-81 comparison in separate interpreters. Synthetic fixture calls only."""
from __future__ import annotations

import asyncio
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fixtures as fx
from fixtures import expect

THIRD = "f9d6bb25df1bbaf2be7befcc6201b7210c22d0d13ed0adc54385c0328feec054"
PF3 = "a44b1880ed632dfdb6600ffe7fadf0d4998708afb313618c0103f6cb0cd27088"
DELTA = 561350


def digest(data):
    return sha256(data).hexdigest()


def configure(version):
    if version == "v2":
        fx.load()
    else:
        manifest = (fx.NOTICE / "v3/Trial.json").read_bytes()
        expect(digest(manifest) == THIRD, "wrong v3 manifest")
        files = json.loads(manifest)
        expect(all(files[k] == v for k, v in (fx.PINS | {"live/preflight.py": PF3}).items()),
               "wrong fixture or preflight pin")
        fx.load(fx.NOTICE / "v3/scratch", PF3)


def alter(r, msg, prior, mode):
    """Invent vectors in compiled message order and reconcile against the original trial."""
    f = fx.f
    names, loaded = fx.keys(msg, r.test_tables)
    j = names.index(fx.tracker) if fx.tracker in names else None
    if j is not None:
        expect(msg.instructions[-1].accounts[r.test_meta] == j, "wrong writable index")
    due = f.SOL - f.FEE - r.rent
    end = due - DELTA
    if mode in ("okay", "offset"):
        end = due
    elif mode == "high":
        end = due + 1
    r.after[0]["lamports"] = end
    if mode == "missing":
        return
    if mode == "one_null":
        r.sim["preBalances"] = None
        return
    if mode == "both_null":
        r.sim.update(preBalances=None, postBalances=None)
        return
    prior_rows = dict(zip(r.test_keys, r.initial, strict=True))
    before = [(prior_rows[k]["lamports"] if prior_rows[k] else 0)
              if k in prior_rows else f.RENT for k in names]
    after = list(before)
    for key, row in zip(r.test_addresses, r.after, strict=True):
        if row and key in names:
            after[names.index(key)] = row["lamports"]
    expect(before[0] == f.SOL and after[0] == end, "payer not first")
    if mode == "start":
        before[0] = f.SOL - DELTA
    elif mode in ("both", "offset"):
        before[0] += 7
    if j is not None:
        if mode == "prior_mismatch":
            before[j] += 1
            after[j] += 1
        if mode not in ("same", "okay", "start", "high", "offset"):
            after[j] += DELTA + {"short": -1, "surplus": 1}.get(mode, 0)
    spare = names.index(next(iter(r.route.candidate_pools)))
    expect(spare not in (0, j), "missing independent writable")
    after[spare] += sum(before) - sum(after) - f.FEE
    expect(min(after) >= 0 and sum(before)-sum(after) == f.FEE, "conservation")
    if mode == "unbalanced":
        after[spare] += 1
    if mode == "end_disagrees":
        after[0] += 1
        after[spare] -= 1
    if mode == "bad_type":
        before[-1] = False
    if mode == "short_vector":
        after.pop()
    if mode == "fee_absent":
        r.sim.pop("fee")
    if mode == "fee_wrong":
        r.sim["fee"] += 1
    if mode == "sim_error":
        r.sim["err"] = "synthetic"
    if mode == "wrong_loaded":
        loaded["writable"].reverse()
    if mode != "omit_loaded":
        r.sim["loadedAddresses"] = loaded
    r.sim.update(preBalances=before, postBalances=after)
    if mode == "one_sided":
        r.sim.pop("postBalances")


def scenarios():
    # case, prior, vector mode, old classification, new classification or old
    yield "absent", "absent", "missing", "low end", "tracker absent"
    yield "present", "present", "missing", "low end", "tracker present"
    yield "wide", "wide", "missing", "low end", "tracker present"
    yield "increase", "absent", "gain", "more", "tracker increase"
    yield "increase_without_loaded", "absent", "omit_loaded", "more", "tracker increase"
    yield "unchanged_absent", "absent", "same", "more", "tracker unchanged"
    yield "unchanged_existing", "present", "same", "more", "tracker unchanged"
    for prior in ("zero", "wrong_user", "wrong_tag", "wrong_program", "small", "large"):
        yield prior, prior, "missing", "low end", None
    for mode in ("one_sided", "one_null", "both_null", "unbalanced", "end_disagrees",
                 "fee_absent", "bad_type", "short_vector"):
        yield mode, "absent", mode, "low end", None
    for mode in ("short", "surplus", "prior_mismatch"):
        yield mode, "absent", mode, "more", None
    yield "nonzero_start", "present", "gain", "more", None
    for mode, expected in (("high", "less"), ("start", "start"), ("both", "both"),
                           ("okay", "accepted"), ("offset", "accepted"),
                           ("fee_wrong", "Inconsistent network fee"), ("sim_error", "Transaction simulation failed")):
        yield mode, "absent", mode, expected, None


async def run(version):
    configure(version)
    seen, profiles, differences, wrong = [], [], Counter(), []
    calls = Counter()

    async def probe(bridge, layout, role, reference, case):
        label, prior, mode, old, new = case
        r = fx.setup(bridge, layout, prior, role)
        alter(r, reference, prior, mode)
        try:
            answer = await r.prepare()
            expect(answer.message == reference, "changed prepared message")
            expect((answer.fee, answer.rent, answer.output) == (fx.f.FEE, r.rent, fx.f.END),
                   "ordinary output changed")
            code = "accepted"
        except fx.pf.PreflightError as exc:
            code = str(exc)
            if code.startswith("Unexpected SOL movement (") and code.endswith(")"):
                code = code[len("Unexpected SOL movement ("):-1]
        needed = (new or old) if version == "v3" else old
        location = ("bridge" if bridge else "direct", layout, role, label)
        if code != needed:
            wrong.append([*location, "different refusal" if code != "accepted" else "unexpected pass"])
        count = fx.verify_reads(r, code != "accepted")
        calls[str(count)] += 1
        # Only aggregate hashes are retained, never a fixture address, response or encoded message.
        seen.append([*location, code == "accepted", digest(json.dumps(r.calls, sort_keys=True).encode())])
        differences[code if code == needed else "unexpected"] += 1

    for bridge in (False, True):
        for layout in ("none", "pool", "loaded", "split"):
            r = fx.setup(bridge, layout)
            reference = (await r.prepare()).message
            fx.verify_reads(r, False)
            names, loaded = fx.keys(reference, r.test_tables)
            j, i = names.index(fx.tracker), r.test_keys.index(fx.tracker)
            expect(reference.is_maybe_writable(j) and reference.instructions[-1].accounts[r.test_meta] == j,
                   "compiler index mismatch")
            profiles.append(dict(shape="bridge" if bridge else "direct", lookup=layout,
                                 meta=r.test_meta, finalized_row=i, balance=j,
                                 static=len(reference.account_keys), total=len(names)))
            for case in scenarios():
                await probe(bridge, layout, "buy", reference, case)
            if len(loaded["writable"]) >= 2:
                await probe(bridge, layout, "buy", reference,
                            ("loaded_order", "absent", "wrong_loaded", "Address table resolution changed", None))
    for bridge, role in ((False, "sell"), (True, "sell"), (False, "wrong_slot"), (True, "wrong_slot"),
                         (False, "stock"), (True, "stock"), (True, "shared"), (False, "repeat")):
        r = fx.setup(bridge, "pool", role=role)
        reference = (await r.prepare()).message
        fx.verify_reads(r, False)
        for mode, old in (("missing", "low end"), ("gain", "more")):
            await probe(bridge, "pool", role, reference, (mode, "absent", mode, old, None))
    expect(not fx.DENIED, "unexpected non-mock I/O")
    return dict(version=version, probes=len(seen), controls=16, results=dict(differences),
                methods_per_probe=dict(calls), fixtures=digest((HERE/"fixtures.py").read_bytes()),
                matrix=digest(Path(__file__).read_bytes()), input_pins=fx.PINS if version == "v2"
                else dict(manifest=THIRD, preflight=PF3), profiles=profiles, discrepancies=wrong,
                decisions_and_mock_requests_sha256=digest(json.dumps(seen).encode()), external_calls=0)


if __name__ == "__main__":
    expect(sys.argv[1:] in (["v2"], ["v3"]), "v2 or v3")
    report = asyncio.run(run(sys.argv[1]))
    print(json.dumps(report, sort_keys=True, indent=2))
    expect(not report["discrepancies"], "classification differences")
