"""Replay the public market_checks.py diff in memory against frozen trial02 only."""
from pathlib import Path
from hashlib import sha256
import re

HERE = Path(__file__).resolve().parent
BASELINE = HERE.parents[2] / 'operator/trial02/data/market_checks.py'
DIFF = HERE / 'market_source.patch'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def patched():
    original = BASELINE.read_bytes()
    require(sha256(original).hexdigest() ==
            '776495955165b571232ebebf9cc0ee37fda6de89f77cbb145154b315ac893635', 'trial02 changed')
    before = original.decode('utf-8-sig').replace('\r\n', '\n').splitlines(True)
    diff = DIFF.read_text(encoding='utf-8').splitlines(True)
    require(diff[:2] == ['--- a/data/market_checks.py\n', '+++ b/data/market_checks.py\n'], 'target')
    result = []
    i = 2
    cursor = 0
    while i < len(diff):
        header = re.fullmatch(r'@@ -(\d+),(\d+) \+(\d+),(\d+) @@\n', diff[i])
        require(header, 'hunk header')
        a, width, b, new = map(int, header.groups())
        require(a > cursor, 'overlap')
        result.extend(before[cursor:a-1])
        cursor = a-1
        require(len(result) == b-1, 'new offset')
        i += 1
        while i < len(diff) and not diff[i].startswith('@@'):
            op, text = diff[i][0], diff[i][1:]
            require(op in ('+', '-', ' '), 'operation')
            if op != '+':
                require(before[cursor] == text, 'context')
                cursor += 1
            if op != '-':
                result.append(text)
            i += 1
        require(cursor == a-1+width and len(result) == b-1+new, 'unexpected hunk size')
    result.extend(before[cursor:])
    output = ''.join(result)
    compile(output, '<patched market_checks>', 'exec')
    return output


if __name__ == '__main__':
    print(sha256(patched().encode()).hexdigest())
