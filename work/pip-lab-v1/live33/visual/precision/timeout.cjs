'use strict';
// Distinguish reported timeouts from missing reports. No provider calls.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const file=process.argv[2] || path.join(__dirname,'..','quote.js');
const tests=[
  ['0/1 report','1 connection timeout','1 connection timeout'],
  ['2/3 reports','1 connection timeout','1 connection timeout'],
  ['0/3 reports','3 connection timeouts','3 connection timeouts'],
  ['0/3 reports','2 connection timeouts','2 connection timeouts'],
  ['2/3 reports','2 connection timeouts',''],
  ['3/3 reports','1 connection timeout',''],
  ['0/3 reports','0 connection timeouts',''],
  ['0/3 reports','3 connection timeouts extra text',''],
  ['0/3 reports',null,''],
  ['unknown','3 connection timeouts',''],
];
const source=fs.readFileSync(file,'utf8');
const context=vm.createContext({payload:JSON.stringify(tests)},{codeGeneration:{strings:false,wasm:false}});
const script=new vm.Script(source+`
JSON.stringify(JSON.parse(payload).map(([reports,detail])=>{
  const status={risk_outage:true,sources:{RugCheck:reports,'RugCheck detail':detail}};
  return quoteReviewInfo(status,[],true,1800000000);
}));`);
const results=JSON.parse(script.runInContext(context,{timeout:3000}));
assert.equal(results.length,tests.length);
results.forEach((view,i)=>{
  assert.equal(view.detail,tests[i][2],'timeout detail at case '+i);
  assert.ok(view.note.includes('Entries blocked.'),'risk warning missing at case '+i);
  assert.equal(view.count,0);
});
console.log('Verified '+tests.length+' synthetic timeout count and wording cases.');
