"""Tamper with a copy in memory only. Recalculate the script hash so the ledger is tested."""
import base64
import hashlib
import json
import re
import runpy
from pathlib import Path
from unittest.mock import patch

check = runpy.run_path(str(Path(__file__).with_name('check.py')))
page = Path(__file__).resolve().parents[2] / 'income_check/Draft-0639a18e3ab9.html'
pin = '0639a18e3ab9fc73fcb6100c3849f8fef006791c11de79e129cf6d4fa78a7c5f'
original = check['sealed'](page, pin)
read = Path.read_bytes
payload, = re.findall(r'^const dataset=(.+);$', original, re.M)


def reject(change, message, key='2022/none/standard/DD'):
    data = json.loads(payload)
    if change:
        change(data['s'][key], data['r'][key+'/2025'])
    body = original.replace(payload, json.dumps(data, separators=(',', ':')))
    js, = re.findall(r'<script>(.*?)</script>', body, re.S)
    script_hash = base64.b64encode(hashlib.sha256(js.replace('\r\n', '\n').encode()).digest()).decode()
    body = re.sub("script-src 'sha256-[^']+'", "script-src 'sha256-" + script_hash + "'", body)
    digest = hashlib.sha256(body.encode()).hexdigest() if change else '0'*64
    with patch.object(Path, 'read_bytes', lambda p: body.encode() if p == page else read(p)):
        try:
            check['verify'](page, digest)
        except ValueError as exc:
            if message in str(exc):
                print('Rejected', exc)
                return
            raise
        raise RuntimeError('Accepted ' + message)


reject(None, 'Hash disagreement')
reject(lambda rows, summary: rows.pop(71), 'DD length')
reject(lambda rows, summary: rows[72].__setitem__(4, 0), '[72][4]')
reject(lambda rows, summary: rows[72].__setitem__(3, rows[72][3]+rows[72][5]), '[72][3]')
reject(lambda rows, summary: rows[72].__setitem__(7, rows[72][0]), '[72][7]')
reject(lambda rows, summary: summary.update(ok=False), '.ok')
reject(lambda rows, summary: summary.update(ok=True), '.ok', '2022/none/standard/JJ')
reject(lambda rows, summary: summary.update(pending=summary['sale'] + summary['claims']), '.pending')
