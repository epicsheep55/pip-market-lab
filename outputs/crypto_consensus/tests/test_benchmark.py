"""Benchmark is a passive comparison. No account, signing, order or Internet access."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from decimal import Decimal

from dashboard.server import ASSETS, WEB, _status
from live.book import _exit_units, _signal, TP1, TP2


def node(source):
    result = subprocess.run(["node", "-"], cwd=WEB, encoding="utf8", capture_output=True,
                            timeout=12, input=source)
    if result.returncode:
        raise AssertionError(result.stderr)


class Comparison(unittest.TestCase):
    def test_comparison_cannot_issue_orders_or_save_settings(self):
        page = (WEB / "benchmark.html").read_text("utf8")
        js = (WEB / "benchmark.js").read_text("utf8")
        self.assertEqual(ASSETS["/benchmark"][0], "benchmark.html")
        self.assertEqual(re.findall(r"<input [^>]*?type=\"(\w+)\"", page), ["range"])
        self.assertNotIn("<form", page)
        self.assertEqual(re.findall(r"fetch\('([^']+)'", js), ["/api/status", "/api/observations"])
        self.assertNotRegex(js, r"method:|\.send\(|XMLHttpRequest|navigator\.|WebSocket|localStorage|sessionStorage|document\.cookie|\.innerHTML|indexedDB|sendBeacon|\.open\(|\.postMessage\(")
        for key in set(re.findall(r"(?:text\(|\$\()'([A-Za-z]+)'", js)):
            self.assertIn(f'id="{key}"', page)
        for term in ("Comparison only", "unverified", "40,000×", "105", "You can lose the entire balance"):
            self.assertIn(term, page)

    @staticmethod
    def prices():
        first = dict(seconds=60, price=1.5, change_pct=-25)
        last = dict(seconds=3600, price=2.5, change_pct=25)
        row = dict(symbol="TEST", mint="A" * 43, at=95000, price=2, yes=8, market_yes=7,
                   first=first, last=last, samples=2)
        missing = dict(row, mint="B" * 43, at=99999, first=None, last=None, samples=0)
        return dict(as_of=100000, reviews=4, qualified=2, followed=1, truncated=False,
                    rows=[missing, row])

    @unittest.skipUnless(shutil.which("node"), "Node needed for browser math")
    def test_observations_use_actual_prices_and_validate_counts(self):
        node("const valid=" + json.dumps(self.prices()) + ";\n" + r"""
const {readObservations:view,quoteChange:label}=require('./benchmark.js'),a=require('node:assert/strict');
const read=v=>view(v,100000);
a.deepEqual(read(valid),valid);
a.equal(label(-25),'-25%');a.equal(label(25),'+25%');a.equal(label(0),'0%');
a.equal(label(-.0000001),'Down <0.0001%');a.equal(label(.0000001),'Up <0.0001%');
a.equal(label(-99.999999),'Down >99.9999%');
const single=structuredClone(valid);
single.rows[1].samples=1;single.rows[1].last=single.rows[1].first;
a.deepEqual(read(single),single);
single.rows[1].first.change_pct+=.00001;
a.equal(read(single).rows[1].first.change_pct,-25);
const many={...valid,reviews:12,qualified:9,followed:2,truncated:true,rows:[...valid.rows]};
for(const ch of 'CDEFGH')many.rows.push({...valid.rows[0],mint:ch.repeat(43),at:95000});
a.deepEqual(read(many),many);
a.equal(read({...many,reviews:11}),null);
a.equal(read({...many,followed:3}),null);
""")

    @unittest.skipUnless(shutil.which("node"), "Node needed for browser math")
    def test_observations_reject_stale_or_inconsistent_records(self):
        node("const valid=" + json.dumps(self.prices()) + ";\n" + r"""
const {readObservations:read}=require('./benchmark.js'),a=require('node:assert/strict');
for(const now of [100121,99994,NaN])a.equal(read(valid,now),null);
for(const bad of [null, {}, {...valid,qualified:1}, {...valid,followed:0}, {...valid,followed:true},
                   {...valid,rows:null}, {...valid,reviews:3}, {...valid,truncated:1}])
  a.equal(read(bad,100000),null);
