"""Compare guard-free quote logic. No application or network imports."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import re

BASE = Path(__file__).resolve().parents[4]
OLD, NEW = BASE / "operator/trial02", BASE / "fixed/operator/trial02"


def read(path):
    return ast.parse(path.read_bytes())


def one(tree, name):
    result, = [n for n in ast.walk(tree)
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name]
    return result


class Unguarded(ast.NodeTransformer):
    """Specialize known default arguments and undo two local variable extractions."""
    def visit_arguments(self, node):
        if node.kwonlyargs and node.kwonlyargs[-1].arg in ("reference_guard", "reference"):
            assert ast.unparse(node.kw_defaults[-1]) == "None"
            node.kw_defaults.pop()
            node.kwonlyargs.pop()
        return node

    def visit_If(self, node):
        test = ast.unparse(node.test)
        if test == "reference_guard is None":
            return node.body
        if test in ("reference_guard is not None", "reference is not None",
                    "reference_guard is not None and (preview is not True or narrow_bridge)"):
            assert not node.orelse
            return None
        return self.generic_visit(node)

    def visit_Assign(self, node):
        key = ast.unparse(node.targets[0])
        if key == "params":
            self.params = node.value
            assert ast.unparse(node.value) == "route_preview.params(preview_point, src, dst, raw)"
            return None
        if key == "guard_args":
            assert ast.unparse(node.value) == "{} if reference_guard is None else {'reference_guard': reference_guard}"
            return None
        return self.generic_visit(node)

    def visit_keyword(self, node):
        if node.arg is None and ast.unparse(node.value) == "guard_args":
            return None
        if node.arg == "params" and ast.unparse(node.value) == "params":
            node.value = self.params
        return node

    def visit_Expr(self, node):
        # This diagnostic is checked separately below. Preserve the actual refusal.
        if ast.unparse(node).startswith("_note_split("):
            return None
        return node


def verify():
    quote = "data/entry_quotes.py"
    old, new = [read(p / quote) for p in (OLD, NEW)]
    names = [n.name for n in old.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    for name in names:
        assert ast.dump(one(old, name)) == ast.dump(Unguarded().visit(one(new, name))), name
    old_pipeline, new_pipeline = [read(p / "core/pipeline.py") for p in (OLD, NEW)]
    assert ast.dump(one(old_pipeline, "_routes")) == ast.dump(Unguarded().visit(one(new_pipeline, "_routes")))
    route = ast.unparse(one(new_pipeline, "route"))
    assert "with capture_split()" in route and "book.get('reference_only') is True" in route
    assert "reference_checks" not in route
    # Does the displayed diagnostic imply that a fixed quote was selected?
    dashboard = read(NEW / "dashboard/server.py")
    helper = ast.Module(body=[one(dashboard, "_split_cause")], type_ignores=[])
    env = {"re": re}
    exec(compile(helper, "display-only", "exec"), env)
    cause = env["_split_cause"]
    shown = dict(quote_coverage=False, quote_status="entry unsupported route split")
    raw = dict(**shown, cycle=3, reference_only=True, entered=False, approved=False,
               evidence_hash="f"*64, reference_split=[3, "f"*64, "entry_candidate_alternatives3"])
    assert cause(raw, shown, 3) == "alternatives"
    assert cause(raw | {"reference_only": False}, shown, 3) is None
    assert cause(raw, shown, 4) is None
    assert cause(raw | {"approved": True}, shown, 3) is None
    return dict(quote_sha256=[sha256((p / quote).read_bytes()).hexdigest() for p in (OLD, NEW)],
                matching_guard_free_functions=names, matching_ordinary_route=True,
                displayed_cause_without_fixed_selection=True, external_requests=0)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
