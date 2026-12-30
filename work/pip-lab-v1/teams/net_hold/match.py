"""Bidirectional independent audit of the issued ledgers and fee limits."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from record import TEAM, files, read, record, require, validate_runtime

EXPECTED = {
    "Receipt.json": "8e8539855deebefb69cf0a313154780e701d6bd6eb7b3103f6625c42c5e55bab",
    "independent/Receipt.json": "333e0138499ba2efea09fbd1ac623b68defc6749452102d9b806376ac3680380",
    "independent/Agreement.json": "3b8c40f75bf50bddccb54b7caa97d5645e17756e55279daf571711b2010f9f23",
    "independent/FeeAgreement.json": "8175df666d3febdc106e9d77a9557ab8d13f5537fc36a40f99e8dfce0c0615d5",
    "independent/Bound.json": "f39bfec6b975346e3b9ede8355295a4130bd0dd270d7dbd1fe5186bfbe57bf3d",
    "independent/ExclusionCheck.json": "af7ddfc3337da7bc04511b8447ced1cad9ea097fc71feefb4b26db71b7f06dbc",
    "FeeRelief.json": "6fadff7cefdf0ae781d5f21ad342a944782b0b9f0d1b1ccd23c4ba1d4076a067",
    "Publication.json": "9c0d09cc9a4efbca2ce009df9b1116ca67005767b6ed2de1a17d3ec1017c7765",
}
COMMON = ("draw", "marked_draw", "principal_hours", "sol", "best_asset", "best_id",
          "without_best", "without_asset", "net", "gross", "reviews", "signals", "too_small",
          "overlap", "late", "trades")


def same(a, b, label):
    require(type(a) is type(b), "field type " + label)
    if type(a) is list:
        return sum(same(x, y, label) for x, y in zip(a, b, strict=True))
    if type(a) is dict:
        require(a.keys() == b.keys(), "field keys " + label)
        return sum(same(a[k], b[k], label + "." + k) for k in a)
    require(a == b, "field value " + label)
    if type(a) is float:
        require(a.hex() == b.hex(), "field ratio " + label)
    return 1


def verify():
    require(files(EXPECTED) == EXPECTED, "document identity")
    main = read(TEAM / "Receipt.json")
    independent = TEAM / "independent"
    other = read(independent / "Receipt.json")
    pubs = read(TEAM / "Publication.json")
    for hashes in (main["hashes"], pubs["pins"], pubs["outputs"],
                   {"independent/"+k: digest for k, digest in other["files"].items()},
                   {"Seal.json": main["method"], "independent/Seal.json":other["seal"]}):
        require(files(hashes) == hashes, "document contents")
    original = read(TEAM / "Accounts.json")
    replica = read(independent / "Replica.json")
    require(original.keys() == replica.keys() and len(replica) == 30, "all books")
    top = {}
    matches = 0
    for key, ours in original.items():
        theirs = replica[key]
        matches += sum(same(ours[k], theirs[k], key+" "+k) for k in COMMON)
        for k in ("stops", "n", "debits", "credits", "worst_loss", "reasons"):
            same(ours[k], theirs[k], key+" "+k)
        same(ours["net_by_asset"], theirs["asset_net"], key+" asset net")
        same([v[0] for v in ours["extensions"]], theirs["extensions"], key+" extension steps")
        top[key] = max([[8_000_000, 0]] + [[t[8], t[3]] for t in ours["trades"]],
                       key=lambda pair:pair[0])
    agreement = read(independent / "Agreement.json")
    require(agreement["required_scalars"] == matches and agreement["disagreements"] == 0,
            "independent confirmation")
    require(agreement["lead_hash"] == main["hashes"]["Accounts.json"]
            and agreement["independent_hash"] == other["files"]["Replica.json"], "ledger hashes")
    exclusions = read(independent / "ExclusionCheck.json")
    require(files(["independent/Reranks.json"])["independent/Reranks.json"] ==
            main["hashes"]["Exclusions.json"] and exclusions["disagreement_count"] == 0, "rerank")
    bounds = read(TEAM / "FeeRelief.json")
    by_group = read(independent / "Bound.json")
    matched = read(independent / "Displacement.json")["comparisons"]
    fees = read(independent / "FeeAgreement.json")
    require(fees["lead"] == EXPECTED["FeeRelief.json"] and fees["disagreements"] == 0, "fee receipt")
    require(files({"independent/"+k: v for k,v in fees["independent"].items()}) ==
            {"independent/"+k: v for k,v in fees["independent"].items()}, "fee checks")
    require(bounds.keys() == matched.keys() == by_group.keys() and len(bounds) == 15, "fee calendar")
    for key, v in bounds.items():
        for k in ("ceiling", "eligible", "relief"):
            same(v[k], by_group[key][k], key+" "+k)
        for k in ("matched_count", "matched_charges_saved", "matched_net_change",
                  "matched_gross_change", "other_net_change", "net_change"):
            same(v[k], matched[key][k], key+" "+k)
    return dict(sources=EXPECTED, implementation=files(["match.py"]), main_accounts=len(original),
                required_scalars=matches, sale_rows=sum(v["n"] for v in original.values()),
                named_reranks=exclusions["reranked"], rerank_sales=exclusions["six_name_sales"],
                fee_comparisons=len(bounds), disagreement_count=0,
                settled_peaks_usd_millionths_and_epoch_seconds=top,
                note="Each account starts at $8. Zero time is the initial peak if never exceeded.")


if __name__ == "__main__":
    validate_runtime()
    require(sys.argv[1:] in (["make"], ["repeat"]), "match mode")
    print("Match.json", record("Match.json", verify(), sys.argv[1] == "make"))
