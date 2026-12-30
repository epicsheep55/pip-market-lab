"""PIP-408. Inspect frozen anonymous projection definitions only. No reader is executed."""
import ast
from hashlib import sha256
import json
from pathlib import Path

LAB = Path(__file__).resolve().parents[4]
PINS = {
    "watch_lots/match.py": "128ef0d823a3e428bf096da68112a20183bbcb884019a334b1276d49f15fec94",
    "progress50/steps/sample/first.py": "83678b83912e265007c3c1f578a0df2c2fe1aaacc689190435bee31bb532f1b0",
    "progress50/steps/diagnosis/observe.py": "4220f3c7adf18fd59603d480eb9e21393ff790ff392779201bd6f7ee69610dae",
    "progress50/steps/impact/record.py": "1749f3146be7d8848585b4883f114445805f12cb04b523626f13668428bc900c",
    "progress50/steps/revisit/collect.py": "ffc75c783aec63226906553af2db9ba8dbaadd6a38357e66cd217a7b74ecf829",
    "progress50/steps/grouping/read.py": "a3cd687f3d5d76b4fd3b95a5d80c68ba11d0ec88521c8ffd93e2c8d1693fcd8f",
    "progress50/evidence/round49/feed.py": "f1972358812eef85cfe38b629d68283d2ac5af38b6ab47fef170000de604778c",
    "progress50/evidence/round49/fees/audit.py": "1290cde6651aca4f3c4184cf16fbb2ab817579a1f1facbed93b20b5d92d62f85",
    "progress50/evidence/round49/outliers/audit.py": "1d27073db690d0e44bf6e5225805ea71ebf2879a4343677199a2e8ec1c575c04",
}


def check():
    modules = {}
    for rel, pin in PINS.items():
        raw = (LAB / rel).read_bytes()
        assert sha256(raw).hexdigest() == pin
        modules[Path(rel).parent.name] = ast.parse(raw)

    def fn(module, name):
        node, = (n for n in modules[module].body if isinstance(n, ast.FunctionDef) and n.name == name)
        return node

    def fields(module):
        node, = (n for n in modules[module].body if isinstance(n, ast.Assign)
                 and ast.unparse(n.targets[0]) == "FIELDS")
        return set(ast.literal_eval(node.value))

    def args_of(node, func):
        call, = (n for n in ast.walk(node) if isinstance(n, ast.Call) and ast.unparse(n.func) == func)
        return {k.arg: ast.unparse(k.value) for k in call.keywords}

    parse = fn("watch_lots", "parse")
    condition, = (n for n in ast.walk(parse) if isinstance(n, ast.If) and ast.unparse(n.test) == "q == 'usable'")
    parsed = args_of(condition, "r.update")
    assert parsed["units"] == "c['tokens_quote_raw']" and {"buy", "sell", "back"} <= parsed.keys()
    quality = ast.unparse(fn("watch_lots", "quality"))
    assert all(k in quality for k in ("2 ** 64", "'no_full'", "'later_invalid'", "'usable'"))
    sample = fn("sample", "project")
    facts, = (n.value for n in ast.walk(sample) if isinstance(n, ast.Assign)
              and ast.unparse(n.targets[0]) == "facts")
    basic = {k.arg: ast.unparse(k.value) for k in facts.keywords}
    assert basic["quote"] == "quality == 'usable'" and basic["amount"] == "r['amount']"
    assert {"units", "buy", "sell", "back", "scale"}.isdisjoint(basic)
    diag = fn("diagnosis", "annotate")
    extras = args_of(diag, "row.update")
    assert extras["quote_reason"] == "price(c.get('quote_status'))"
    assert "c['return_quote_raw'] if row['quote'] else None" in ast.unparse(diag)
    assert "v['agent'] == 'MACRO_CHIEF'" in ast.unparse(diag)
    price = fn("diagnosis", "price")
    tags, = (ast.literal_eval(n.iter) for n in ast.walk(price) if isinstance(n, ast.For))
    assert dict(tags)["impact"] == "impact" and "if part in v:" in ast.unparse(price)
    assert ast.unparse(price.body[-1]) == "return 'other'"
    impact = args_of(fn("impact", "impact"), "dict")
    assert set(impact) == {"side", "impact_kind", "band", "route_also", "exit_skipped"}
    chain = ast.unparse(fn("revisit", "project"))
    assert all(x in chain for x in ("f.project(logs)", "d.annotate(log, r)",
                                    "record.impact(c.get('quote_status'))", "r['base']"))
    projection = set(basic) | set(extras) | set(impact) | {"base"}
    expected = set("i cycle asset pool at".split()) | fields("fees") | fields("outliers")
    assert projection == expected and len(projection) == 32
    assert "r.keys() == feed['FIELDS']" in ast.unparse(fn("grouping", "execute"))
    assert "enc(model['rows']) == raw" in ast.unparse(fn("grouping", "check_model"))
    assert "row.keys() != FIELDS" in ast.unparse(fn("round49", "_copy"))
    assert "LIMIT = (1 << 53) - 1" in ast.unparse(modules["round49"])
    assert "len(v) > 64" in ast.unparse(fn("round49", "_copy"))
    assert 2**53-1 < 2**64-1 and len(str(2**64-1)) == 20
    return dict(
        source_pins=len(PINS), projected_fields=len(projection), grouping_preserves_rows=True,
        lost_at="match.parse supplies token units and leg times only for usable quotes. sample.first.project omits them.",
        reasons="diagnosis.price takes the first matching category. annotate retains a Macro category and only usable proceeds.",
        retained="Side, impact band, skipped exit, route flag and quote and Macro categories already survive.",
        proposal=dict(
            reason_detail="One fixed code for incomplete versus full but unusable, a specific known refusal, or unknown. No free text.",
            minimum_units="Nullable canonical unsigned decimal string, 1 through 2^64-1. Retain only the verified minimum."),
        boundary="Version the exact field list and change checks together. Missing or skipped sale input cannot be reconstructed from the buy minimum.",
        outcomes_read=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
