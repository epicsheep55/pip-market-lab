"""Shared normalized fields for the paper evidence test. Synthetic examples only.

UTC instants are YYYY-MM-DDTHH:MM:SSZ. None marks a field inapplicable or missing.
IDs are nonempty, opaque strings. Evidence references and rule hashes are SHA-256
hex strings. Monetary amounts are integer millionths of a dollar. No floats.
Rule digest covers every field except 'hash'. History is a list of archived
{rule, rows, digest} where digest covers {rule, rows}. Empty history is [].
prior means a flat list of those previous rows. Rows are in observation order.

missed = observed signal, no entry, reason required, unspent balance unchanged.
open = entry paid, no exit proof, debit remains, reason required.
closed = all evidence complete. exit exactly due at entry + hold_seconds, unless
an earlier verified stop_at, then exit exactly stop_at. No substitutions.
Every observation satisfies start <= signal < entry and signal <= as_of.
Frozen settings must predate start. Signals and all actions at most as_of.
Single-position synthetic records. The formulas of the rule are opaque strings.
"""
import hashlib
import json


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                    ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def example_rule():
    rule = dict(frozen="2025-12-31T23:00:00Z", start="2026-01-01T00:00:00Z",
                venue="sample", size="sample-size", entry="sample-entry",
                exit="sample-exit", stop="sample-stop", costs="sample-terms",
                hold_seconds=86400)
    return dict(rule, hash=digest(rule))


def example_row():
    return dict(id="trial-1", rule=example_rule()["hash"], status="closed",
                signal="2026-01-01T00:00:00Z", entry="2026-01-01T01:00:00Z",
                exit="2026-01-02T01:00:00Z", stop_at=None,
                signal_ref=digest("signal-1"), entry_ref=digest("buy-1"),
                exit_ref=digest("sell-1"), costs_ref=digest("costs-1"),
                review_ref=digest("evidence-1"), before=8000000,
                after_entry=7500000, after=7995000, reason=None)
