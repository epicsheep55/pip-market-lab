"""Build an in-memory layout rehearsal. This is never a candidate roadmap."""
from hashlib import sha256
from pathlib import Path

HERE=Path(__file__).resolve().parent
PIN='4e9ad2426e7195e03b41267ef7b0924bbb6a03fe6d8efe22915aa13682760e0d'

def synthetic():
    p=(HERE.parent/'roadmap/First-4e9ad242.txt').read_bytes()
    assert sha256(p).hexdigest()==PIN
    rows=[]
    for label,n,m in (('Fixture A',0,34),('Fixture B',13,126),('Fixture C',12,126)):
        rows.append(f'''<div class="pu-line"><b>{label}</b><span class="pu-num">{n} / {m}</span>
        <div class="pu-track" role="progressbar" aria-label="{label}" aria-valuemin="0" aria-valuemax="{m}"
          aria-valuenow="{n}" aria-valuetext="{n} of {m}"><span style="width:{100*n/m:.6f}%"></span></div>
        <p class="pu-desc">Test text for a historical comparison. This sample is for layout checks only.</p></div>''')
    sample='''<div class="pip-update">
      <details id="income-evidence" class="pu-details">
      <summary>Layout rehearsal only · $40,000 historical goal</summary>
      <div class="pu-body">'''+''.join(rows)+'''
      <p class="pu-note">Synthetic labels for an offline test. This is not a published result.</p>
      </div></details></div>'''
    key=b'<div class="readout"'
    assert p.count(key)==1
    return p.replace(key,sample.encode()+key)
