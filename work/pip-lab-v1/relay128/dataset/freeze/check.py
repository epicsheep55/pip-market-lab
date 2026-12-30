"""PIP-444. Match a proposed plan to a separately retained pre-observation pin."""

import hashlib
import json
import re


def _validate(value):
    if type(value) is dict:
        for key, child in value.items():
            if type(key) is not str:
                raise ValueError("Plan keys must be strings")
            _validate(child)
    elif type(value) is list:
        for child in value:
            _validate(child)
    elif type(value) is not str and type(value) is not int:
        raise ValueError("Plan leaves must be strings or strict integers")


def digest(plan):
    """Hash compact sorted-key UTF-8 JSON, preserving list order and exact text."""
    if type(plan) is not dict:
        raise ValueError("The plan must be a dictionary")
    try:
        _validate(plan)
        encoded = json.dumps(plan, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False, allow_nan=False).encode("utf-8")
    except RecursionError as error:
        raise ValueError("Cyclic or excessively deep plan") from error
    return hashlib.sha256(encoded).hexdigest()


def guard(plan, pinned_digest, observed_digest):
    """The caller must independently retain the pin and establish its date."""
    for token in (pinned_digest, observed_digest):
        if type(token) is not str or not re.fullmatch("[0-9a-f]{64}", token):
            raise ValueError("Expected 64 lowercase hexadecimal characters")
    if not digest(plan) == pinned_digest == observed_digest:
        raise ValueError("The plan, pin and observation disagree")
    return True


def check():
    """Run only synthetic checks. The reference hash was computed using .NET."""
    plan = {"window": {"unit": "day", "days": 14}, "scope": ["A", "B"]}
    pin = "cf1aafa8918f3e57a9a02f8225b4326e8f41107456ca94ee4d9ed543e52bfa73"
    reordered = {"scope": ["A", "B"], "window": {"days": 14, "unit": "day"}}
    for variant in (plan, reordered):
        if guard(variant, pin, pin) is not True:
            raise AssertionError("Expected the unchanged plan to match its pin")
    changed = dict(plan, scope=["A", "C"])
    other = digest(changed)
    rejected = []

    def reject(name, fn, *args):
        try:
            fn(*args)
        except ValueError:
            rejected.append(name)
        else:
            raise AssertionError(f"Accepted {name}")

    reject("altered_scope", guard, changed, pin, pin)
    reject("changed_scope_and_observation", guard, changed, pin, other)
    reject("reversed_scope", guard, dict(plan, scope=["B", "A"]), pin, pin)
    reject("changed_window", guard, dict(plan, window={"days": 15, "unit": "day"}), pin, pin)
    reject("substituted_pin", guard, plan, other, pin)
    reject("substituted_observation", guard, plan, pin, other)
    reject("both_digests_substituted", guard, plan, other, other)
    for name, bad in (("upper", pin.upper()), ("short", pin[:-1]),
                      ("nonhex", "g" * 64), ("newline", pin + "\n"), ("bytes", pin.encode())):
        reject("pin_" + name, guard, plan, bad, pin)
        reject("observed_" + name, guard, plan, pin, bad)
    reject("root_list", digest, [plan])
    cycle = []
    cycle.append(cycle)
    for name, bad in (("float", 14.0), ("nan", float("nan")), ("infinity", float("inf")),
                      ("boolean", True), ("null", None), ("tuple", ("A",)), ("set", {"B"}),
                      ("integer_key", {1: "A"}), ("surrogate", "\ud800"), ("cycle", cycle)):
        reject(name, digest, {"nested": [{"leaf": bad}]})
    return {"synthetic": True, "reference_sha256": pin, "accepted": 2,
            "rejected": len(rejected), "rejected_cases": rejected}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True, allow_nan=False))
