// Independent reader of fixed public aggregates. No scanner or producer imports.
import {readFileSync, realpathSync, existsSync, writeFileSync} from "node:fs";
import {fileURLToPath} from "node:url";
import {createHash} from "node:crypto";
import {strict as assert} from "node:assert";

const here = new URL("./", import.meta.url);
const sha = b => createHash("sha256").update(b).digest("hex");
const plan = sha(readFileSync(new URL("Plan.md",here)));
assert.equal(plan,"16b496d5a03789d9caabc51504180df559c6ee63568aed2c808f28a473e5a84e");
const files = {};
function file(name) {
  const url = new URL("../../../"+name,here);
  assert.equal(fileURLToPath(url), realpathSync.native(url));
  const data=readFileSync(url);
  files[name]=sha(data);
  return data;
}
function keys(d,names) {
  assert.deepEqual(Object.keys(d).sort(), names.split(" ").sort());
}
function unpack(name,indent) {
  const data=file(name).toString("utf8");
  const d=JSON.parse(data);
  assert.equal(JSON.stringify(d,null,indent)+"\n",data);
  return d;
}
function sum(entries) {
  assert.ok(entries.every(x=>Number.isSafeInteger(x)&&x>=0));
  return entries.reduce((a,b)=>a+b,0);
}
function aggregate(rows,k="") {
  if (rows.every(r=>typeof r==="number")) return k==="largest"?Math.max(...rows):sum(rows);
  assert.ok(rows.every(r=>r&&Object.getPrototypeOf(r)===Object.prototype));
  return Object.fromEntries(Array.from(new Set(rows.flatMap(r=>Object.keys(r))), key=>
      [key,aggregate(rows.filter(r=>Object.hasOwn(r,key)).map(r=>r[key]),key)]));
}
function inspect(r) {
  keys(r,"audit entries retained approvals pools quarter later");
  const n = r.approvals, p = r.pools;
  assert.ok(p<=n && n<=r.entries && r.entries<=r.retained);
  assert.equal(Boolean(p),Boolean(n));
  for(const h of [r.quarter,r.later]){
    keys(h,"all distinct endpoints first largest repeat");
    assert.deepEqual(h.all,aggregate([h.first,h.repeat]));
    for(const [m,count] of [["first",p],["repeat",n-p],["all",n]]){
      const g=h[m];
      keys(g,"both chart chart_time decimals match none quantity sale_time target");
      for (const k of ["chart","chart_time","sale_time","quantity","match","decimals"]) {
        assert.equal(sum(Object.values(g[k])), count);
      }
      for (const k of ["none","target","both"]) {
        keys(g[k],"cash eligible exact gain input lots matched_lots");
        for (const counts of Object.values(g[k])) assert.equal(sum(Object.values(counts)),count);
      }
    }
  }
  // These aggregate schemas carry no record-level approval or timing information.
  return {entry_reviews:r.entries, approvals:n, first_per_pool_period:p, repeated:n-p,
          verifiable_tenth_receipt:0,unverifiable_tenth_receipt:n};
}
const reader = file("visits/review.py").toString("utf8");
assert.ok(reader.includes("set(x)=={'agent','vote','reason','confidence'}"));
assert.ok(reader.includes("v['yes']>=10 and not v['vetoes']"));
const design=file("approval_path/Design.json");
for(const [n,digest] of Object.entries(JSON.parse(design).design.files)){
  assert.ok(["Plan.md","path.py","run.py","test.py"].includes(n));
  assert.equal(sha(file("approval_path/"+n)),digest);
}
const blocks = Array.from({length:5},(_,i)=>{
  const d=unpack("approval_path/Block-"+i+".json",0);
  keys(d,"end index pin result start through");
  assert.equal(d.index,i);
  assert.equal(d.pin,sha(design));
  assert.equal(d.start,1798417800+10800*i);
  assert.equal(d.end,d.start+10800);
  assert.equal(d.through,d.end+3600);
  return d.result;
});
const summary=unpack("approval_path/Summary-3.json",0);
assert.deepEqual(summary,{count:3,missing:[],parts:[1,2,3].map(i=>files["approval_path/Block-"+i+".json"]),
                          pin:sha(design),total:aggregate(blocks.slice(1,4))});
const tool=sha(file("joint_proof/verify.py"));
const pin=x=>assert.match(x,/^[0-9a-f]{64}$/);
let prior=[],totalRefs=0;
for(let i=1;i<=9;i++) {
  const d=unpack("joint_proof/Matched-"+i+".json",2);
  keys(d,"checks counts_checked designs inputs summaries tool");
  for(const k of ["checks","designs"]) {
    keys(d[k],"edge aligned");
    Object.values(d[k]).forEach(pin);
  }
  assert.equal(d.tool,tool);
  assert.equal(d.counts_checked,i);
  assert.equal(d.inputs.length,i);
  assert.equal(d.summaries.length,i===5?2:0);
  d.summaries.forEach(pin);
  for(const pair of d.inputs){assert.equal(pair.length,2);pair.forEach(pin)}
  assert.deepEqual(d.inputs.slice(0,-1),prior);
  totalRefs+=d.inputs.length;
  prior=d.inputs;
}
assert.equal(new Set(prior.map(p=>p.join("-"))).size,prior.length);
const results={
  plan, source:sha(readFileSync(new URL("count.mjs",here))),
  blocks:blocks.map(inspect), prospective_1_to_3:inspect(summary.total),
  prospective_1_to_4:inspect(aggregate(blocks.slice(1))),
  joint:{references:totalRefs, distinct_block_pairs:prior.length, approval_count:null},
  files
};
const data=JSON.stringify(results,null,2)+"\n";
const target=new URL("Coverage.json",here);
if(process.argv[2]==="--save"&&!existsSync(target)) writeFileSync(target,data,{flag:"wx"});
assert.equal(readFileSync(target,"utf8"),data);
console.log(sha(data),results.prospective_1_to_4,results.joint);
