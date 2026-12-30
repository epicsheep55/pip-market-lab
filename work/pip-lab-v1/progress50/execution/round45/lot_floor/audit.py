"""PIP-381. Bind invented status inputs to static public source, with no app imports."""
import ast
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "steps/screen/strict"


def source(name, digest):
    body = (ROOT/name).read_bytes()
    assert sha256(body).hexdigest() == digest
    return {node.lineno:node for node in ast.walk(ast.parse(body)) if isinstance(node,ast.stmt)}


def same(node, expected):
    assert ast.dump(node) == ast.dump(ast.parse(expected,mode="eval").body),node.lineno


def check():
    q = source("data/entry_quotes.py","b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496")
    proof = source("agents/proof.py","74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b")
    model = source("core/models.py","b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a")
    cap = model[21].value.value
    assert cap == 1.0 and model[21].targets[0].id == "MAX_SLIPPAGE_PCT"
    same(proof[85].value,'f"{impact:.2f}" if round(impact,2)>MAX_SLIPPAGE_PCT else str(impact)')
    same(proof[86].value,'f"Impact {shown}% exceeds the {MAX_SLIPPAGE_PCT:g}% cap"')
    same(proof[108].test, "c.impact_pct > MAX_SLIPPAGE_PCT")
    same(proof[109].value, "impact_text(c.impact_pct)")

    def impact(n):
        assert n > cap
        shown = f"{n:.2f}" if round(n,2)>cap else str(n)
        return f"Impact {shown}% exceeds the {cap:g}% cap"

    def keyword(line, key="quote_status"):
        item, = [a.value for a in q[line].value.keywords if a.arg==key]
        return item

    assert keyword(433,"quote_full").value is False
    same(q[454].value, "clear_quote(c,'')")
    assert q[469].value.value=="entry" and q[489].value.value=="exit"
    same(q[486].test,"impact > MAX_SLIPPAGE_PCT")
    same(keyword(487),'_impact_text(impact) + " on entry · exit quote skipped"')
    same(keyword(499,"impact_pct"),"max(impact,reverse_impact)")
    assert keyword(499,"quote_full").value is True and keyword(499).value=="verified"
    assert [n.lineno for n in q[474].body if 481<=n.lineno<=490]==[481,486,489,490]
    assert q[481].value.value.func.id == q[490].value.value.func.id == "_leg"
    assert q[486].body[0] is q[487] and isinstance(q[487],ast.Return)
    assert q[394].handlers[0].type.id=="_BridgeMismatch"
    same(q[404].test,"impact > MAX_SLIPPAGE_PCT")
    same(q[405].exc.args[0],'f"{exc} · {_impact_text(impact)}"')
    assert q[239].value.value=="unsupported SOL bridge"
    assert q[264].exc.func.id=="_BridgeMismatch"
    same(keyword(509),'f"{leg} {why}"')
    same(keyword(511),'f"{leg} quote timed out"')
    same(keyword(513),'f"{leg} malformed quote"')
    same(q[508].value,'"no public Jupiter quote (HTTP 400)" if str(exc)=="HTTP 400" else str(exc)')
    assert keyword(461).value=="unsupported venue or quote asset"
    for line in (461,487,509,511,513):
        assert q[line].value.args[0].id=="empty"

    def record(status,kind,side,semantics,*,skipped=False,mixed=False,full=False):
        return dict(status=status,kind=kind,side=side,exit_skipped=skipped,
                    route_also=mixed,full=full,semantics=semantics)

    examples = [
        record(impact(1.001)+keyword(487).right.value,"impact","buy",
               "Entry exceeded the cap. The reader explicitly skipped the reverse quote.",skipped=True),
        record("exit malformed quote","malformed","sale",
               "The reverse stage failed. Neither price remains available for use."),
        record("entry "+q[239].value.value+" · "+impact(1.25),"impact","buy",
               "Both the bridge and impact failed. No explicit exit-skipped suffix.",mixed=True),
        record(keyword(461).value,"unsupported","unknown",
               "The venue or quote asset failed before the first leg."),
        record(keyword(499).value,"verified","unknown",
               "Both prices were returned. The status alone gives no failed side or risk result.",full=True),
    ]
    assert len(set(e["status"] for e in examples))==5
    assert examples[0]["status"]=="Impact 1.001% exceeds the 1% cap on entry · exit quote skipped"
    assert examples[2]["status"]=="entry unsupported SOL bridge · Impact 1.25% exceeds the 1% cap"
    return dict(synthetic=True,examples=examples,
                formats={"failure":"{entry|exit} {reason}",
                         "malformed":"{entry|exit} malformed quote",
                         "timeout":"{entry|exit} quote timed out",
                         "http400":"{entry|exit} "+q[508].value.body.value,
                         "mixed":"{entry|exit} {bridge reason} · Impact {shown}% exceeds the 1% cap"},
                conditional_inference="Only a same-pair verified public quote with a separately established maximum above 1% implies excessive sale impact. Entry above 1% would have stopped before resale.",
                caveat="A side marks the processing stage. It cannot prove a request, execution, or independent price validity.")


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
