"""Check local links and compare SHA-256 pins without external access."""
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import unquote

root = Path(__file__).resolve().parent
index = root / 'Hashes.json'
files = sorted(p for p in root.rglob('*') if p.is_file() and p != index and '__pycache__' not in p.parts)
pins = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
links = 0
for p in (f for f in files if f.suffix == '.md'):
    for target in re.findall(r'\[[^\]]+\]\(([^)]+)\)', p.read_text('utf-8-sig')):
        if target.startswith(('https://', 'http://', '#')):
            continue
        path = (p.parent / unquote(target.split('#')[0])).resolve()
        if not path.is_file() and path != index:
            raise ValueError(f'{p.name} missing link to {path.name}')
        links += 1
if index.exists():
    old = json.loads(index.read_text('utf-8'))['sha256']
    if old != pins:
        raise ValueError([name for name in set(pins)|set(old) if old.get(name) != pins.get(name)])
else:
    index.write_text(json.dumps({'scope': 'PIP-302 local research. Public historical data from Binance Vision, CC BY-NC-SA 4.0.',
        'sha256': pins}, indent=2)+'\n', encoding='utf-8')
print(len(pins),'hashes;',links,'local links checked')
