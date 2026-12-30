"""Separate narrower candidate for a failed report alongside known DEX failures."""
from pathlib import Path
from hashlib import sha256
from difflib import unified_diff

HERE = Path(__file__).resolve().parent
REL = 'data/review_memory.py'
BASE = '19799233d57dd5198de0454b4f9bab27544c0b4469412d7ab3d245b877e2afb6'
IMPORT = 'from agents.risk import MAX_SINGLE, MAX_TOP10, MIN_LOCKED, rug_issues'
ANCHOR = '                and isinstance(r.get("vetoes"), (list, tuple))'
EXTENSION = '''                and number(e.get("age_minutes"), MIN_AGE_MINUTES)
                and number(e.get("liquidity_usd"), MIN_DEPTH)
'''


def parts():
    previous = (HERE.parent / 'candidate' / REL).read_text(encoding='utf-8')
    assert sha256(previous.encode()).hexdigest() == BASE
    assert previous.count(ANCHOR) == previous.count(IMPORT) == 1
    new = previous.replace(IMPORT, 'from agents.risk import MIN_AGE_MINUTES, MIN_DEPTH\n' + IMPORT)
    new = new.replace(ANCHOR, EXTENSION + ANCHOR)
    compile(new, REL, 'exec')
    patch = ''.join(unified_diff(previous.splitlines(True), new.splitlines(True),
                                 fromfile='a/'+REL, tofile='b/'+REL, n=4))
    return new, patch


def verify():
    new, patch = parts()
    assert new == (HERE / REL).read_text(encoding='utf-8')
    assert patch == (HERE / 'Extra.patch').read_text(encoding='utf-8')
    return sha256(new.encode()).hexdigest()


if __name__ == '__main__':
    print(verify())
