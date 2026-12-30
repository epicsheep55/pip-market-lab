"""One retrieval of static archives only. No credentials or market APIs."""
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import time
import urllib.request
import urllib.error

ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT / 'archive'
SOURCE = 'https://data.binance.vision/data/futures/um/monthly/fundingRate/BTCUSDT/'


def sha(data):
    return hashlib.sha256(data).hexdigest()


class RefuseRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch():
    commit = json.loads((ROOT / 'Precommit.json').read_text('utf-8-sig'))
    assert sha((ROOT / 'Plan.md').read_bytes()) == commit['plan_sha256']
    ARCHIVE.mkdir(exist_ok=False)
    opener = urllib.request.build_opener(RefuseRedirect)
    receipt = {'source': SOURCE, 'script': sha(Path(__file__).read_bytes()), 'commit': commit,
               'credit': 'Binance Vision, CC BY-NC-SA 4.0, private research only', 'requests': []}
    log = ROOT / 'Source.json'
    for year in (2024, 2025):
        for month in range(1, 13):
            name = f'BTCUSDT-fundingRate-{year}-{month:02d}.zip'
            for filename in (name, name + '.CHECKSUM'):
                entry = {'file': filename, 'utc': datetime.now(UTC).isoformat()}
                receipt['requests'].append(entry)
                try:
                    with opener.open(SOURCE + filename, timeout=18) as response:
                        data = response.read(200001)
                        if response.status != 200 or len(data) > 200000:
                            raise ValueError('response')
                        entry.update(status=response.status, size=len(data), sha256=sha(data))
                    if filename == name:
                        if not data.startswith(b'PK'):
                            raise ValueError('not a zip')
                    else:
                        parts = data.decode('ascii').split()
                        if parts != [sha((ARCHIVE / name).read_bytes()), name]:
                            raise ValueError('checksum mismatch')
                        entry['matches_archive'] = True
                    (ARCHIVE / filename).write_bytes(data)
                except Exception as exc:
                    entry['error'] = type(exc).__name__
                    entry['status'] = getattr(exc, 'code', entry.get('status'))
                    print('Stopped', entry, flush=True)
                    return
                finally:
                    log.write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
                time.sleep(0.35)
            print('Verified', name, flush=True)


if __name__ == '__main__':
    fetch()
