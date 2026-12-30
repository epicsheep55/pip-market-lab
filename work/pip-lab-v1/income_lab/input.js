function update(){
 const scenario={};
 let invalid=[];
 for(const id of maps[view]){
   const [,unit,min,max,help]=fields[id];
   const input=$('val'+id);
   values[id]=input.value;
   scenario[id]=parseInput(values[id],id==='g',unit==='%',min,max);
   const wrong=scenario[id]===null;
   if(wrong)invalid.push(id);
   input.setAttribute('aria-invalid',String(wrong));
   $('msg'+id).textContent=wrong?help+(unit==='%'?' · Up to two decimals.':' · Whole numbers.'):'';
 }
 for(const b of $('shortcuts').querySelectorAll('button')){
   b.setAttribute('aria-pressed',String(values[b.dataset.id]===b.dataset.value));
 }
 if(invalid.length){
   $('out').replaceChildren();
   $('out').innerHTML=box('<h2>Check the highlighted value</h2>'+call('Enter a value in the range shown by each field. Use digits and a decimal point for a percentage.'));
   $('summary').textContent='Check '+invalid.map(id=>fields[id][0]).join(', ')+'.';
   return;
 }
 $('out').innerHTML=({growth:growthView,scale:scaleView,years:yearsView,pace:paceView})[view](scenario);
 $('summary').textContent=[...$('out').querySelectorAll('.stat')].map(t=>t.children[0].textContent+' '+t.children[1].textContent).join('. ');
}
function show(next){
 view=next;
 $('inputs').replaceChildren();
 $('shortcuts').replaceChildren();
 for(const b of $('views').querySelectorAll('button'))b.setAttribute('aria-pressed',String(b.dataset.view===view));
 for(const id of maps[view]){
   const [label,unit]=fields[id];
   const part=document.createElement('div');
   part.className='entry';
   part.innerHTML='<label for="val'+id+'">'+label+'<span class="sr"> in '+(unit==='$'?'US dollars':unit==='%'?'percent':'years')+'</span></label><div class="field">'+(unit==='$'?'<span>$</span>':'')+
    '<input id="val'+id+'" type="text" inputmode="'+(id==='g'?'text':unit==='%'?'decimal':'numeric')+'" maxlength="16" autocomplete="off" spellcheck="false" aria-describedby="msg'+id+'">'+(unit!=='$'?'<span>'+unit+'</span>':'')+'</div><p class="error" id="msg'+id+'"></p>';
   $('inputs').appendChild(part);
   $('val'+id).value=values[id];
   $('val'+id).addEventListener('input',update);
 }
 for(const [id,v,label] of quick[view]){
   const button=document.createElement('button');
   button.type='button';
   button.textContent=label;
   button.dataset.id=id;
   button.dataset.value=v;
   button.addEventListener('click',()=>{$('val'+id).value=v;update()});
   $('shortcuts').appendChild(button);
 }
 $('inputHelp').textContent=prompts[view];
 update();
}
for(const b of $('views').querySelectorAll('button'))b.addEventListener('click',()=>show(b.dataset.view));
$('reset').addEventListener('click',()=>{values={...presets};if(view==='growth'){values.Y='30';values.M='10000'}if(view==='years'||view==='scale')values.M='10000';show(view)});
show('pace');
