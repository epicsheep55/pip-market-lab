"""A small invented sample. Executing this module only checks the saved example."""
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import pilot

T = 1_800_000_000_000


def pair(n=1, t=T):
    row = dict(mint=f"S{n}", pool=f"P{n}", symbol=f"T{n}", quote="USDC",
               ambiguous_symbol=False, tvl=str(120_000 + n * 103),
               volume_24h=str(5_000 + n * 547), observation_ms=t-2_000, received_ms=t-1_500)
    proof = dict(mint=row["mint"], pool=row["pool"], quote="USDC", verified_identity=True,
                 all_costs=True, buy_ms=t-1_000, buy_received_ms=t-800, sell_ms=t-500,
                 sell_received_ms=t-200, ticket_micro=620_000, minimum_micro=100_000,
                 buy_depth_micro=1_000_000, bought_units=100, sell_units=100,
                 sell_depth_units=100, sale_micro=620_000, buy_cost_micro=1_000,
                 sell_cost_micro=1_000, locked_micro=0)
    return row, proof


def build(rows, proofs, t=T):
    raw = pilot.canonical(dict(format="PIP250.1", mode="synthetic", decision_ms=t, rows=rows))
    return raw, pilot.canonical(dict(snapshot_sha256=sha256(raw).hexdigest(), proofs=proofs))


def example():
    rows, proofs = [], []
    for i in range(1, 9):
        row, proof = pair(i)
        if i == 2:
            proof.update(locked_micro=179_000, sale_micro=615_800)
        if i == 3:
            proof.update(locked_micro=179_001)
        if i == 4:
            proof.update(sale_micro=615_799)
        if i == 5:
            proof.update(sell_units=99)
        if i == 6:
            row.update(observation_ms=None)
        if i == 7:
            row.update(quote="WSOL")
            proof.update(quote="WSOL")
        rows.append(row)
        if i != 8:
            proofs.append(proof)
    snapshot, proof = build(rows, proofs)
    result = pilot.run(snapshot, proof)
    history = pilot.canonical(result["memory"])
    second = pilot.run(snapshot, proof, history, 3)
    assert len(result["comparisons"]) == 2 and len(result["queue"]) == 5
    assert second["counts"]["memory_held"] == 8 and not second["comparisons"] and not second["queue"]
    return {"Synthetic.json": snapshot, "Proof.json": proof, "Prior.json": history,
            "Decision.json": pilot.canonical(result)}


if __name__ == "__main__":
    for name, content in example().items():
        if (ROOT / "examples" / name).read_bytes() != content:
            raise SystemExit(f"Sample mismatch in {name}")
    print("Reproduced invented evidence, decisions and memory. No new work on replay.")
