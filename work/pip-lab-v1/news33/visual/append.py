"""Add the reviewed restoration listener and its CSP allowlist entry. No writes on import."""
from pathlib import Path
from base64 import b64encode
from hashlib import sha256
import re

HERE=Path(__file__).resolve().parent


def script():
    return (HERE/'history.js').read_text(encoding='utf8').strip()


def policy_hash(js):
    return "'sha256-"+b64encode(sha256(js.encode('utf8')).digest()).decode('ascii')+"'"


def apply(html):
    js=script()
    policy=policy_hash(js)
    if html.count('script-src ')!=1 or html.count('</body>')!=1 or policy in html or '</script' in js.lower():
        raise ValueError('Expected an unpatched document with one inline script policy')
    if not re.search(r"script-src (?:'sha256-[A-Za-z0-9+/]{43}=' *)+(?:;|\")",html):
        raise ValueError('Unsupported script policy')
    # Keep the listener separate so that all existing hashes and script bytes survive.
    html=html.replace('script-src ','script-src '+policy+' ',1)
    return html.replace('</body>','<script>'+js+'</script>\n</body>',1)


if __name__=='__main__':
    print(policy_hash(script()))
