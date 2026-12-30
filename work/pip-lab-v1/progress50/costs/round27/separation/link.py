"""Bind a validated synthetic refund to its ledger event and sale review."""
from hashlib import sha256
import json


def _digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                     allow_nan=False)
    return sha256(raw.encode('utf-8')).hexdigest()


def link(event, trade_id, rule, at, sequence, sale_review):
    source = _digest(event)
    fields = dict(id=event['id'], trade_id=trade_id, rule=rule, at=at,
                  amount=event['amount'], sequence=sequence)
    review = _digest(dict(source=source, event=fields, sale=sale_review))
    return dict(fields, source_ref=source, review_ref=review)


def check():
    raw = dict(id='refund-1', buy_id='buy-1', kind='refund', at=1767225600, amount=1009)
    event = raw.copy()
    inputs = dict(trade_id='trade-1', rule='a'*64, at='2026-01-01T00:00:00Z',
                  sequence=2, sale_review='b'*64)
    result = link(event, **inputs)
    # Independent literal encodings make changes to the canonical shape detectable.
    source_text = '{"amount":1009,"at":1767225600,"buy_id":"buy-1","id":"refund-1","kind":"refund"}'
    source = sha256(source_text.encode('utf-8')).hexdigest()
    review_text = (
        '{"event":{"amount":1009,"at":"2026-01-01T00:00:00Z","id":"refund-1",'
        '"rule":"' + 'a'*64 + '","sequence":2,"trade_id":"trade-1"},'
        '"sale":"' + 'b'*64 + '","source":"' + source + '"}'
    )
    review = sha256(review_text.encode('utf-8')).hexdigest()
    tests = {
        'exact output and literal hashes': result == dict(
            id='refund-1', trade_id='trade-1', rule='a'*64, at=inputs['at'], amount=1009,
            source_ref=source, review_ref=review, sequence=2),
        'unchanged source': event == raw,
        'key order independent': result == link(dict(reversed(raw.items())), **inputs),
    }
    for name, changes, context, source_changes in (
        ('different receipt at same value', {'id': 'refund-2'}, {}, True),
        ('different original purchase', {'buy_id': 'buy-2'}, {}, True),
        ('one additional micro-USDC', {'amount': 1010}, {}, True),
        ('new sale review', {}, {'sale_review': 'c'*64}, False),
        ('next ledger position', {}, {'sequence': 3}, False),
        ('different trade', {}, {'trade_id': 'trade-2'}, False),
        ('different frozen rule', {}, {'rule': 'd'*64}, False),
    ):
        other = link(raw | changes, **(inputs | context))
        tests[name] = ((other['source_ref'] != source) == source_changes
                       and other['review_ref'] != review)
    assert all(tests.values()), [name for name, passed in tests.items() if not passed]
    return len(tests)
