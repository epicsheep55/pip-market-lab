"""Synthetic-only chronological supplement. All fields are required.

envelope = {case:<ordinary round25 exercise dict with all gates False, one funded
row open or closed>, refunds:[refund,...], claims:[claim,...]}.
Single first purchase. No prior history, checkpoints or other trades.
Row.after = cash after sale BEFORE ANY refund, even a same-second refund.
If the sale is missing, row.after = row.after_entry and no refund is valid.
Integer millionths of a simulated dollar. UTC seconds YYYY-MM-DDTHH:MM:SSZ.
Refunds may be split into arbitrary positive amounts, present in source order.
Refunds never credit unobserved amounts. The only acceptable nonzero deposit
claim is the exact costs receipt refundable_setup for this one purchase.

Refund = {id:str, trade_id:row.id, rule:row.rule, at:str, amount:int,
          source_ref:hash, review_ref:hash, sequence:int}.
The original event index is buy 0, sale 1, then refunds 2,3,... across times.
review_ref = common.digest(dict(source=source_ref, event=refund with
source_ref and review_ref omitted, sale=row.review_ref)). Hashes are lower-case
SHA-256 hex. Hash consistency does not authenticate any real-world record.
Claim = {trade_id:row.id, refundable_setup:int, due_at:UTC string or None}.
A positive deposit requires a claim even if fully paid. Zero has no claim.
No due_at on open. A due_at on a closed row is at or after sale and may fall
after as_of. Late means strictly later. Unknown dates remain None.

Returned events in source order:
{at:str, sequence:int, kind:"buy"|"sell"|"refund", amount:int, cash:int,
reserved:int}. Amount is unsigned debit or credit. Cash and reserved are AFTER
that event. The report has cash, reserved (unreturned setup), returned,
outstanding (open debit, includes any open setup), completed, open, held,
refunds (event count), events, months, synthetic=True, verified_trades=0,
live_authority=False. Each month includes month, full, opening_cash, purchases,
sale_proceeds, refunds, closing_cash, closing_refundable. Inclusive UTC as_of.
"""
REFUND_FIELDS = {"id", "trade_id", "rule", "at", "amount", "source_ref", "review_ref", "sequence"}
CLAIM_FIELDS = {"trade_id", "refundable_setup", "due_at"}
EVENT_FIELDS = {"at", "sequence", "kind", "amount", "cash", "reserved"}
SEPARATE = " | setup returns separate v1"