for(const change of [
  (r,v)=>v.rows.reverse(),(r,v)=>v.rows[0].first=r.first,r=>r.at=13599,r=>r.at=100001,
  r=>r.symbol='<b>',r=>r.mint='invalid',r=>r.mint='B'.repeat(43),r=>r.market_yes=6,
  r=>r.market_yes=10,r=>r.yes=11,r=>r.yes=6,r=>r.price=0,r=>r.price=Infinity,
  r=>r.first.price='1.5',r=>r.first.seconds=59.99,r=>r.last.seconds=3600.1,
  r=>r.first.change_pct=-24.9998,r=>r.last.change_pct=NaN,r=>r.first=null,
  r=>r.samples=1,r=>r.samples=-1,r=>r.samples=0,r=>r.last.seconds=r.first.seconds,
  r=>r.at=96500,r=>r.first.seconds=NaN,r=>r.last.price=2.4,r=>r.last.price=0]){
  const v=structuredClone(valid);change(v.rows[1],v);a.equal(read(v,100000),null,String(change));
}
""")

    @unittest.skipUnless(shutil.which("node"), "Node needed for the offline view")
    def test_observation_rendering_and_independent_refresh_without_browser_or_network(self):
        node("const valid=" + json.dumps(self.prices()) + ";\n" + r"""
const a=require('node:assert/strict'),timers=new Map(),calls=[];
class Element {
  constructor(){this.children=[];this.textContent='';this.value=105;this.classList={toggle(){}};}
  appendChild(el){this.children.push(el);}
  replaceChildren(){this.children=[];}
  setAttribute(){}
  addEventListener(){}
  words(){return [this.textContent,...this.children.map(e=>e.words())].join(' ');}
}
const page=require('node:fs').readFileSync('benchmark.html','utf8');
const ids=Object.fromEntries([...page.matchAll(/id="(\w+)"/g)].map(m=>[m[1],new Element()]));
global.document={createElement:()=>new Element(),getElementById:id=>ids[id]};
global.setTimeout=(fn,ms)=>timers.set(ms,fn);
let now=100000,data={...valid,truncated:true};
Date.now=()=>now*1000;
global.fetch=async path=>{
  calls.push(path);return {ok:true,json:async()=>path==='/api/status'?null:data};
};
require('./benchmark.js');
setImmediate(async()=>{
  a.deepEqual(calls,['/api/status','/api/observations']);
  a.equal(ids.obsRows.children.length,2);a.equal(ids.obsFollowed.textContent,'1');
  a.equal(ids.obsLimit.hidden,false);a.equal(ids.obsEmpty.hidden,true);
  a.match(ids.obsTime.textContent,/No recent scan/);
  for(const label of ['No later quote yet','7/9 market','8/12 total','First · 1 min','Last · 60 min','-25%','+25%'])
    a.ok(ids.obsRows.words().includes(label),label);
  now+=121;await timers.get(5000)();
  a.equal(calls.length,3);a.equal(calls[2],'/api/status');
  a.equal(ids.obsRows.children.length,0);a.match(ids.obsTime.textContent,/stale/);
  data={...valid,as_of:now,rows:[],qualified:0,followed:0};
  await timers.get(60000)();
  a.equal(ids.obsLimit.hidden,true);a.equal(ids.obsEmpty.hidden,false);
  a.match(ids.obsEmpty.textContent,/No recorded tokens/);
  data=structuredClone(valid);data.as_of=now;data.rows[0].at=96000;
  await timers.get(60000)();a.ok(ids.obsRows.words().includes('No quote in the 1–60 min window'));
  global.fetch=async()=>{throw Error('offline')};await timers.get(60000)();
  a.equal(ids.obsRows.children.length,0);a.equal(ids.obsReviews.textContent,'—');
  a.match(ids.obsTime.textContent,/unavailable/);
});
""")

    def test_exit_plan_matches_wallet_rules(self):
        page = (WEB / "benchmark.html").read_text("utf8")
        lot = dict(basis="100", original=100, raw=100, high="100", decimals=2, tier=0)
        for price, tier, high, outcome in (
                ("85", 0, 100, "HARD_STOP"), ("85.001", 0, 100, None),
                ("119.999", 0, 120, None), ("120", 0, 120, TP1),
                ("139.999", 1, 140, None), ("140", 1, 140, TP2),
                ("126", 2, 140, "TRAILING_STOP"), ("126.001", 2, 140, None)):
            test_lot = lot | dict(price=price, tier=tier, high=str(high), raw=100 // (2**tier))
            self.assertEqual(_signal(test_lot), outcome)
            if outcome:
                self.assertEqual(_exit_units(test_lot, outcome),
                                 test_lot["raw"] // 2 if outcome in (TP1, TP2) else test_lot["raw"])
        for price in (85, 100, 120, 140):
            self.assertIn(f"<b>{price}</b>", page)
        for price in (120, 140):
            self.assertIn(f"+{Decimal(price - 100) / 15:.2f}R", page)

    @unittest.skipUnless(shutil.which("node"), "Node needed for browser math")
    def test_illustration_compounds_to_the_requested_multiple(self):
        node(r"""
