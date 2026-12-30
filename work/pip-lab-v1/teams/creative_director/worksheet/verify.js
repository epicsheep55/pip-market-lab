// Test the local worksheet with a small stand-in for its form, no browser or network.
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const path = require("node:path");
const html = fs.readFileSync(path.join(__dirname,"Desk.html"),"utf8");
const scripts = Array.from(html.matchAll(/<script>([\s\S]*?)<\/script>/g),m=>m[1]);
assert.equal(scripts.length,2);
assert.ok(!/(?:src|href)\s*=\s*["'](?:https?:|\/\/)/.test(html));
const elements = new Map(), inputs=[];
for(const m of html.matchAll(/<\w+[^>]*\bid="([^"]+)"[^>]*>/g)){
 const id=m[1], tag=m[0];
 assert.ok(!elements.has(id));
 const object={id,children:[],append(child){this.children.push(child)},replaceChildren(){this.children=[]},addEventListener(type,fn){this[type]=fn}};
 elements.set(id,object);
 if(tag.startsWith('<input')){
  object.defaultValue=Number(tag.match(/value="([^"]+)"/)[1]);
  object.min=Number(tag.match(/min="([^"]+)"/)[1]);
  object.max=Number(tag.match(/max="([^"]+)"/)[1]);
  Object.defineProperty(object,'valueAsNumber',{get(){return this.value===''?NaN:Number(this.value)}});
  inputs.push(object);
 }
}
const get=id=>elements.get(id), form=get('settings');
form.querySelectorAll=()=>inputs;
form.checkValidity=()=>inputs.every(x=>x.valueAsNumber>=x.min&&x.valueAsNumber<=x.max);
form.reset=()=>{for(const item of inputs)item.value=item.defaultValue};
form.reset();
const ctx=vm.createContext({document:{getElementById:get,createElement:()=>({children:[],append(t){this.children.push(t)}})}});
for(const s of scripts)vm.runInContext(s,ctx);
const checks=[];
function check(label,out,expected){assert.deepEqual(out,expected,label);checks.push(label)}
check("9 controls",inputs.length,9);
check("after cost default",get('net').textContent,'$4,032.10');
check("buyer value",get('gain').textContent,'$100.00');
check("minimum whole cent price",get('floor').textContent.includes('$298.40'),true);
check("stresses rendered",get('tests').children.length,5);
check("one fewer",get('tests').children[3].children[2].textContent,'$3,819.50');
get('strain').onclick();
check("extra seller time",get('net').textContent,'$3,962.10');
check("extra buyer preparation",get('gain').textContent,'-$33.33');
get('reset').onclick();
check("reset",get('net').textContent,'$4,032.10');
for(const [key,value,expected] of [['missed',1,'material defect'],['desks',25,'cannot support'],['churn',11,'cannot support'],['assist',40,'does not cover'],['desks',20,'seller misses']]){
 form.reset();get(key).value=value;form.input();check(key+' '+value,get('status').textContent.includes(expected),true);
}
get('manual').value='';form.input();check('missing input hides output',get('answer').hidden,true);
check('missing input clears tests',get('tests').children.length,0);
console.log(JSON.stringify({checks,scope:'Local form logic and markup only. No rendering or user observation.'},null,2));
