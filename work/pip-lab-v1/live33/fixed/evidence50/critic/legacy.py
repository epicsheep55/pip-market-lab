"""Read the closed Order contract as text. All example fragments are fictional."""
from hashlib import sha256
import json
from pathlib import Path


LAB = Path(__file__).resolve().parents[4]
ROOT = "progress50/execution/round27/"
SOURCES = {
    ROOT+"Contract.md": "1136d3183c058fdcd4233b5c5ed8699e85c0c84164ab287a5b6bbba0fd8603e0",
    ROOT+"handoff.py": "586b7e4a6d32faf816d0707fa60443280883290ce8a246d18feb2557641437f9",
    ROOT+"exact_units/rule.py": "289e4c44aabe6a90a5a7c154c928bc2901032792ac39e9abd652141e302d7ba5",
    ROOT+"lot_floor/rule.py": "735188c27ac4aa006dc55a43071f3dac15f9d7729c50e678d0bf5176b41e8903",
}


def proof():
    # Check necessary conditions only. No import or execution of earlier studies.
    order = "https://api.jup.ag/swap/v2/order"
    fragments = {
        "Contract.md": (order, "No hash can establish who issued a record."),
        "handoff.py": ('x["source"]==quantities.SOURCE', 'add("provenance",path.check(x))',
                       'earlier["market_eligible"] and not issues'),
        "exact_units/rule.py": (f'SOURCE = "{order}"', 'sha256(canonical).hexdigest() == digest'),
        "lot_floor/rule.py": (f'ORDER = "{order}"', '_SIDES = ("buy", "sale")',
                              'not _same(receipt["source"], ORDER)',
                              'not _same(receipt["requested_bps"], 74)'),
    }
    for path, needles in fragments.items():
        data = (LAB / ROOT / path).read_bytes()
        if sha256(data).hexdigest() != SOURCES[ROOT + path] or any(
                s not in data.decode("utf-8") for s in needles):
            raise AssertionError(path)

    # A compact witness, not a complete handoff or an authentic Order receipt.
    # The original stays separate. A replacement cannot overwrite it here.
    original = dict(source="Build", buy_source="Build", sale_source="Build",
                    requested_bps=[75, 75], lot=993, reverse_input=993,
                    macro_after_pricing="veto")
    header = original | dict(source=order)
    renamed = header | dict(buy_source=order, sale_source=order)
    rewritten = renamed | dict(requested_bps=[74, 74])
    def canonical(fragment):
        return json.dumps(fragment, sort_keys=True, separators=(",", ":")).encode("ascii")

    tests = {
        "original_source_excluded": original["source"] != order,
        "header_change_leaves_both_legs_wrong": header["buy_source"] != order
                                                and header["sale_source"] != order,
        "all_source_labels_changed_still_wrong_request": renamed["requested_bps"] != [74, 74],
        "changed_requests_do_not_restore_original": canonical(rewritten) != canonical(original),
        "veto_and_lot_survive_every_edit": all(
            p["macro_after_pricing"] == "veto" and p["lot"] == p["reverse_input"] == 993
            for p in (original, header, renamed, rewritten)),
    }
    if not all(tests.values()):
        raise AssertionError(tests)
    return dict(checks=len(tests), tests=tests, pinned_sources=len(fragments),
                decision="Keep both fictional Build legs as diagnostic evidence. The later Macro veto still blocks the market.",
                disproof="The original handoff requires Order on each leg and requests of 74 bps. Even changing the fictional 75 bps and all three labels cannot turn the retained Build record into Order evidence.",
                limit="A reader with only a rewritten copy cannot authenticate its origin from matching labels or a recomputed digest.",
                next_test="Compare each original leg and request against the independently retained source before accepting a handoff.",
                synthetic=True, credit_added=0, verified_trades=0, live_authority=False)
