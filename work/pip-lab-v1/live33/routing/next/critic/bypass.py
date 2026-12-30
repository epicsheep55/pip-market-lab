"""No-client cases for the amended status overlay. Synthetic records only."""
import ast
from pathlib import Path
import runpy
from types import SimpleNamespace as Record


def check():
    delta = runpy.run_path(str(Path(__file__).with_name("delta.py")))
    env, columns, overlay = delta["isolated"]()
    require = delta["require"]
    model = delta["source"]("core/models.py")
    candidate, = [t for t in model.body if isinstance(t, ast.ClassDef) and t.name == "Candidate"]
    keys = {"quote_status", "quote_full", "quote_at", "exit_quote_at"}
    defaults = {n.target.id: ast.literal_eval(n.value) for n in candidate.body
                if isinstance(n, ast.AnnAssign) and n.target.id in keys}
    require(defaults == dict(quote_status="", quote_full=False, quote_at=None, exit_quote_at=None),
            "Candidate defaults changed")
    calls = []

    def unexpected(*args, **kwargs):
        calls.append(1)
        raise AssertionError("A no-client row attempted planning or a request")

    env.update(make_plan=unexpected, enrich_quotes=unexpected)
    blank = dict(defaults, source="live", pair="pool", mint="fictional")
    good = dict(blank, quote_status="verified", quote_full=True, quote_at=970.0, exit_quote_at=972.0,
                quote_mint_in_scope="fictional", quote_pool="pool", entry_quote_raw=500000,
                tokens_quote_raw=8, return_quote_raw=499000, impact_pct=0.2, quote_usdc_price=None)

    def run(data):
        token = Record(**data)
        task = env["_routes"](Record(mode="live"), None, token, {"reference_only": True})
        try:
            task.send(None)
        except StopIteration as done:
            require(done.value is token, "Bypass changed the candidate")
        else:
            raise ValueError("Unexpected asynchronous work")
        finally:
            task.close()
        reason = env["quote_problem"](token, Record(amount=0.50), 1000.0)
        scan = dict(source="live", cycle=9, at=1000.0)
        scan.update({key: eval(value, env, {"route": reason}) for key, value in columns.items()})
        old = dict(scan)
        pairs = []
        exec(overlay, env, dict(client=None, scan=scan, token=token, pair_times=pairs))
        require(len(pairs) == 1 and scan == old and vars(token) == data, "Input mutation")
        row = scan | pairs[0]
        status = dict(mode="live", paper=False, at=1001.0, cycle=9, scans=[row])
        status["quote_monitor"] = env["summarize_quotes"](status)
        measured = env["validated_monitor"](status)
        require(measured == status["quote_monitor"], "Monitor validation mismatch")
        return row, measured

    for sample in (blank, dict(blank, quote_status="verified"), dict(blank, quote_status=None),
                   dict(blank, quote_status="Missing full entry and exit quotes")):
        row, record = run(sample)
        require(row["quote_status"] == "Quote skipped · public reader unavailable"
                and record["skipped"] == 1 and record["requested"] == record["failed"] == 0,
                "Unpopulated candidate counted as demand")
    row, supplied = run(good)
    require(supplied["complete"] == 1 and supplied["requested"] == 1 and supplied["fresh_until"] == 1030.0
            and row["quote_at"] == 970.0 and row["exit_quote_at"] == 972.0, "Supplied pair lost")
    _, stale = run(dict(good, quote_at=930.0, exit_quote_at=932.0))
    _, missing = run(dict(good, exit_quote_at=None))
    _, error = run(dict(blank, quote_status="entry on cooldown"))
    _, space = run(dict(blank, quote_status=" "))
    _, unchecked = run(dict(blank, quote_status="not checked"))
    for record in (stale, missing, error, space, unchecked):
        require(record["requested"] == record["failed"] == 1 and record["complete"] == 0
                and record["fresh_until"] == 0, "Supplied failure semantics changed")
    require(not calls, "An injected candidate invoked a reader")
    return dict(default_or_missing_skips=4, supplied_complete=supplied["complete"],
                supplied_expiry=supplied["fresh_until"], supplied_failures=3,
                ambiguous_nonempty_labels_counted=2, reader_calls=0, provider_requests=0)


if __name__ == "__main__":
    print(check())
