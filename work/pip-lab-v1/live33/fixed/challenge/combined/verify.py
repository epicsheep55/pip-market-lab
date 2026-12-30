"""Offline verification of the two staged source trees and independent checks."""
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent


def compare():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)):
        raise RuntimeError('Use Python 3.12 -B -I -S with assertions enabled')
    owners = json.loads((HERE / 'Owners.json').read_bytes())
    assert [o['id'] for o in owners] == ['challenge','reference','critic']
    return {o['id']:runpy.run_path(str(HERE / o['file']))['verify']() for o in owners}


def verify():
    fresh = compare()
    assert json.loads(json.dumps(fresh)) == json.loads((HERE / 'Receipt.json').read_bytes())
    assert (HERE / 'Review.md').is_file() and (HERE / 'Handoffs.md').is_file()
    sources = fresh['challenge']['sources']
    return dict(changed=len(sources['changed']), unchanged=sources['unchanged'],
                live_unchanged=sources['live_unchanged'], ordinary_quote_path=fresh['critic']['matching_ordinary_route'],
                ordinary_screens=fresh['reference']['ordinary_screens_matched'],
                ordinary_monitor=fresh['challenge']['display']['ordinary_monitor_cases'])


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
