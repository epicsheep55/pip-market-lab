"""Retained original failure. Explicit null detail disagreed with an absent key."""
def original(final):
    try:
        kind, hop = final.get("split", ("unknown","unknown"))
        return kind, hop
    except TypeError:
        return "invalid"


def check():
    if original({}) != ("unknown","unknown") or original({"split":None}) != "invalid":
        raise AssertionError("counterexample changed")
    return 1
