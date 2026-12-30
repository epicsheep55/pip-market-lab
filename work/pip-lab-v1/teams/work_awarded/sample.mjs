import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
import {Workbook, SpreadsheetFile, FileBlob} from '@oai/artifact-tool';
const root=path.dirname(fileURLToPath(import.meta.url));
const out=path.join(root,'outputs','PIP-303');
await fs.mkdir(out,{recursive:true});
const file=path.join(out,'Weekly sales repair.xlsx');
const w=Workbook.create({defaultFont:'Helvetica Neue'});
const d=w.worksheets.add('Weekly sales'), e=w.worksheets.add('Events');
const fmt='"$"#,##0.00;("$"#,##0.00);"$"0.00';
const hot={fill:'#FEE2E2',font:{bold:true,color:'#991B1B'}};
const date=day => Date.UTC(2026,11,day)/86400000+25569;
const rg=(s,a)=>s.getRange(a);
const v=(s,a,val)=>{rg(s,a).values=[[val]]};
const f=(s,a,formula)=>{rg(s,a).formulas=[[formula]]};
const money=(s,a)=>{rg(s,a).setNumberFormat(fmt);rg(s,a).format.horizontalAlignment='right'};
const line={style:'thin',color:'#A3C7CA'};
const shade='#E1F2EF';
const marker=(s,row)=>{v(s,'A'+row,'x');rg(s,'A'+row).format.font.color='#C9D9D9'};
function base(s,title,last,rows,widths){
  const r=rg(s,'A1:'+last+rows);
  s.showGridLines=false;
  r.format.font={name:'Helvetica Neue',size:10,color:'#193D49'};
  r.format.verticalAlignment='center'; r.format.rowHeight=18;
  widths.forEach((width,i)=>s.getCell(0,i).format.columnWidth=width);
  v(s,'B2',title);v(s,'B3',s.name);
  rg(s,'B2').format.font={name:'Helvetica Neue',size:14,bold:true,color:'#103F50'};
  rg(s,'B2:'+last+'2').format.borders={bottom:line};
  rg(s,'B2').format.rowHeight=26;
  rg(s,'B3').format.font.color='#58747E';
  rg(s,'A1').format.rowHeight=8;
  rg(s,'A4').format.rowHeight=8;
}
function bar(s,row,last,txt){
  marker(s,row);
  const a=rg(s,'B'+row+':'+last+row);
  a.format.fill=shade;a.format.font.bold=true;a.format.rowHeight=20;
  a.format.borders={preset:'outside',style:'thin',color:line.color};
  v(s,'B'+row,txt);
  rg(s,'B'+(row+1)).format.rowHeight=6;
}
function header(s,a,labels){
  const r=rg(s,a);r.values=[labels];r.format.fill='#F2F2F2';
  r.format.font={name:'Helvetica Neue',color:'#27404B',size:10,bold:true};r.format.rowHeight=23;r.format.horizontalAlignment='center';
}
function input(s,a){const r=rg(s,a);r.format.fill='#FFF4D7';r.format.font.color='#174A83'}
function tip(s,n,txt){v(s,'B'+n,txt);rg(s,'B'+n).format.font.italic=true;rg(s,'B'+n).format.font.color='#395B66'}
base(d,'Sales after refunds','I',29,[2,21,15,15,15,16,16,16,19]);
base(e,'Store activity','F',30,[2,20,20,20,20,33]);
const events=[
 [101,7,'Sale',240],[102,7,'Refund',50],
 [103,8,'Sale',185],[104,8,'Pending',80],
 [105,9,'Sale',300],[106,9,'Sale',45],
 [107,10,'Refund',25],[108,10,'Sale',95],
 [109,11,'Pending',60],[110,11,'Refund',40],
 [111,12,'Sale',150],[112,12,'Sale',125],
 [113,13,'Sale',199],[114,13,'Refund',30]];
