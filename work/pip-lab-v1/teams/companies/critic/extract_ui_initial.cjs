// Local unit exercise of the already inspected inline JS. No browser, no HTTP.
'use strict'
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm')
const assert=require('node:assert/strict'),sha=blob=>require('node:crypto').createHash('sha256').update(blob).digest('hex')
const file=process.argv[2]
assert.match(file,/^(?:View-[a-f0-9]{12}|Overlap)\.html$/)
function read(n){return fs.readFileSync(path.join(__dirname,'..',n),'utf8').replace(/\r\n/g,'\n')}
const html=read(file)
const script=html.match(/<script>([\s\S]*?)<\/script>/)[1]
const data=read('Overlap.json').trim()
const js=read('overlap.js').trim()
assert.equal(sha(data+'\n'),'f3ae0347529b8c160829a24289720e39ff8f180cfc0de58fe20fcdaf9ec2ad20')
assert.equal(sha(js+'\n'),'461be994753e5aa624606464fbca89792fae8ac6a074fc612e98fa2fa5051b07')
assert(script.includes(data))
assert(script.endsWith(js+'\n')||script.trim().endsWith(js))
const clean=script.trim().slice(0,-js.length).replace(data,'DATA').replace(/\s/g,'')
assert.equal(clean.replace(/;/g,''),"'usestrict'constsnapshot=DATA")
const cases=[...html.matchAll(/<input name="case" type="radio" value="([ABC])"( checked)?><span><b>([^<]*)<\/b><small>([^<]*)<\/small>/g)]
let sel=cases.filter(e=>e[2])[0][1]
const elements=[...html.matchAll(/id="([a-zA-Z]+)"/g)].map(a=>a[1])
const text={},labels={},chart={},events={}
const document={
    getElementById(id){
        assert(elements.includes(id))
        return {
            get value(){return thisVal},
            set textContent(z){text[id]=z},
            setAttribute(k,v){labels[id+'.'+k]=v},
            addEventListener(k,f){events[id+'.'+k]=f}
        }
    },
    querySelectorAll(q){
        assert.equal(q,'input[name="case"]')
        return cases.map(c=>({addEventListener(k,f){events[c[1]+'.'+k]=f}}))
    },
    querySelector(q){
        if(q==='.donut')return {style:{setProperty(k,v){chart[k]=v}}}
        assert.equal(q,'input[name="case"]:checked')
        return {value:sel}
    }
}
let thisVal='30'
const window={addEventListener(k,f){events[k]=f}}
vm.runInNewContext(script,{document,window},{timeout:2000})
const out={controls:cases.map(m=>m.slice(1)),states:{}}
function record(){return {text:{...text},labels:{...labels},chart:{...chart}}}
const initial=record()
for(const k of ['A','B','C']){
    sel=k
    events[k+'.change']()
    for(let i=0;i<=50;i+=5){
        thisVal=String(i)
        events['drop.input']()
        out.states[k+'.'+i]=record()
    }
}
assert.deepEqual(initial,out.states['B.30'])
process.stdout.write(JSON.stringify(out))
