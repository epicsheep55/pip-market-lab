"""Choose distinct invented pool keys per venue for successful synthetic round trips."""
from pathlib import Path
import sys
F=Path(__file__).resolve().parent
sys.path.insert(0,str(F))
import stage as st
assert st.F==F and __debug__ and sys.flags.isolated and sys.version_info[:2]==(3,12) and sys.flags.dont_write_bytecode
name='revision'
base=st.source(name)
k='data/entry_quotes.py'
test='tests/test_entry_quotes.py'
before=st.collect()
data=st.blob(st.source('candidate')/k)
assert st.digest(data)=='f1bdb81862225efe89a50f3e8d7acf801eb47e5602f3ec109d6ef34c729b6035'
t=before[test]
start=t.index(b'def _single_bridge(data, venue):')
end=t.index(b'\nclass EntryQuotes',start)
part=t[start:end]
assert part.count(b'BRIDGE_A, venue')==2
part=part.replace(b'BRIDGE_A, venue',b'bridge, venue')
at=part.index(b'    if data["inputMint"]')
nl=b'\r\n' if b'\r\n'in part else b'\n'
new=[b'    # An accepted v4 hop and a CP or CLMM hop cannot share a pool identity.',
     b'    bridge = {"Raydium CLMM": BRIDGE_B,',
     b'              "Raydium CP": str(Pubkey.from_bytes(bytes([8]) * 32))}.get(venue, BRIDGE_A)']
part=part[:at]+nl.join(new)+nl+part[at:]
before[test]=t[:start]+part+t[end:]
before[k]=data
before['tests/test_order_consistency.py']=st.blob(F/'test_order_consistency.py')
assert not base.exists()
for key,v in before.items():st.write(base/key,v)
st.check(name)
