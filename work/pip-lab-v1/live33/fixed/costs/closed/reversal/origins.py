"""Static checks of the sealed generator only. No execution or imports from it."""

from hashlib import sha256
from pathlib import Path


def tests() -> dict:
    path = Path(__file__).resolve().parents[3] / "operator" / "study" / "release.py"
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != "4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897":
        raise ValueError("Unknown generator version")
    lines = raw.decode("utf-8-sig").splitlines()

    def block(first, last):
        return " ".join(s.strip() for s in lines[first-1:last])

    # The initial selection gets a provisional label before enrollment.
    initial = block(717, 718)
    assert "selected=True,started=False,preflight=None" in initial
    assert "amount=amount(make_plan(c,REFERENCE)),attempt=None" in initial
    assert "for i,slot in enumerate(first):" in block(751, 753)
    assert "plan=make_plan(token,REFERENCE) start[slot]['amount']=amount(plan)" in block(757, 758)
    assert "item=Attempt(self.client,f,slot,token,plan," in block(764, 765)
    assert "self.raw=amount(plan)" in block(475, 477)
    assert "500000<=self.raw<=1_000_000 or self.raw%10000" in block(513, 513)
    assert "else status=='assigned'" in block(777, 777)
    assert "target_8=amount(make_plan(token,EIGHT))" in block(804, 804)

    # Different phases and keys. A tape lookup cannot be a reverse request.
    assert "scope.phase=='observations'" in block(169, 169)
    assert "'/trades'" in block(169, 169) and "return 'sales'" in block(170, 170)
    assert "kind in ('entry','sale')" in block(308, 308)
    assert "if self.issued==0 else (self.c.mint,USDC,'sale')" in block(544, 544)
    assert "if req.url.host==JUP:" in block(333, 333)
    assert "self.active.start(kind,t)" in block(337, 338)
    assert "self.requests.append(" in block(343, 343)
    assert "self.counters[kind]+=1" in block(344, 344)
    assert "dispatches=item.issued" in block(798, 798)
    return dict(provisional_reference=True, assigned_reference=True, target8_label_only=True,
                public_tape_key="sales", reverse_request_key="sale")
