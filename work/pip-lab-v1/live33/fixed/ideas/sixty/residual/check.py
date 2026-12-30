"""Artificial indistinguishability witnesses for the proposed anonymous projection."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PINS = {
    "operator/sixty/Plan.md": "700a0261ac6c516826917e4ec9912fde5ebf4cf38f2dc62c1b8ac7344c960860",
    "ideas/eight/native/Agreement.json": "0f1b7e2910a3320bf1b5cb4288fcceac53854235cbd5dc3cea8ca209e75d3e89",
    "ideas/eight/native/lead/sizing.py": "3b539b693e546dafa268e65afb8b5cff4146f1bea934eda96fa316f5f40e0838",
    "operator/study/release.py": "4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897",
    "execution/screen/public_safety.py": "ceee0623ace45761eb628b97aa8680a718efeb8b6d1957b6d76cbad66c3af6c9",
    "robustness/observations/public_observations.py": "6a56de246f8459e4e9c18c816b0e314fae08a356cba31c6ae30113f6478152c8",
}


def check():
    if not __debug__:
        raise RuntimeError("Run without optimization")
    files = {k: (ROOT / k).read_bytes() for k in PINS}
    assert {k: sha256(v).hexdigest() for k, v in files.items()} == PINS
    native = "ideas/eight/native/"
    assert json.loads(files[native + "Agreement.json"])["files"]["lead/sizing.py"] == PINS[native + "lead/sizing.py"]
    old = files["operator/study/release.py"].decode().splitlines()
    assert "new=c.mint not in self.coins" in old[711]
    assert "await item.run()" in old[781] and "self.engine.evaluate" in old[799] and "target_8=" in old[803]
    assert "(c.macro_at,600)" in old[458]
    sales = files["execution/screen/public_safety.py"].decode().splitlines()
    assert "whale_wallets=None" in sales[111] and "macro_at" in sales[290]
    obs = files["robustness/observations/public_observations.py"].decode().splitlines()
    assert '> -6' in obs[181] and '> -10' in obs[181] and '< 20' in obs[182]
    # Reuse the sealed arithmetic only. No discovery, voter, account or quote code.
    api = run_path(str(ROOT / native / "lead/sizing.py"))
    project, verify = api["project"], api["verify"]
    base = dict(btc_change_pct=0, sol_change_pct=0, volatility_pct=5,
                liquidity_usd=50000, whale_wallets=None)

    def labels(f):
        profiles = project(f)
        n, ref = profiles["native_8"], profiles["fixed_10"]
        v = verify(f, amount_raw=n["amount_raw"], gas_micro=n["gas_micro"], reference_raw=ref["amount_raw"])
        return [v["amount_raw"], v["reference_raw"], v["gas_micro"], v["missing_macro"]]

    cases = dict(calm=base, no_macro=dict(base, btc_change_pct=None, sol_change_pct=None, volatility_pct=None),
                 noncalm=dict(base, btc_change_pct=-3), crash_cut=dict(base, btc_change_pct=-6),
                 below_depth=dict(base, liquidity_usd=49999), missing_depth=dict(base, liquidity_usd=None))
    sizes = {k: labels(v) for k, v in cases.items()}
    assert sizes["calm"] == [600000,750000,20000,False]
    assert sizes["no_macro"] == [400000,500000,30000,True]
    assert sizes["noncalm"] == sizes["crash_cut"] == [400000,500000,30000,False]
    assert sizes["below_depth"] == sizes["missing_depth"] == [400000,500000,20000,False]
    assert labels(dict(base, whale_wallets=3)) == sizes["calm"]  # numeric, outside reduced source scope

    def published(record):
        # A held row isolates evidence sufficiency from any assignment or route outcome.
        f = record["reported"]
        nominal, fixed, fee, _ = labels(f)
        row = dict(slot=1, coin=1, pool=1, amount=nominal, preflight=False, attempt=None)
        diag = dict(position=1, slot=1, features=f, target_8=nominal, target_10=fixed,
                    gas_micro=fee, reason="common_preflight")
        return json.dumps([{"position":1,"rows":[row]}, diag], sort_keys=True, separators=(",",":"))

    def deficiencies(record):
        issues = []
        if record["authority"] != "permitted_same_batch":
            issues.append("source")
        if record["bound_key"] != (1,1,1,1):
            issues.append("market_or_rank")
        if record["macro_at"] is None or not 0 <= record["at"]-record["macro_at"] <= 600:
            issues.append("clock")
        if record["at"] >= record["review_at"]:
            issues.append("phase")
        if record["prior"] != record["reported"]:
            issues.append("features_changed")
        if record["evaluated"] != "native_8":
            issues.append("profile")
        return issues

    original = dict(authority="permitted_same_batch", bound_key=(1,1,1,1), macro_at=1000,
                    at=1002, review_at=1005, prior=base, reported=base, evaluated="native_8")
    alternatives = {
        "unverified_copy": dict(authority="unknown"),
        "another_pool": dict(bound_key=(1,1,1,2)),
        "missing_time": dict(macro_at=None),
        "expired": dict(macro_at=401),
        "post_review": dict(at=1006),
        "changed_same_tier": dict(prior=dict(base, liquidity_usd=51000)),
        "changed_tier": dict(prior=cases["below_depth"]),
        "copied_targets": dict(evaluated="retained_8_equity_10"),
    }
    normal = published(original)
    assert not deficiencies(original)
    witness = {}
    for case, override in alternatives.items():
        other = original | override
        assert published(other) == normal
        issues = deficiencies(other)
        assert len(issues) == 1
        evaluated = project(other["prior"])[other["evaluated"]]["amount_raw"]
        witness[case] = [issues[0], evaluated]
    assert witness["changed_tier"][1] == 400000 and witness["copied_targets"][1] == 750000
    return dict(synthetic=True, inputs=PINS, label_order=["target_8","target_10","gas_micro","missing_macro"],
                labels=sizes, same_published_row=json.loads(normal), hidden_difference_and_original_raw=witness)


if __name__ == "__main__":
    result = check()
    if result != json.loads((HERE / "Witness.json").read_bytes()):
        raise SystemExit("Witness changed")
    print("PASS", len(result["hidden_difference_and_original_raw"]), "identical synthetic projections")
