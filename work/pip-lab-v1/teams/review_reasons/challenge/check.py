"""Read only named source files as text. No application imports or execution."""
import ast
from hashlib import sha256
import json
from pathlib import Path


source = Path(__file__).resolve().parents[5] / "outputs" / "crypto_consensus" / "live"
checks = {
    "orders": {
        "submit": ("journal.reserve(", "ages = await recheck(order)", "verify_times(ages, 'before broadcast')", "await _broadcast("),
        "Journal.reconcile": ("receipt = await rpc.receipt(", "return 'pending'", "book.apply_failed_fee(", "self._finish('failed'", "book.apply(", "archive_receipt(", "self._finish('finalized'"),
        "Journal.resolve_expired": ("time.time() - p['at'] > 180", "p['last_height'] + 32 < height", "await rpc.receipt(", "await rpc.balances(", "self._finish('expired')"),
    },
    "session": {
        "Session.tick": ("if self.journal.pending:", "await self.journal.reconcile(", "if not self._pending_recent():", "view = await self.observe()", "await self.next_order(", "self.book.exit_still_valid(", "await submit("),
        "Session._pending_recent": ("fresh(pending.get('at'), now, 180)", "time.monotonic()", "elapsed <= self._pending_clock[1]"),
        "Session.next_order": ("exits = self.book.exits(", "return exit_for(", "self.last_scan = batch", "return await entry_for("),
    },
    "book": {
        "_signal": ("D('.85')", "'HARD_STOP'", "D('.9')", "'TRAILING_STOP'", "D('1.2')", "return TP1", "D('1.4')", "return TP2"),
        "_exit_units": ("if action in STOPS else max(1, lot['raw'] // 2)",),
        "Book.apply": ("lot['raw'] += units", "s['realized'] =", "if lot['raw']:", "lot['tier'] += 1", "del s['lots'][mint]", "now + COOLDOWN"),
    },
    "rpc": {"Rpc.receipt": ("'getTransaction'", "'commitment': 'finalized'", "None if record is None")},
}
result = {"method": "AST source order only. No application execution or session data.", "sources": {}}
for name, functions in checks.items():
    data = (source / (name + ".py")).read_bytes()
    tree = ast.parse(data.decode("utf-8-sig"))
    result["sources"][name] = item = {"sha256": sha256(data).hexdigest(), "checked": []}
    for path, fragments in functions.items():
        node = tree
        for part in path.split("."):
            node, = [child for child in node.body if getattr(child, "name", None) == part]
        body = ast.unparse(node)
        for fragment in fragments:
            _, sep, body = body.partition(fragment)
            if not sep:
                raise ValueError((name, path, fragment))
        item["checked"].append(path)
print(json.dumps(result, indent=2))
