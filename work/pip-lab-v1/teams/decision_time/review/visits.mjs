// Static visits totals only. No records from another study are read.
import {readFileSync,realpathSync,existsSync,writeFileSync} from "node:fs";
import {fileURLToPath} from "node:url";
import {strict as assert} from "node:assert";
import {createHash} from "node:crypto";
const here=new URL("./",import.meta.url);
const sha=b=>createHash("sha256").update(b).digest("hex");
const plan=sha(readFileSync(new URL("VisitPlan.md",here)));
assert.equal(plan,"c76b7cb296977c5f81d7a285e2ae3a22c8204d375956f3b5e7e71ba4c7796a55");
const files={};
function raw(name) {
  const u=new URL("../../../visits/"+name,here);
  assert.equal(realpathSync.native(u),fileURLToPath(u));
  const data=readFileSync(u);
  files[name]=sha(data);
  return data;
}
const design=JSON.parse(raw("Design.json"));
assert.equal(sha(raw("review.py")),design.plan.sources["review.py"]);
const reports=JSON.parse(raw("Totals.json"));
const sum=xs=>xs.reduce((x,y)=>x+y,0);
const records=[];
const mandatory=["RUG_GUARD","MACRO_CHIEF","MIGRATION","LIQUIDITY_WARDEN","SNIPER_EXEC","POSITION_SIZER","EXIT_MANAGER"];
for(let i=0;i<5;i++){
  const name="window-"+i+".json";
  const w=JSON.parse(raw(name)),s=w.summary;
  assert.equal(w.pin,files["Design.json"]);
  assert.equal(files[name],reports.sources[i]["visits/"+name]);
  assert.deepEqual([s.start,s.end],design.plan.intervals[i]);
  const g=s.all,m=s.mandatory_except_holder;
  for(const t of [g,m,s.seven]){
    assert.equal(t.histogram.length,13);
    assert.equal(sum(t.histogram),t.rows);
    assert.equal(t.histogram.slice(11).every(v=>v===0),true);
    assert.ok(t.stored_approvals<=t.actual_pattern&&t.actual_pattern<=t.histogram[10]);
    assert.ok(t.both_veto_yes>=t.actual_pattern&&t.both_veto_yes<=t.rows);
    assert.equal(sum(Object.values(t.negative)),sum(t.histogram.map((n,index)=>(12-index)*n)));
  }
  assert.equal(m.both_veto_yes,m.rows);
  assert.equal(m.rows,g.both_veto_yes);
  assert.ok(mandatory.every(role=>m.negative[role]===0));
  assert.equal(m.actual_pattern,g.actual_pattern);
  assert.equal(m.stored_approvals,g.stored_approvals);
  assert.equal(m.histogram[10],g.histogram[10]);
  assert.equal(s.seven.histogram[10],g.histogram[10]);
  const holder_no=m.histogram[10]-m.actual_pattern;
  assert.ok(holder_no<=m.negative.DEV_WATCHER);
  if (holder_no){
    assert.equal(m.negative.DEV_WATCHER,m.rows);
    assert.equal(m.negative.X_SENTIMENT,m.rows);
    assert.equal(12-10,2);
  }
  records.push({rows:g.rows,both_veto_yes:g.both_veto_yes,exactly_ten:g.histogram[10],eleven:g.histogram[11],
                twelve:g.histogram[12],all_other_required_at_ten:m.histogram[10],
                actual_pattern:g.actual_pattern,stored_approvals:g.stored_approvals,holder_no_at_ten:holder_no});
}
function total(items,published){
  const all=Object.fromEntries(Object.keys(items[0]).map(k=>[k,sum(items.map(v=>v[k]))]));
  for(const k of ["rows","both_veto_yes","actual_pattern","stored_approvals"])
    assert.equal(all[k],published.main[k]);
  return all;
}
const result={plan,checker:sha(readFileSync(new URL("visits.mjs",here))),windows:records,
              early:total(records.slice(0,1),reports.early),later:total(records.slice(1),reports.later),files};
const data=JSON.stringify(result,null,2)+"\n", target=new URL("VisitCounts.json",here);
if(process.argv[2]==="--save"&&!existsSync(target))writeFileSync(target,data,{flag:"wx"});
assert.equal(data,readFileSync(target,"utf8"));
console.log(sha(data),result.later);
