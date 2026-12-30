// Pure DOM substitute for the controls used in this offline calendar.
const vm = require('node:vm');
const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
let selected;
class Element {
  constructor(tag) {
    this.tag = tag;
    this.dataset = {};
    this.listeners = {};
    this.attrs = {};
    this.children = [];
  }
  setAttribute(key,val){this.attrs[key]=val;}
  append(...children){this.children.push(...children);}
  replaceChildren(...children){this.children=children;}
  querySelectorAll(tag){return this.children.filter(c=>c.tag===tag);}
  addEventListener(name,fn){this.listeners[name]=fn;}
  focus(){selected=this;}
}
const elements = Object.fromEntries(input.ids.map(id=>[id,new Element(id)]));
const document = {
  getElementById:id=>elements[id],
  createElement:tag=>new Element(tag)
};
let picks = input.defaults;
class FormData {
  get(name){return picks[name];}
}
vm.runInNewContext(input.js, {document, FormData}, {timeout:5000});
const grid=elements.calendar;
function buttons(){return grid.querySelectorAll('button');}
function read(ids){return Object.fromEntries(ids.split(' ').map(id=>[id,elements[id].textContent]));}
function index(){
  const sel=buttons().filter(b=>b.attrs['aria-pressed']==='true');
  if(sel.length!==1||buttons().some(x=>x.tabIndex!==(x===sel[0]?0:-1))) throw Error('Selection error');
  return Number(sel[0].dataset.index);
}
const report={initial:read('span ending success goalName'),groups:[],touchMoves:0};
for(const choice of input.combos) {
  picks=choice;
  elements.filters.listeners.change();
  const group = {
    picks,summary:read('goalName success goalDetail middle medianDetail losers worst steady range timing policy overlap'),
    calendar:grid.children.map(n=>n.tag==='button'?Number(n.dataset.index):n.textContent),
    rows:[]
  };
  if(elements.measure)group.summary.measure=elements.measure.textContent;
  for(const button of buttons()){
    button.listeners.click();
    if(elements.prev){
      if(elements.prev.disabled!==(index()===0)||elements.next.disabled!==(index()===buttons().length-1))
        throw Error('Disabled end controls');
    }
    group.rows.push({
      index:index(), title:button.title, aria:button.attrs['aria-label'], symbol:button.textContent,
      category:button.className, ...read('span ending change fragile'), changeStyle:elements.change.className,
      picked:elements.picked?.textContent,
      details:elements.details.children.map(n=>n.textContent)
    });
  }
  if(elements.prev){
    const move = (action,i)=>{
      if(elements[action].disabled)throw Error('Unexpected disabled button');
      elements[action].listeners.click();
      const expected=group.rows[i];
      if(index()!==i||expected.picked!==elements.picked.textContent||expected.ending!==elements.ending.textContent||
         expected.span!==elements.span.textContent)throw Error('Step control error');
      report.touchMoves++;
    };
    for(let i=group.rows.length-2;i>=0;i--)move('prev',i);
    for(let i=1;i<group.rows.length;i++)move('next',i);
  }
  elements.recent.listeners.click();
  const last=buttons().length-1;
  if(index()!==last||selected!==buttons()[last])throw Error('Latest start');
  for (const [key,expected] of [['Home',0],['ArrowLeft',0],['ArrowRight',1],['ArrowDown',13],
    ['ArrowUp',1],['End',last],['ArrowRight',last],['Home',0]]){
    let done=false;
    grid.listeners.keydown({key,preventDefault(){done=true;}});
    if (!done||index()!==expected||selected!==buttons()[expected])throw Error('Keyboard '+key);
  }
  report.groups.push(group);
}
process.stdout.write(JSON.stringify(report));
