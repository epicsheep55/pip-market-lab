// Reads only the frozen 56 public research files. No study or application code is executed.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const {createHash} = require("node:crypto");
const {ok, deepStrictEqual:eq} = require("node:assert/strict");
const ROOT = path.resolve(__dirname,"../..");
const PIN = "8ca68c0f55e6abbcc342400a44d8eee1de0b808110681bf5686f1d390e181664";
const digest = buf => createHash("sha256").update(buf).digest("hex");
function read(file) {
    const p = path.resolve(ROOT,file);
    ok(p.startsWith(ROOT+path.sep) && fs.realpathSync.native(p)===p);
    const stat = fs.statSync(p);
    ok(stat.isFile() && stat.size<=2_000_000);
    return fs.readFileSync(p);
}
const manifest = read("teams/decision_time/Inputs.json");
eq(digest(manifest),PIN);
const pins = JSON.parse(manifest);
eq(Object.keys(pins).length,56);
const docs = new Map(), fields = new Set();
function inspect(x) {
    if (!x || typeof x!=="object") return;
    for (const [key,value] of Object.entries(x)) {
        if (!Array.isArray(x)) fields.add(key);
        inspect(value);
    }
}
for(const [file,hash] of Object.entries(pins)) {
    const data=read(file);
    eq(digest(data),hash);
    const obj=file.endsWith(".json")?JSON.parse(data):data.toString("utf8");
    docs.set(file,obj);
    if (/^(visits\/window-|edge\/block-|aligned\/block-|approval_path\/(Block-|Summary-)|joint_proof\/Matched-)/.test(file)) inspect(obj);
}
const doc = file => docs.get(file);
const total = arr => arr.reduce((x,y)=>x+y,0);
const count = n => { ok(Number.isSafeInteger(n) && n>=0); return n; };
const reduce = (arr, key="") => {
    if (arr.every(Number.isSafeInteger))
        return key==="largest"?Math.max(...arr.map(count)):total(arr.map(count));
    ok(arr.every(x=>x && typeof x==="object" && !Array.isArray(x)));
    const names = new Set(arr.flatMap(x=>Object.keys(x)));
    return Object.fromEntries([...names].map(k=>[k,reduce(arr.filter(x=>Object.hasOwn(x,k)).map(x=>x[k]),k)]));
};
const roles = ["WHALE_TRACKER","DEV_WATCHER","RUG_GUARD","X_SENTIMENT","VOLUME_ANALYST",
    "LIQUIDITY_WARDEN","TG_SCANNER","MIGRATION","POSITION_SIZER","SNIPER_EXEC","EXIT_MANAGER","MACRO_CHIEF"];
const required = ["RUG_GUARD","MACRO_CHIEF","MIGRATION","LIQUIDITY_WARDEN","SNIPER_EXEC",
    "POSITION_SIZER","EXIT_MANAGER","DEV_WATCHER"];
const src=doc("visits/review.py");
for(const [tag,expected] of [["NAMES",roles],["VETOES",required.slice(0,2)],["MINIMUM",required]]) {
    const line=src.split(/\r?\n/).find(s=>s.startsWith(tag+"="));
    eq([...line.matchAll(/'([A-Z_]+)'/g)].map(x=>x[1]).sort(),expected.slice().sort());
}
for(const part of ["set(x)=={'agent','vote','reason','confidence'}","len(votes)==12",
    "yes={x['agent']for x in votes if x['vote']=='YES'}","MINIMUM-{'DEV_WATCHER'}<=v['yes']",
    "actual_pattern=MINIMUM<=actual and len(actual)>=10","v['yes']>=10 and not v['vetoes']"])
    ok(src.includes(part));
const missing = ["ballots","votes","vote_arrivals","received","received_at","decision_cutoff",
    "receiver_seq","tenth_yes_at","arrival_order"];
ok(missing.every(k=>!fields.has(k)));
// The evidence here contains no per-decision joined sequence. Neither votes nor prices supply that clock.
const timing = n => ({outcome:n?"unverifiable":"no_qualifying_rows", qualifying:n,
    linked_arrival_sets:0, on_time:null, late:null});

function visitStudy() {
    const spec=doc("visits/Design.json").plan, all=doc("visits/Totals.json");
    eq(spec.sources["review.py"],pins["visits/review.py"]);
    const windows=[];
    for(let i=0;i<5;i++) {
        const name="visits/window-"+i+".json", w=doc(name);
        eq(w.pin,pins["visits/Design.json"]);
        eq(all.sources[i][name],pins[name]);
        const {start,end,all:v,mandatory_except_holder:h}=w.summary;
        eq([start,end],spec.intervals[i]);
        if(i) eq(start,spec.intervals[i-1][1]);
        for(const g of [v,h]){
            eq(g.histogram.length,13);
            eq(total(g.histogram.map(count)),count(g.rows));
            eq(total(g.histogram.map((n,k)=>n*(12-k))),total(Object.values(g.negative).map(count)));
            eq(Object.keys(g.negative).sort(),roles.slice().sort());
            ok(count(g.stored_approvals)<=count(g.actual_pattern) &&
               g.actual_pattern<=Math.min(count(g.both_veto_yes),total(g.histogram.slice(10))) &&
               g.both_veto_yes<=g.rows);
        }
        for(const role of required.slice(0,7)) eq(h.negative[role],0);
        eq(h.both_veto_yes,h.rows);
        eq(h.actual_pattern,v.actual_pattern);
        eq(h.stored_approvals,v.stored_approvals);
        ok(h.histogram.every((n,k)=>n<=v.histogram[k]));
        const [ten,eleven,twelve]=v.histogram.slice(10);
        const qualifiedExceptHolder=total(h.histogram.slice(10));
        const holderNo=qualifiedExceptHolder-v.actual_pattern;
        ok(holderNo>=0 && holderNo<=h.negative.DEV_WATCHER);
        windows.push({rows:v.rows,ten,eleven,twelve,both_veto_yes:v.both_veto_yes,
            mandatory_and_ten:v.actual_pattern,approved:v.stored_approvals,
            ten_plus_missing_holder_only:holderNo,ten_plus_missing_other_required:
            ten+eleven+twelve-qualifiedExceptHolder});
    }
    const discovery=windows[0],prospective=reduce(windows.slice(1));
    for(const [set,ref] of [[discovery,all.early],[prospective,all.later]]) {
        eq([set.rows,set.mandatory_and_ten,set.both_veto_yes,set.approved,set.ten+set.eleven+set.twelve],
           [ref.main.rows,ref.main.actual_pattern,ref.main.both_veto_yes,ref.main.stored_approvals,ref.risk.ten_plus]);
    }
    return {windows,discovery,prospective,receipt_timing:timing(prospective.ten+prospective.eleven+prospective.twelve)};
}