const {comparison:c}=require('./benchmark.js');
const a=require('node:assert/strict');
for(let i=20;i<=1000;i++){
  const {account,ticket,dollarsPerStartDollar}=c(i);
  a.ok(Math.abs((1+account/100)**i-40000)<1e-7);
  a.ok(Math.abs(ticket-10*account)<1e-9);
  a.ok(Math.abs(8+dollarsPerStartDollar*8*i-320000)<1e-6);
}
a.equal(c(105).account.toFixed(2),'10.62');
a.equal(c(105).ticket.toFixed(2),'106.19');
a.equal((c(105).dollarsPerStartDollar*8).toFixed(2),'3047.54');
for(const v of ['105',0,19,1001,null,undefined,NaN,Infinity,100.5])a.equal(c(v),null);
""")

    @staticmethod
    def fixture(funded):
        p = dict(wallet="", mode="live", execution="real", budget=10, authorized=False,
                 armed=False, connected=False, protective_stops_active=False, halt_until=0,
                 halt_policy="freeze_all", risk_mode="fixed", positions=[], stale=[], history=[])
        if funded:
            p.update(wallet="fixture-wallet", funded=True, risk_mode="balance_no_pause",
                     halt_policy="no_pause", authorized=True, armed=True, connected=True,
                     capital=8, capital_exact="8", equity=9, realized=.5, unrealized=1.5,
                     external_debits_usd=1, trading_pnl=2, pending=False, as_of=500,
                     positions=[dict(stale=False, symbol="TEST", cost=.4, tier=1)],
                     history=[dict(action="BUY", signature="test-buy", pnl=0),
                              dict(action="TAKE_PROFIT_1", signature="test-sale", pnl=.5)])
        status = _status(dict(paper=False, mode="live", phase="watching", at=500, interval=60,
                              run_id="test", pid=3, portfolio=p, totals=dict(scans=7, vetoes=3, approved=0)))
        return dict(status=status,
                    supervisor=dict(state="running", at=500, pid=2, guardian_pid=1,
                                    worker_pid=3, run_id="test"),
                    guardian=dict(state="running", at=500, linked=True, pid=1, supervisor_pid=2))

    @unittest.skipUnless(shutil.which("node"), "Node needed for browser math")
    def test_watch_session_no_balance_and_realized_only_after_settlement(self):
        node("const watch=" + json.dumps(self.fixture(False)) +
             ",live=" + json.dumps(self.fixture(True)) + ";\n" + r"""
