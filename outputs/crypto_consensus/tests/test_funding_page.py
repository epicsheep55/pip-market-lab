"""Offline checks of both estimate profiles. Only synthetic balances."""
import json
import re
import shutil
import subprocess
import unittest
from decimal import Decimal

from core.limits import BALANCE, BUDGET, FLOOR, MIN_ENTRY, MAX_ENTRY, balance_limits
from dashboard.server import ASSETS, WEB


class FundingScreen(unittest.TestCase):
    def test_page_has_no_transfer_or_credential_path(self):
        page = (WEB / "funding.html").read_text(encoding="utf8")
        script = (WEB / "funding.js").read_text(encoding="utf8")
        self.assertEqual(ASSETS["/funding"][0], "funding.html")
        for rel in ("funding.js", "funding.css"):
            self.assertEqual(ASSETS["/" + rel][0], rel)
            self.assertIn("/" + rel, page)
        self.assertNotRegex(page, r"<form|password|name=.?(?:wallet|recipient|address|secret)")
        self.assertNotRegex(script, r"\bfetch\b|\.send\(|XMLHttpRequest|navigator\.|WebSocket|localStorage|sessionStorage|document\.cookie|\.innerHTML")
        self.assertIn("USDT", page)
        self.assertIn("GMGN", page)
        self.assertIn("0.01 SOL", script)
        self.assertIn("$8.50", page)
        self.assertRegex(page, r'<input type="radio" id="balance"[^>]+value="balance_no_pause"[^>]*checked')
        self.assertRegex(page, r'<input type="radio" id="fixed"[^>]+value="fixed"')
        self.assertIn("No account pause", page)
        self.assertIn("separate local confirmation", page)
        self.assertIn("lose the entire balance", page)
        self.assertIn("0.00505 SOL", page)
        self.assertIn("Before each buy, the minimum entry", page)
        self.assertIn("Net balance also checks this at first funding", page)
        self.assertIn("95% after network fees, before account rent", page)
        self.assertIn("adding rent could trigger the 15% stop", page)
        self.assertNotRegex(script, r"indexedDB|sendBeacon|\.open\(|\.postMessage\(")
        self.assertEqual(re.findall(r'<(?:script|img)[^>]+src="([^"]+)"', page),
                         ["/funding.js", "/icon.svg"])
        self.assertEqual(tuple(map(str,(BUDGET,FLOOR,MIN_ENTRY,MAX_ENTRY))),("10.00","8.50","0.50","1.00"))

    @unittest.skipUnless(shutil.which("node"), "Node needed for browser math")
    def test_exact_boundaries_split_cost_and_missing_fields(self):
        page = (WEB / "funding.html").read_text(encoding="utf8")
        fields = dict(re.findall(r'<input id="(\w+)" value="([^"]+)"', page))
        self.assertEqual(len(fields),11)
        script = "const sample=" + json.dumps(fields) + ";\n" + r"""
const {evaluateFunding:f,parseUnits:p}=require('./funding.js');
const a=require('node:assert/strict');
const run=vals=>f({...sample,...vals}), check=(vals,re)=>a.match(run(vals).reasons.join('|'),re);
const s=run({});
a.deepEqual(s.reasons,[]);
a.equal(s.cash,7900000000n);
a.equal(s.gas,19000000n);
a.equal(s.marked,9031170000000000000n);
a.equal(s.spare,250000000000000000n);
a.equal(s.fees,659480000000000000n);
a.equal(s.cushion,531170000000000000n);
a.equal(run({available:'100'}).spare,s.spare);
a.equal(run({available:'9.75'}).spare,0n);
check({available:'9.749999'}, /exceeds your available/);
check({available:'8.60'}, /fees alone/);
check({available:'8.60',test:'0'}, /fees alone/);
check({available:'8.60',debit:'8.60'}, /lower than the market value/);
check({debit:'9.68'}, /lower than the market value/);
check({available:'20',debit:'10.000001'}, /exceeds \$10/);
const premium={cashPrice:'1.003',cash:'7.94',solPrice:'60',debit:'9.20'};
a.ok(run(premium).marked>8500000000000000000n);
a.ok(run(premium).cushion<0n);
check(premium, /below the \$8.50/);
check({...premium,cash:'7.96'}, /exactly at the floor/);
a.deepEqual(run({...premium,cash:'7.960001',debit:'9.21'}).reasons,[]);
check({...premium,solPrice:'75',cash:'7.675001',debit:'9.21'}, /reserving/);
a.equal(run({test:'0'}).cash,8200000000n);
a.equal(run({debit:'10'}).reasons.length,0);
check({debit:'10.000001'}, /exceeds/);
check({cash:'9.60'}, /gross withdrawal/);
check({cash:'7.50'}, /below the \$8.50/);
check({cash:'3.999999'},/remaining USDC/);
check({test:'1.999999'},/test is below/);
check({cashFee:'2.0'},/test is below/);
check({gas:'0.009'}, /SOL send/);
check({gas:'0.01'}, /Less than 0.01/);
a.ok(!/Less than 0.01/.test(run({gas:'0.011'}).reasons.join('|')));
check({cashPrice:'0.9949999'}, /allowed/);
check({cashPrice:'1.0050001'}, /allowed/);
check({solPrice:'100'},/reserving/);
for(const raw of ['-1','1e2','12.1234567','1,00','1.2.3','0x10','Infinity','',null,{},'NaN','10\u0000'])a.equal(p(raw,6),null);
for(const k of Object.keys(sample)){let j=run({[k]:''});a.deepEqual(j.invalid,[k]);a.equal(j.marked,undefined);}
"""
        rc = subprocess.run([shutil.which("node"), "-"], cwd=WEB, input=script,
                            capture_output=True, encoding="utf8", timeout=15)
        self.assertEqual(rc.returncode,0,rc.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node needed for calculator math")
    def test_net_principal_range_fee_reserve_and_spending_limits(self):
        script = r"""
const {evaluateFunding:f,BALANCE,FIXED}=require('./funding.js');
const a=require('node:assert/strict'), U=10n**18n, C=U/100n;
const raw={available:'8.60',debit:'8.60',cash:'7.40',test:'2',gas:'.024',solPrice:'50',
  cashPrice:'1',cashFee:'.25',gasFee:'.002',cashMin:'2',gasMin:'.01'};
const run=(values={},mode=BALANCE)=>f({...raw,...values},mode);
const denied=(values,re,mode)=>a.match(run(values,mode).reasons.join('|'),re);
const t=run();
a.equal(BALANCE,'balance_no_pause');
a.equal(t.mode,BALANCE);
a.deepEqual(t.reasons,[]);
a.equal(t.marked,8n*U);
a.equal(t.minimum,40n*C);
a.equal(t.ceiling,80n*C);
a.equal(t.cushion,null);
a.equal(t.numberOfSends,2n);
a.equal(t.fees,60n*C);
a.equal(t.spare,0n);
a.equal(t.reserve,2525n*C/100n);
a.equal(t.rawFloor,400000n);
a.equal(t.rawCeiling,547500n);
a.equal(t.upperBound,t.marked);
denied({},/below the \$8.50/,FIXED);
a.equal(run({},FIXED).minimum,50n*C);
a.equal(run({},FIXED).cushion,-50n*C);
a.deepEqual(f(raw),run({},FIXED));
denied({},/supported sizing/,'unknown');

const minus=run({cash:'7.399999'});
a.equal(minus.minimum,40n*C);
a.equal(minus.ceiling,79n*C);
const plus=run({cash:'7.400001',debit:'8.600001',available:'9'});
a.equal(plus.minimum,41n*C);
a.equal(plus.ceiling,80n*C);
const premium=run({cashPrice:'1.005',debit:'8.64',available:'9'});
a.deepEqual(premium.reasons,[]);
a.equal(premium.minimum,41n*C); // Principal uses marked and not rounded cash.
a.equal(premium.rawFloor,410000n);
a.equal(premium.rawCeiling,544776n);
const discount=run({cashPrice:'.995'});
a.deepEqual(discount.reasons,[]);
a.equal(discount.minimum,40n*C);
a.equal(discount.maximum,79n*C);
a.equal(discount.rawFloor,402011n);
a.equal(discount.rawCeiling,537500n);

const edge={gas:'.012',cash:'7.708',solPrice:'79.20',debit:'8.70',available:'9'};
a.deepEqual(run(edge).reasons,[]);
a.equal(run(edge).rawCeiling,400040n);
const above={...edge,cash:'7.7079',solPrice:'79.21'};
a.equal(run(above).marked,8n*U);
a.equal(run(above).rawCeiling,399989n);
denied(above,/reserving.*\$0.40/);
const smallCash={gas:'.154',cash:'.649999',cashMin:'.1',test:'0',debit:'8.50'};
denied(smallCash,/USDC available/);
denied({...smallCash,cash:'.65',cashPrice:'.995'},/USDC available/);
denied({gas:'.011999999'},/0.01 SOL/);
denied({cashPrice:'1.00500001'},/allowed/);
denied({cashPrice:'.99499999'},/allowed/);
denied({solPrice:'.0099'},/supported USD range/);
const tiny={cash:'.01',cashMin:'.005',gas:'.01',solPrice:'.01',test:'0',gasFee:'0',cashFee:'0',debit:'.011'};
denied(tiny,/too small/);
const nominalOver={gas:'.01',cash:'9.52',test:'0',cashFee:'0',gasFee:'0',
  debit:'9.99',available:'10',cashPrice:'.995'};
a.ok(run(nominalOver).marked<10n*U && run(nominalOver).nominal>10n*U);
denied(nominalOver,/wallet would exceed/);

for(const mode of [FIXED,BALANCE]){
  const over=run({available:'8.10',debit:'8.70'},mode);
  a.equal(over.overspent,true);
  a.equal(over.extra,10n*C);
  a.equal(over.upperBound,740n*C);
  a.equal(over.spare,-60n*C);
  const gross=run({available:'8.10',debit:'8.10'},mode);
  a.equal(gross.overspent,true);
  a.equal(gross.upperBound,750n*C);
  a.match(gross.reasons.join('|'),/lower than the market value/);
  a.equal(run({available:'.10'},mode).upperBound,0n);
  const cap=run({available:'20',debit:'10.01'},mode);
  a.equal(cap.available,10n*U);
  a.equal(cap.overspent,true);
  a.match(cap.reasons.join('|'),/exceeds \$10/);
}
"""
        rc = subprocess.run([shutil.which("node"), "-"], cwd=WEB, input=script,
                            capture_output=True, encoding="utf8", timeout=15)
        self.assertEqual(rc.returncode,0,rc.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node needed for offline limit comparison")
    def test_estimated_ranges_match_private_policy_across_cent_boundaries(self):
        script = r"""
const {evaluateFunding,BALANCE}=require('./funding.js');
const cents=10n**16n, ranges=[];
for (let i=100000; i<=10000000; i+=10000) {
  for (const j of [i-1,i,i+1]) {
    if (j<100000 || j>10000000) continue;
    const raw={available:'10',debit:(j/1e6).toFixed(6),cash:((j-10000)/1e6).toFixed(6),
      test:'0',gas:'.01',solPrice:'1',cashPrice:'1',cashFee:'0',gasFee:'0',cashMin:'.01',gasMin:'.01'};
    const r=evaluateFunding(raw,BALANCE);
    ranges.push([raw.debit,Number(r.minimum/cents),Number(r.ceiling/cents)]);
  }
}
process.stdout.write(JSON.stringify([BALANCE,ranges]));
"""
        rc = subprocess.run([shutil.which("node"), "-"], cwd=WEB, input=script,
                            capture_output=True, encoding="utf8", timeout=15)
        self.assertEqual(rc.returncode, 0, rc.stderr)
        mode, ranges = json.loads(rc.stdout)
        self.assertEqual(mode, BALANCE)
        self.assertEqual(len(ranges), 2971)
        for principal, lower, upper in ranges:
            policy = balance_limits(Decimal(principal))
            self.assertEqual((lower, upper), (policy.min_entry * 100, policy.max_entry * 100), principal)

    @unittest.skipUnless(shutil.which("node"), "Node needed for offline event handlers")
    def test_estimator_only_switch_and_unaffordable_transfer_labels(self):
        page = (WEB / "funding.html").read_text(encoding="utf8")
        fields = dict(re.findall(r'<input id="(\w+)" value="([^"]+)"', page))
        ids = re.findall(r'\bid="([\w-]+)"', page)
        self.assertEqual(len(ids),len(set(ids)))
        script = "const fields="+json.dumps(fields)+",ids="+json.dumps(ids)+";\n"+r"""
const a=require('node:assert/strict');
const el=Object.fromEntries(ids.map(id=>[id,{
  value:fields[id],defaultValue:fields[id],checked:id==='balance',style:{},
  setAttribute(){},classList:{toggle(){}},replaceChildren(...rows){this.rows=rows;},
  addEventListener(ev,fn){this[ev]=fn;}
}]));
global.document={getElementById:id=>el[id],createElement:()=>({})};
require('./funding.js');
a.equal(el.minimum.textContent,'$0.46');
a.equal(el.order.textContent,'$0.90');
a.equal(el.cushion.textContent,'No account pause');
a.equal(el.floorMarker.hidden,true);
const details=()=>el.reasons.rows.map(row=>row.textContent).join(' ');
a.match(details(),/approved by the agents.*current rent for two token accounts.*0\.00005 SOL.*same cap/);
a.match(details(),/rejects every trade/);
el.balance.checked=false;
el.fixed.change();
a.equal(el.minimum.textContent,'$0.50');
a.equal(el.cushion.textContent,'$0.53');
a.equal(el.floorMarker.hidden,false);
a.match(details(),/full reserve/);
a.doesNotMatch(details(),/current rent/);
el.available.value='8';
el.available.input();
a.equal(el.resultTitle.textContent,'At most after costs');
a.equal(el.equity.textContent,'$7.28');
a.equal(el.netGas.textContent,'—');
a.equal(el.netCash.textContent,'—');
a.equal(el.minimum.textContent,'—');
a.equal(el.order.textContent,'—');
a.match(el.range.textContent,/Over budget/);
a.match(el.reasons.rows[0].textContent,/upper bound/);
el.reset.click();
a.equal(el.equity.textContent,'$9.03');
a.equal(el.resultTitle.textContent,'Estimated receipt');
a.equal(el.cushion.textContent,'No account pause');
el.cash.value='';
el.cash.input();
a.equal(el.equity.textContent,'—');
a.equal(el.order.textContent,'—');
a.equal(el.limit.textContent,'—');
"""
        rc = subprocess.run([shutil.which("node"), "-"], cwd=WEB, input=script,
                            capture_output=True, encoding="utf8", timeout=15)
        self.assertEqual(rc.returncode,0,rc.stderr)