function approvalStudy() {
    const method=doc("approval_path/Design.json").design;
    for(const file of ["path.py","run.py"]) eq(method.files[file],pins["approval_path/"+file]);
    const fetch = name => {
        const file="approval_path/"+name+".json", x=doc(file);
        const receipt=doc("teams/approval_path_check/Checked-"+name+".json");
        eq([receipt.release,receipt.design,receipt.verified,receipt.sha256],
           [name+".json",pins["approval_path/Design.json"],true,pins[file]]);
        eq(x.pin,receipt.design);
        return x;
    };
    const releases=[],windows=[];
    for(let i=0;i<5;i++){
        const b=fetch("Block-"+i),r=b.result;
        eq([b.index,b.start,b.end,b.through],[i,...method.clock[i],method.clock[i][1]+3600]);
        ok(count(r.retained)>=count(r.entries) && r.entries>=count(r.approvals) && r.approvals>=count(r.pools));
        for(const h of ["quarter","later"]) {
            const t=r[h];
            eq(t.all,reduce([t.first,t.repeat]));
            for(const [key,n] of [["first",r.pools],["repeat",r.approvals-r.pools],["all",r.approvals]])
                for(const f of ["match","chart","quantity","chart_time","sale_time"])
                    eq(total(Object.values(t[key][f]).map(count)),n);
        }
        releases.push(r);
        windows.push({entries:r.entries,approvals:r.approvals,first:r.pools,repeats:r.approvals-r.pools});
    }
    const s=fetch("Summary-3");
    eq([s.count,s.missing,s.parts],[3,[],[1,2,3].map(i=>pins["approval_path/Block-"+i+".json"])]);
    eq(s.total,reduce(releases.slice(1,4)));
    const discovery=windows[0], first_three=reduce(windows.slice(1,4)), fourth=windows[4];
    return {windows,discovery,first_three,fourth,discovery_timing:timing(discovery.approvals),
        prospective_timing:timing(first_three.approvals+fourth.approvals)};
}

function pairStudy(){
    const last=doc("joint_proof/Matched-9.json");
    for(const s of ["edge","aligned"]) {
        eq(last.designs[s],pins[s+"/Design.json"]);
        const spec=doc(s+"/Design.json");
        eq((spec.design||spec.spec).files["Plan.md"],pins[s+"/Plan.md"]);
    }
    const windows=[];
    for(let i=0;i<9;i++){
        const m=doc("joint_proof/Matched-"+(i+1)+".json");
        eq([m.counts_checked,m.inputs,m.designs,m.tool],
           [i+1,last.inputs.slice(0,i+1),last.designs,pins["joint_proof/verify.py"]]);
        const a="edge/block-"+i+".json",b="aligned/block-"+i+".json";
        eq(m.inputs[i],[pins[a],pins[b]]);
        const e=doc(a),p=doc(b),r=e.summary;
        eq([e.block,p.key,e.pin,p.pin,p.parent],[i,i,m.designs.edge,m.designs.aligned,pins[a]]);
        eq([r.start,r.end],[1798416000+i*7200,1798423200+i*7200]);
        eq(r.starts,r.strong.starts+r.other.starts);
        eq(r.paired.starts,p.counts.paired.starts);
        for(const group of [r.strong,r.other]){
            ok(count(group.approved)<=Math.min(count(group.ten_or_more),count(group.all_eight)));
            ok(Math.max(group.ten_or_more,group.all_eight)<=count(group.starts));
        }
        windows.push({starts:r.starts, strong:r.strong.starts,
            ten_plus:r.strong.ten_or_more+r.other.ten_or_more,
            all_eight:r.strong.all_eight+r.other.all_eight,
            approved:r.strong.approved+r.other.approved,paired:r.paired.starts});
    }
    const unique=reduce(windows);
    return {windows,distinct_window_pairs:windows.length,unique,receipt_timing:timing(unique.ten_plus)};
}

const measured={type:"public_aggregate_coverage_only",inputs:PIN,visits:visitStudy(),
    approval_path:approvalStudy(),joint_proof:pairStudy(),
    timing_basis:{status:"unverifiable",absent_fields_checked:missing,
        source_ballot_fields:["agent","vote","reason","confidence"]}};
const body=JSON.stringify(measured,null,2)+"\n";
const out=path.join(__dirname,"Coverage.json");
ok(process.argv.length===2 || (process.argv.length===3 && process.argv[2]==="--save"));
if(process.argv[2]==="--save" && !fs.existsSync(out)) fs.writeFileSync(out,body,{flag:"wx"});
eq(fs.readFileSync(out,"utf8"),body);
console.log(digest(body),measured.visits.prospective,measured.approval_path.first_three,measured.joint_proof.unique);
