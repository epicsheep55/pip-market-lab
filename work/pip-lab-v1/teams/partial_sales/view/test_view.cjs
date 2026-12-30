// Verify the local comparison with a private, offline browser context.
"use strict";
const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const crypto=require("node:crypto"),{pathToFileURL}=require("node:url");
const {chromium}=require("playwright");
const here=__dirname, parent=path.dirname(here), file=path.join(parent,"Compare.html");
const digest=p=>crypto.createHash("sha256").update(fs.readFileSync(p)).digest("hex");
const html=fs.readFileSync(file,"utf8");
const payload=JSON.parse(html.match(/<script id="data" type="application\/json">([^<]+)<\/script>/)[1]);
function records(name){
 const raw=fs.readFileSync(path.join(parent,name),"ascii").trim().split(/\r?\n/),head=raw.shift().split(",");
 assert(!raw.some(line=>line.includes('"')),"CSV must be unquoted");
 return raw.map(line=>{const r=line.split(",");assert.equal(head.length,r.length);return Object.fromEntries(head.map((h,i)=>[h,r[i]]))});
}
const represented=(r)=>{
 if(r.fund==="CASH" || r.policy==="retain")return "";
 const mode=r.start==="2021-01"?(r.cost==="standard"?"reset":null):r.scenario==="base"?(r.cost==="standard"?"original":r.cost):r.cost==="standard"?r.scenario:null;
 return mode?[r.fund,r.contribution,mode].join("_"):"";
};
let pairChecks=0,accounts=0,statChecks=0,months=0,monthChecks=0,timingChecks=0;
for(const r of records("Pairs.csv")){
 const k=represented(r); if(!k)continue;
 const obj=payload[k];assert(obj,k);
 for(const title of ["gain_difference","fees_saved","gap_gross_difference","other_gross_difference","allocation_difference","final_cash_difference","shortfall_reduction"]){
  assert.equal(obj[title],Number(r[title]));pairChecks++;
 }
 assert.deepEqual(obj.omit,[r.omitted_from,r.omitted_to]);pairChecks+=2;
}
for(const r of records("Accounts.csv")){
 const k=represented(r); if(!k)continue;
 const obj=payload[k][r.policy];assert(obj,k);
 for(const [title,val] of Object.entries(obj)){
   if(title==="months")continue;
   assert.equal(Number(r[title]),val,title);statChecks++;
 }
 accounts++;
}
for(const r of records("Months.csv")){
 if(r.spending!=="1")continue;
 const k=represented(r); if(!k)continue;
 const obj=payload[k][r.policy].months[Number(r.n)-61];
 assert.equal(obj[0],r.month);assert.equal(obj[7],r.release_day);monthChecks+=2;
 for(const [i,col] of ["closing","paid","released","allocated","gain","external_spent"].entries()){
  assert(Math.abs(obj[i+1]-Number(r[col]))<.0000001,col);monthChecks++;
 }
 months++;
}
for(const r of records("close_risk/Accounts.csv")){
 const k=[r.fund,r.monthly_income,"original"].join("_");
 const obj=payload[k].timing[r.method];
 for(const col of ["full_of_54","all_gap","free_final_cash"]){assert.equal(obj[col],Number(r[col]));timingChecks++}
}
assert.equal(accounts,180);assert.equal(months,8856);assert.equal(Object.keys(payload).length,90);
(async()=>{
 const browser=await chromium.launch({channel:"msedge",headless:true});
 const views=[];
 try{
  for(const width of [1130,760,390,320]){
   const page=await browser.newPage({viewport:{width,height:920},offline:true});
   const errors=[];
   page.on("pageerror",err=>errors.push(err.message));
   page.on("request",req=>{if(req.url()!==pathToFileURL(file).href)errors.push(req.url())});
   await page.goto(pathToFileURL(file).href);
   const label=id=>page.locator("#"+id).innerText();
   assert.equal(await label("fees"),"$18,985.55");
   assert.equal(await label("headline"),"Both methods covered 53 of 54 bills in full.");
   assert.equal(await label("wealth"),"+$5,206.81");assert.equal(await label("bills"),"$0.00");
   assert.equal(await label("monthName"),"January 2022");
   assert((await label("monthRows")).includes("$2,000.00"));
   if([1130,390].includes(width))await page.screenshot({path:path.join(here,"Preview-"+width+".png"),fullPage:true});
   await page.locator("#next").click();
   assert.equal(await label("monthName"),"February 2022");assert((await label("monthMemo")).includes("2022-02-04"));
   await page.locator("#month").press("End");assert.equal(await label("monthName"),"June 2026");
   assert((await label("monthMemo")).includes("pending"));
   await page.locator("#prev").click();assert.equal(await label("monthName"),"May 2026");
   await page.locator("#scenario").selectOption("gap_down");
   assert.equal(await label("wealth"),"−$67,159.48");
   await page.locator("#scenario").selectOption("delay");
   assert((await label("headline")).includes("52 of 54"));
   await page.locator("#income").selectOption("0");
   await page.locator("#scenario").selectOption("original");
   assert.equal(await label("bills"),"−$150.43");
   await page.locator("#fund").selectOption("IEF");
   assert(await page.locator("#timing").isHidden());
   await page.locator("summary").click();
   assert(await page.locator("#risk").isVisible());
   const checked=await page.evaluate((full)=>{
     let configs=0,rounds=0,values=0;const failures=[];
     const get=id=>document.getElementById(id),text=id=>get(id).textContent;
     const options=id=>Array.from(get(id).options,x=>x.value);
     const num=x=>Math.round(Number(x.replace(/[,$+]/g,"").replace("−","-"))*100);
     const compare=(x,y,n)=>{values++;if(num(x)!==Math.round(y*100)&&Math.abs(num(x)-y*100)>.500001)failures.push(n+" "+x+" vs "+y)};
     const db=JSON.parse(get("data").textContent);
     for(const f of options("fund"))for(const a of options("income"))for(const s of options("scenario")){
       const key=[f,a,s].join("_"),g=db[key];
       get("fund").value=f;get("income").value=a;get("scenario").value=s;get("scenario").dispatchEvent(new Event("change"));
       configs++;
       if(document.documentElement.scrollWidth>window.innerWidth+.5)failures.push(key+" overflow "+document.documentElement.scrollWidth);
       if(get("timing").classList.contains("shown")!==Boolean(g.timing))failures.push("timing "+key);
       if(get("plot").querySelectorAll("polyline").length!==2)failures.push("plot");
       if(document.body.innerText.match(/NaN|undefined|Infinity/))failures.push("missing value "+key);
       compare(text("fees"),g.fees_saved,"fees");
       compare(text("wealth"),g.final_cash_difference,"wealth");
       compare(text("bills"),g.shortfall_reduction,"bills");
       const N=g.full.months.length;
       const ticks=full?Array.from({length:N},(_,i)=>i):[0,1,N-1];
       for(const m of ticks){
         get("month").value=m;get("month").dispatchEvent(new Event("input"));
         const rows=get("monthRows").querySelectorAll("tr");
         for(const [j,index] of [6,3,2,5,4,1].entries()){
           compare(rows[j].children[1].textContent,g.full.months[m][index],key);
           compare(rows[j].children[2].textContent,g.partial.months[m][index],key);
         }
         rounds++;
       }
     }
     return{configs,rounds,values,failures};
   },width===1130);
   assert.deepEqual(checked.failures.slice(0,12),[]);
   assert.equal(checked.configs,90);assert.deepEqual(errors,[]);
   if(width===1130){await page.locator("#reset").click();assert.equal(await label("wealth"),"+$5,206.81")}
   views.push({width,...checked,errors});await page.close();
  }
 }finally{await browser.close()}
 const result={page_sha256:digest(file),script_sha256:digest(__filename),template_sha256:digest(path.join(here,"Compare.template")),
  generator_sha256:digest(path.join(here,"render.py")),pairChecks,accounts,statChecks,months,monthChecks,timingChecks,views};
 fs.writeFileSync(path.join(here,"Display.json"),JSON.stringify(result,null,2)+"\n");
 console.log(JSON.stringify(result));
})().catch(e=>{console.error(e);process.exitCode=1});