const register=[190,185,345,70,-40,275,169];
v(e,'B5','Source status');
f(e,'F5','=IF(AND(COUNTIFS(F9:F22,"OK")=14,OR(F23="OK",F23="Unused")),"Ready","Check events")');
rg(e,'F5').format.horizontalAlignment='center';rg(e,'F5').format.font.bold=true;
rg(e,'F5').conditionalFormats.addCustom('=F5<>"Ready"',hot);
tip(e,6,'Invented store export for 7–13 December 2026. Each row represents one event in USD.');
const labels=['Event ID','Event date','Type','Amount','Check'];
rg(e,'B8:F8').values=[labels];
rg(e,'B9:E22').values=events.map(([id,day,...rest])=>[id,date(day),...rest]);
const table=e.tables.add("B8:F23",true,"StoreEvents");
table.showFilterButton=true; table.style='TableStyleLight1'; table.showBandedRows=false;
header(e,'B8:F8',labels);marker(e,8);
rg(e,'C9:C23').setNumberFormat('ddd, mmm d');money(e,'E9:E23');
rg(e,'B9:C23').format.horizontalAlignment='right';rg(e,'F9:F23').format.horizontalAlignment='right';
rg(e,'D9:D23').format.horizontalAlignment='center';
rg(e,'D9:D23').dataValidation={rule:{type:'list',values:['Sale','Refund','Pending']}};
input(e,'B9:E23');
for(let i=9;i<=23;i++){
  const fl='IF(COUNT(B@,C@,E@)<>3,"Check ID, date or value",IF(OR(B@<=0,B@<>INT(B@),COUNTIFS($B$9:$B$23,B@)<>1),"Check ID",IF(OR(C@<DATE(2026,12,7),C@>=DATE(2026,12,14),INT(C@)<>C@),"Check date",IF(AND(D@<>"Sale",D@<>"Refund",D@<>"Pending"),"Check type",IF(OR(E@<0,E@<>ROUND(E@,2)),"Check amount","OK")))))'.replaceAll('@',i);
  f(e,'F'+i,'='+(i===23?'IF(COUNTA(B23:E23)=0,"Unused",'+fl+')':fl));
}
rg(e,'F9:F23').conditionalFormats.addCustom('=AND(F9<>"OK",F9<>"Unused")',hot);
bar(e,25,'F','Test one new event');
tip(e,27,'Enter 115, 13 Dec 2026, Refund and 19 in B23:E23. The register should disagree by $19.');
tip(e,28,'When the register confirms the refund, update Weekly sales G18 from $169 to $150.');
tip(e,29,'Keep rows 9–22 filled. Use row 23 for one new event. Clear B23:E23 and restore G18 to reset.');
tip(e,30,'Use positive whole IDs, dates without times, one listed type and unsigned amounts to the cent. Zero is valid.');
tip(d,5,'Fictional store, 7–13 December 2026. USD by event date. Sales exclude pending transactions. Refunds reduce sales on the day they post.');
header(d,'B6:F6',['Original report','Less pending','Less 2× refunds','Revised total','Overstatement']);
header(d,'H6:I6',['Source','Daily checks']);
f(d,'B7','=IF(H7="Ready",SUM(Events!E9:E23),"n.a.")');
f(d,'C7','=E19');
f(d,'D7','=IF(H7="Ready",D19*2,"n.a.")');
f(d,'E7','=F19');
f(d,'F7','=IF(H7="Ready",B7-E7,"n.a.")');
f(d,'H7','=Events!F5');
f(d,'I7','=IF(H7<>"Ready","On hold",IF(COUNTIFS(I12:I18,"Match")=7,"All match","Review"))');
money(d,'B7:F7');rg(d,'H7:I7').format.horizontalAlignment='center';
rg(d,'B7:I7').format.font.bold=true;rg(d,'B7:I7').format.rowHeight=24;
rg(d,'H7').conditionalFormats.addCustom('=H7<>"Ready"',hot);
rg(d,'I7').conditionalFormats.addCustom('=I7<>"All match"',hot);
bar(d,9,'I','Reconcile sales to the daily register');
header(d,'B11:I11',['Date','Sales','Refunds','Pending','Net sales','Register','Difference','Check']);
for(let i=12;i<=18;i++){
  f(d,'B'+i,'=DATE(2026,12,'+(i-5)+')');
  for(const [c,kind] of [['C','Sale'],['D','Refund'],['E','Pending']]){
    f(d,c+i,'=IF($H$7="Ready",SUMIFS(Events!$E$9:$E$23,Events!$C$9:$C$23,$B'+i+',Events!$D$9:$D$23,"'+kind+'"),"n.a.")');
  }
  f(d,'F'+i,'=IF($H$7="Ready",C@-D@,"n.a.")'.replaceAll('@',i));
  v(d,'G'+i,register[i-12]);
  f(d,'H'+i,'=IF(OR($H$7<>"Ready",COUNT(G@)<>1),"n.a.",ROUND(F@-G@,2))'.replaceAll('@',i));
  f(d,'I'+i,'=IF($H$7<>"Ready","Check events",IF(COUNT(G@)<>1,"Need register",IF(H@=0,"Match","Review")))'.replaceAll('@',i));
}
rg(d,'B12:B18').setNumberFormat('ddd, mmm d');
rg(d,'B12:B18').format.horizontalAlignment='right';
v(d,'B19','Week');
for(const c of 'CDEFGH')f(d,c+'19','=IF(COUNT(@12:@18)=7,SUM(@12:@18),"n.a.")'.replaceAll('@',c));
f(d,'I19','=I7');
money(d,'C12:H19');input(d,'G12:G18');
rg(d,'I12:I19').format.horizontalAlignment='right';
rg(d,'B19:I19').format.borders={top:line};rg(d,'B19:I19').format.fill='#EDF6F5';rg(d,'B19:I19').format.font.bold=true;
rg(d,'I12:I18').conditionalFormats.addCustom('=I12<>"Match"',hot);
rg(d,'I19').conditionalFormats.addCustom('=I19<>"All match"',hot);
bar(d,21,'I','What changed');
tip(d,23,'The old total added every amount as a sale. Remove pending amounts and subtract each refund twice to change its sign from positive to negative.');
tip(d,24,'Net sales equal posted sales less posted refunds. The register column holds separate, invented daily totals. Differences equal net sales minus register.');
tip(d,25,'Check each day before using the week. Opposite errors can cancel in the weekly total. Net sales exclude taxes, shipping, fees and product costs.');
tip(d,27,'Try the refund exercise on Events. A repeated event ID, wrong date, unknown type or missing amount should put the report on hold.');
w.recalculate();
const exported=await SpreadsheetFile.exportXlsx(w);
await exported.save(file);
const wb=await SpreadsheetFile.importXlsx(await FileBlob.load(file));
const s=wb.worksheets.getItem('Weekly sales'), t=wb.worksheets.getItem('Events');
const buf={};
for(const [sheet,a,b] of [[s,'A1:I28','B6:I19'],[t,'A1:F31','B8:F23']]){
  const img=await wb.render({sheetName:sheet.name,range:a,scale:1,format:'png'});
  await fs.writeFile(path.join(root,sheet.name+'.png'),new Uint8Array(await img.arrayBuffer()));
  const result=await wb.inspect({kind:'table',range:"'"+sheet.name+"'!"+b,include:'values,formulas',tableMaxRows:22,tableMaxCols:10});
  buf[sheet.name]=result.ndjson;
}
const errors=await wb.inspect({kind:'match',searchTerm:'#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!|#SPILL!|#CALC!',options:{useRegex:true,maxResults:100}});
console.log(errors.ndjson);
const read=(sh,a)=>rg(sh,a).values[0][0];
console.log(rg(s,'B7:I7').values,rg(s,'B19:I19').values,rg(t,'F9:F23').values);
let tests=[];
function check(label,address,expected){
  const value=read(s,address);
  tests.push({label,address,expected,value});
  assert.equal(value,expected,label+' '+address+' got '+value+' wanted '+expected);
}
check('Original report','B7',1624);
check('Net sales','E7',1194);
check('Overstatement','F7',430);
check('Reconciled','I7','All match');
check('Refund day','F16',-40);
for(let i=12;i<=18;i++)check('Register','F'+i,register[i-12]);
for(const [cell,inputValue] of [['E9',null],['B9',102],['C9',date(14)],['C9',date(6)],['E9',-1],['E9',1.002],['D9','Void']]){
  const old=read(t,cell);
  if(inputValue===null)rg(t,cell).clear({applyTo:'contents'});else v(t,cell,inputValue);
  wb.recalculate();check('Bad input '+cell+' = '+inputValue,'E7','n.a.');check('Hold on bad source','I7','On hold');
  v(t,cell,old);wb.recalculate();check('Restored '+cell,'E7',1194);
}
v(t,'E9',0);wb.recalculate();check('Zero sale','E7',954);check('Variance','I7','Review');
v(t,'E9',240);rg(s,'G18').clear({applyTo:'contents'});wb.recalculate();check('Register absent','I18','Need register');check('No variance total','H19','n.a.');
v(s,'G18',169);rg(t,'B23:E23').values=[[115,date(13),'Refund',19]];wb.recalculate();
check('Added refund','E7',1175);check('New mismatch','H18',-19);
v(s,'G18',150);wb.recalculate();check('New register','I7','All match');
v(s,'G18',151);v(s,'G17',274);wb.recalculate();check('Opposing errors','H19',0);check('Review days','I7','Review');
console.log(tests.length+' matched');
await fs.writeFile(path.join(root,'SampleChecks.json'),JSON.stringify({tests,errors:errors.ndjson},null,2)+'\n');