const {readBenchmark:r}=require('./benchmark.js'),a=require('node:assert/strict');
const w=r(watch,502);
a.equal(w.mode,'Watch only · Swaps off');a.equal(w.reviews,7);a.equal(w.vetoes,3);
a.equal(w.approvals,0);a.equal(w.multiple,undefined);a.equal(w.capital,undefined);
const v=r(live,502);
a.equal(v.mode,'Automatic swaps authorized');a.equal(v.multiple,1.0625);a.equal(v.ceiling,.8);
a.equal(v.fills,2);a.equal(v.unrealized,1.5);a.equal(v.equity,9);a.equal(v.realized,.5);
a.equal(v.plans[0].symbol,'TEST');a.equal(v.plans[0].trailing,true);a.equal(v.plans[0].risk,.06);
const p=live.status.portfolio;
p.equity-=1; p.external_debits_usd+=1;
a.equal(r(live,502).multiple,1.0625);
p.realized=-.01;p.unrealized=0;p.trading_pnl=-.01;p.equity=5.99;p.history=[];p.positions=[];
a.equal(r(live,502).multiple,.99875);
p.realized=0;p.trading_pnl=0;p.equity=6;
a.equal(r(live,502).multiple,1);
p.realized=.05;p.trading_pnl=.05;p.equity=6.05;
a.equal(r(live,502).multiple,undefined);
""")

    @unittest.skipUnless(shutil.which("node"), "Node needed for browser math")
    def test_stale_pending_and_inconsistent_records_never_show_returns(self):
        node("const live=" + json.dumps(self.fixture(True)) + ";\n" + r"""
const {readBenchmark:r}=require('./benchmark.js'),a=require('node:assert/strict');
for(const v of [null,{}, {status:{}}, [], live])a.equal(r(v,531).multiple,undefined);
for(const change of [
  s=>s.paper=true, s=>s.phase='ended',s=>s.at=100,s=>s.at=510,s=>s.run_id='wrong',
  s=>s.pid=1,s=>s.interval='60',s=>s.limits.floor=8.5,s=>s.portfolio=null]){
  const v=structuredClone(live);change(v.status);a.equal(r(v,502).multiple,undefined);
}
for(const change of [
  v=>v.guardian.linked=false,v=>v.guardian.at=471,v=>v.supervisor.at=471,
  v=>v.supervisor.guardian_pid=5,v=>v.supervisor.worker_pid=4,v=>v.supervisor.state='restarting']){
  const v=structuredClone(live);change(v);a.equal(r(v,502).multiple,undefined);
}
for(const bad of [
  {capital:0},{budget:500},{capital:11},{prior_budget:true},{risk_unverified:true},{risk_mode:'fixed'},
  {armed:true,authorized:false},{connected:false},{as_of:470},{pending:true},{pending:null},
  {history:[]},{history:Array(2).fill(live.status.portfolio.history[1])},
  {positions:[{}]},{positions:[{stale:true}]},{stale:['coin']},{halt_until:1000},
  {protective_stops_active:true},{equity:3},{trading_pnl:3},{realized:3},{unrealized:null},
  {external_debits_usd:-1},{external_debits_usd:1.01},{wallet:''},{halt_policy:'protective_stops'}]){
  const v=structuredClone(live);Object.assign(v.status.portfolio,bad);
  a.equal(r(v,502).multiple,undefined,JSON.stringify(bad));
}
const s=live.status, p=s.portfolio;
s.limits={budget:10,floor:8.5,min_entry:.5,max_entry:1};
Object.assign(p,{risk_mode:'fixed',capital:9,equity:10,halt_policy:'freeze_all'});
a.equal(r(live,502).multiple,1+.5/9);
Object.assign(p,{armed:false,halt_until:3000,halt_policy:'protective_stops',protective_stops_active:true});
a.equal(r(live,502).mode,'Protective stops only');
""")

    @unittest.skipUnless(shutil.which("node"), "Node needed for browser math")
    def test_recalculate_exit_levels_from_remaining_cost_after_each_sale(self):
        node(r"""
const {positionPlan:f}=require('./benchmark.js'),a=require('node:assert/strict');
const position={symbol:'DEMO',cost:100,tier:0,stale:false};
a.deepEqual(f(position),{symbol:'DEMO',cost:100,risk:15,stop:85,target:120,trailing:false});
a.deepEqual(f({...position,cost:50,tier:1}),{symbol:'DEMO',cost:50,risk:7.5,stop:42.5,target:70,trailing:true});
a.deepEqual(f({...position,cost:25,tier:2}),{symbol:'DEMO',cost:25,risk:3.75,stop:21.25,target:null,trailing:true});
for(const change of [{cost:0},{cost:NaN},{cost:'USD'},{symbol:''},{tier:3},{stale:true},{tier:null}])
  a.equal(f({...position,...change}),null);
""")
