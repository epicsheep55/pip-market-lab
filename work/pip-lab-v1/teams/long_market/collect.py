"""One bounded download of a public historical table. This does not run during simulation."""
import hashlib, json, urllib.request
from datetime import datetime, timezone
from pathlib import Path
url = "https://pages.stern.nyu.edu/adamodar/New_Home_Page/datafile/histret.html"
path = Path(__file__).resolve().parent
source = path/"private"/"histret.html"
receipt = path/"Source.json"
assert not (source.exists() or receipt.exists())
cap = 1_000_000
status = {'url':url, 'limit':cap, 'accessed':datetime.now(timezone.utc).isoformat(), 'purpose':'Single private study of long-run real returns using published US annual table', 'permission':'https://aswathdamodaran.blogspot.com/2022/01/data-update-1-for-2022-it-is-moneyball.html'}
try:
    with urllib.request.urlopen(url,timeout=25) as res:
        assert res.geturl() == url and res.status == 200 and res.headers.get_content_type() == 'text/html'
        data = res.read(cap+1)
        assert 0 < len(data) <= cap and b'1928' in data and b'2023' in data and b'Inflation' in data
        status.update(code=res.status, bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), last_modified=res.headers.get('Last-Modified'))
        source.write_bytes(data)
except Exception as ex:
    status['error']=str(ex)
    raise
finally:
    receipt.write_text(json.dumps(status,indent=2)+'\n',encoding='utf8')
    print(status)
