"""Exercise the independent checker with in-memory changes. Never alter the page."""
import base64
import hashlib
import re
import runpy
import sys
from pathlib import Path
from unittest.mock import patch

check = runpy.run_path(str(Path(__file__).with_name('check.py')))
page = check['LAB'] / 'status_view/Draft-cd8202c2fcc2.html'
pin = 'cd8202c2fcc29a63ba70d2675f0f4cc5c74dafa1b2570c1bcb94f0c13be31490'
source = check['checked'](page, pin)
read = Path.read_bytes


def challenge(old, new, message):
    changed = source.replace(old, new, 1)
    new_pin = '0' * 64
    if old:
        assert changed != source
        js, = re.findall(r'<script>(.*?)</script>', changed, re.S)
        digest = base64.b64encode(hashlib.sha256(js.replace('\r\n', '\n').encode()).digest()).decode()
        changed = re.sub("script-src 'sha256-[^']+'", "script-src 'sha256-" + digest + "'", changed)
        new_pin = hashlib.sha256(changed.encode()).hexdigest()
    with patch.object(sys, 'argv', ['check.py', str(page), new_pin]), \
         patch.object(Path, 'read_bytes', lambda p: changed.encode() if p == page else read(p)):
        try:
            check['run']()
        except ValueError as error:
            if message in str(error):
                print('Rejected', error)
                return
            raise
        raise RuntimeError('Accepted altered page')


challenge('', '', 'Hash disagreement')
challenge('"balance":4171484', '"balance":4171485', 'standard.years[0].balance')
challenge('"num":5', '"num":4', 'standard.bills.available.years[3].num')
challenge('"issue":"FSLR"', '"issue":""', 'standard.years[2].issue')
challenge('"below":87283030', '"below":87283031', 'higher.panels[2].below')
challenge('"limit":273746', '"limit":273747', 'standard.limit')
