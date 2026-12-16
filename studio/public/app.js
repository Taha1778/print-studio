const $=s=>document.querySelector(s), esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));let state=null,selected=0;
async function req(url,opts={}){const r=await fetch(url,{cache:'no-store',headers:{'Content-Type':'application/json'},...opts});const d=await r.json();if(!r.ok){const e=Error(d.error||'Request failed');e.safeToRetry=d.safeToRetry===true;throw e;}return d}
function money(x){if(x==null||x==='')return '—';let n=Number(String(x).replace(/,/g,''));return Number.isFinite(n)?new Intl.NumberFormat('en-US',{maximumFractionDigits:0}).format(n)+' EGP':esc(x)}
function draw(){
 if(page==='assistant'||page==='settings')return;
 if(page==='equity')return drawEquity();
 if(page==='charts'||page==='overview'){
  drawTrend();drawInsights();
  if(page==='charts')return;
  const ms=state.metrics||{};const items=[['Cash balance',ms.Cash],['Revenue',ms.Revenue],['Net profit',ms['Net profit']],['Owed to you',ms.Receivables],['You owe',ms.Payables],['Gross profit',ms['Gross profit']],['Stock value',ms.Inventory]];$('#metrics').innerHTML=items.map((x,i)=>`<div class="metric"><span>${esc(x[0])}</span><strong>${money(x[1])}</strong></div>`).join('');
  return;
 }
 const sheets=state.sheets||[];if(!sheets.length){$('#sheets').innerHTML='<span class="empty small">No workbook tables found.</span>';return}const allowed=pages[page].tables;
const indices=allowed?allowed.map(name=>sheets.findIndex(sheet=>sheet.name===name)).filter(i=>i>=0):sheets.map((_,i)=>i);
if(!indices.includes(selected))selected=indices[0]??0;
$('#sheets').innerHTML='<span class="sheet-glass" aria-hidden="true"></span>'+indices.map(i=>{const s=sheets[i];return`<button class="${i===selected?'selected':''}" data-i="${i}" aria-pressed="${i===selected}">${esc(s.name)}</button>`}).join('');document.querySelectorAll('.sheet-tabs button').forEach(b=>b.onclick=()=>{if(+b.dataset.i===selected)return;selected=+b.dataset.i;const glass=$('#sheets .sheet-glass'),previous=glass?.getBoundingClientRect();document.querySelectorAll(".sheet-tabs button").forEach(tab=>{const active=tab===b;tab.classList.toggle("selected",active);tab.setAttribute("aria-pressed",String(active))});revealSheetTab(b);drawTable();positionSheetGlass(false,previous);const area=$('.table-wrap');area.classList.remove('table-switch-enter');void area.offsetWidth;area.classList.add('table-switch-enter')});positionSheetGlass(true);drawTable();requestAnimationFrame(fitLedgerViewport);}
let tablePage=0, sortColumn=-1, sortDirection=1, lastTable='';
function drawTable(){
 const sheet=state.sheets[selected]; if(!sheet)return;
 if(lastTable!==sheet.name){$('#record-search').value='';tablePage=0;sortColumn=-1;lastTable=sheet.name}
 $('#add-row').disabled=!sheet.editable;$('#add-row').hidden=!sheet.editable;$('#ledger-title').textContent=sheet.name;
 const query=$('#record-search').value.trim().toLowerCase(), headers=(sheet.headers||[]).filter(h=>!(sheet.name==='Income Statement'&&h.trim().toLowerCase()==='basis'));
 let rows=(sheet.rows||[]).filter(row=>!query||Object.values(row).some(v=>String(v??'').toLowerCase().includes(query)));
 const value=(row,i)=>Array.isArray(row)?row[sheet.headers.indexOf(headers[i])]:row[headers[i]];
 if(sortColumn>=0)rows.sort((a,b)=>{
  const av=value(a,sortColumn),bv=value(b,sortColumn);
  if(av==null||av==='')return bv==null||bv===''?0:1;
  if(bv==null||bv==='')return -1;
  return sortDirection*(typeof av==='number'&&typeof bv==='number'?av-bv:String(av).localeCompare(String(bv),undefined,{numeric:true}));
 });
 const size=Number($('#page-size').value),pages=Math.max(1,Math.ceil(rows.length/size));tablePage=Math.min(tablePage,pages-1);
 $('#record-count').textContent=rows.length+' '+(rows.length===1?'record':'records');$('#clear-search').hidden=!query;
 $('#table-caption').textContent=sheet.name;
 $('#thead').innerHTML='<tr>'+headers.map((h,i)=>`<th scope="col" class="${rows.some(row=>typeof value(row,i)==='number')?'numeric':''}" aria-sort="${sortColumn===i?(sortDirection===1?'ascending':'descending'):'none'}"><button type="button" data-sort="${i}">${esc(h)}<span class="sort-mark" aria-hidden="true">${sortColumn===i?`<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="${sortDirection===1?'M8 13V3m-4 4 4-4 4 4':'M8 3v10m-4-4 4 4 4-4'}"/></svg>`:''}</span></button></th>`).join('')+'</tr>';
 $('#tbody').innerHTML=rows.slice(tablePage*size,(tablePage+1)*size).map((row,rowIndex)=>'<tr>'+headers.map((h,i)=>{const v=value(row,i);return `<td class="${typeof v==='number'?'numeric':''}" title="${esc(v)}">${i===0?`<button class="record-open" type="button" data-row="${rowIndex}" aria-label="Open record ${esc(v??rowIndex+1)}">${esc(v??'View record')}<span aria-hidden="true">↗</span></button>`:v==null||v===''?'<span class="cell-empty">—</span>':esc(typeof v==='number'?new Intl.NumberFormat('en-US',{maximumFractionDigits:4}).format(v):v)}</td>`}).join('')+'</tr>').join('')||`<tr><td colspan="${headers.length||1}" class="table-empty">${query?'No matching records. Try another search.':'No records to show yet.'}${!query&&sheet.editable?'<br><button id="empty-add" class="soft" type="button">Add a record</button>':''}</td></tr>`;
 $('#tbody').querySelectorAll('[data-row]').forEach(button=>button.onclick=()=>{
  const row=rows[tablePage*size+Number(button.dataset.row)];
  $('#record-detail-title').textContent=sheet.name;
  $('#record-detail-fields').innerHTML=headers.map((h,i)=>`<div><dt>${esc(h)}</dt><dd>${esc(value(row,i)??'—')}</dd></div>`).join('');
  $('#record-detail').showModal();
 });
 requestAnimationFrame(updateTableScrollHint);
 $('#page-summary').textContent=rows.length?`${tablePage*size+1}–${Math.min((tablePage+1)*size,rows.length)} of ${rows.length}`:'0 records';
 $('#previous-page').disabled=tablePage===0;$('#next-page').disabled=tablePage>=pages-1;
 $('#empty-add')?.addEventListener('click',()=>openEntry(selected));
 $('#thead').querySelectorAll('button').forEach(button=>button.onclick=()=>{const col=Number(button.dataset.sort);sortDirection=sortColumn===col?-sortDirection:1;sortColumn=col;tablePage=0;drawTable();$('#thead button[data-sort="'+col+'"]').focus({preventScroll:true})});
}
function updateTableScrollHint(){const wrap=$('.table-wrap'),hint=$('#table-scroll-hint');if(wrap&&hint)hint.hidden=wrap.scrollWidth<=wrap.clientWidth+2}
let selectedTrendMonth='all';
function drawTrend(){
 const rows=state.trend||[], values=rows.flatMap(r=>r.slice(1)).filter(Number.isFinite);
 $('.chart-controls').hidden=!values.length;
 if(!values.length){$('#chart').innerHTML='<div class="empty">No monthly figures available yet.</div>';return}
 const monthLabel=(value,withYear=false)=>{const date=new Date(typeof value==='number'?(value-25569)*86400000:value);return isNaN(date)||value==null?'':date.toLocaleDateString('en',withYear?{month:'short',year:'numeric',timeZone:'UTC'}:{month:'short',timeZone:'UTC'})};
 if(selectedTrendMonth!=='all'&&!rows.some((r,i)=>r[0]!=null&&String(i)===selectedTrendMonth))selectedTrendMonth='all';
 const monthMenu=$('#chart-month-menu'),monthTrigger=$('#chart-month-trigger');
 if(monthMenu&&monthTrigger){
  const choices=[['all','All months'],...rows.flatMap((r,i)=>r[0]==null?[]:[[String(i),monthLabel(r[0],true)]])];
  monthMenu.innerHTML=choices.map(([value,label])=>`<button type="button" role="option" class="month-option" data-month="${esc(value)}" aria-selected="${value===selectedTrendMonth}" tabindex="-1">${esc(label)}</button>`).join('');
  monthTrigger.innerHTML=`${esc(choices.find(([value])=>value===selectedTrendMonth)?.[1]||'All months')} <span aria-hidden="true">⌄</span>`;
 }
 const focused=selectedTrendMonth==='all'?-1:Number(selectedTrendMonth);
 const low=Math.min(0,...values),high=Math.max(0,...values),x=i=>32+i*616/Math.max(1,rows.length-1),y=v=>145-(v-low)/(high-low||1)*120;
 const lines=[1,2].map((column,i)=>{
   let path='',started=false;
   rows.forEach((row,j)=>{if(!Number.isFinite(row[column])){started=false;return}path+=(started?'L':'M')+x(j)+' '+y(row[column])+' ';started=true});
   return '<path d="'+path+'" fill="none" stroke="'+['#fff','#aaa'][i]+'" stroke-width="3" stroke-dasharray="'+(i?'10 6':'none')+'"/>';
 });
 $('#chart').innerHTML='<svg viewBox="0 0 680 175" role="img" aria-label="Monthly revenue and net profit in EGP"><line x1="32" x2="648" y1="'+y(0)+'" y2="'+y(0)+'" stroke="#555"/>'+lines.join('')+rows.flatMap((r,i)=>[1,2].filter(c=>Number.isFinite(r[c])).map(c=>'<circle cx="'+x(i)+'" cy="'+y(r[c])+'" r="'+(i===focused?6:4)+'" opacity="'+(focused<0||i===focused?1:.28)+'" fill="'+(c===1?'#fff':'#aaa')+'"><title>'+esc(monthLabel(r[0]))+' · '+(c===1?'Revenue':'Net profit')+': '+money(r[c])+'</title></circle>')).join('')+rows.map((r,i)=>i%2&&rows.length>7?'':'<text x="'+x(i)+'" y="169" text-anchor="middle" fill="'+(i===focused?'#fff':'#ccc')+'" font-size="20">'+monthLabel(r[0])+'</text>').join('')+'</svg>';
 const amounts=rows.filter((r,i)=>r[0]!=null&&(focused<0||i===focused)).map(r=>'<div><strong>'+esc(monthLabel(r[0],true))+'</strong> Revenue '+money(r[1])+' · Net profit '+money(r[2])+'</div>').join('');
 $('#chart').insertAdjacentHTML('beforeend',focused<0?'<details><summary>Monthly figures</summary>'+amounts+'</details>':'<div role="status">'+amounts+'</div>');
}
function setTrendMonth(value){selectedTrendMonth=value;drawTrend();closeMonthPicker(true)}
function closeMonthPicker(returnFocus=false){const trigger=$('#chart-month-trigger'),menu=$('#chart-month-menu');if(!trigger||!menu)return;menu.hidden=true;trigger.setAttribute('aria-expanded','false');if(returnFocus)trigger.focus()}
function openMonthPicker(){const trigger=$('#chart-month-trigger'),menu=$('#chart-month-menu');if(!trigger||!menu)return;menu.hidden=false;trigger.setAttribute('aria-expanded','true');const selected=menu.querySelector('[aria-selected="true"]');(selected||menu.querySelector('[role="option"]'))?.focus()}
$('#chart-month-trigger')?.addEventListener('click',()=>$('#chart-month-trigger').getAttribute('aria-expanded')==='true'?closeMonthPicker():openMonthPicker());
$('#chart-month-trigger')?.addEventListener('keydown',event=>{if(event.key==='ArrowDown'||event.key==='ArrowUp'){event.preventDefault();openMonthPicker()}else if(event.key==='Escape')closeMonthPicker()});
$('#chart-month-menu')?.addEventListener('click',event=>{const option=event.target.closest('[role="option"]');if(option)setTrendMonth(option.dataset.month)});
$('#chart-month-menu')?.addEventListener('focusout',()=>setTimeout(()=>{if(!$('#chart-month-menu')?.contains(document.activeElement))closeMonthPicker()},0));
$('#chart-month-menu')?.addEventListener('keydown',event=>{
 const options=[...$('#chart-month-menu').querySelectorAll('[role="option"]')],current=options.indexOf(document.activeElement);let next;
 if(event.key==='ArrowDown')next=(current+1)%options.length;else if(event.key==='ArrowUp')next=(current-1+options.length)%options.length;else if(event.key==='Home')next=0;else if(event.key==='End')next=options.length-1;
 if(next!==undefined){event.preventDefault();options[next]?.focus()}else if(event.key==='Enter'||event.key===' '){event.preventDefault();document.activeElement.click()}else if(event.key==='Escape'){event.preventDefault();closeMonthPicker(true)}
});
document.addEventListener('pointerdown',event=>{if(!event.target.closest('.month-picker'))closeMonthPicker()});
function drawEquity(){let s=(state.sheets||[]).find(x=>x.name==='Capital & Loans');if(!s){$('#equity-list').innerHTML='<div class="empty small">Equity schedule will appear when connected.</div>';return}let hs=s.headers||[];$('#equity-list').innerHTML=(s.rows||[]).slice(-3).map(row=>`<div class="eqrow"><span>${esc(Array.isArray(row)?row[1]:row[hs[1]])}</span><b>${money(Array.isArray(row)?row[4]:row[hs[4]])}</b></div>`).join('')||'<div class="empty small">No equity entries yet.</div>';$('#equity-total').textContent=money(state.sheets.find(x=>x.name==='Equity Statement')?.rows.find(r=>/equity.*end|closing equity/i.test(r[0]))?.[1]);}
let refreshAfterResume=false;
window.addEventListener('app:resume',()=>{if($('#connection').disabled){refreshAfterResume=true;}else{refresh();}});
async function refresh(){
 const button=$('#connection'),records=$('#records-state');
 if(button.disabled)return;
 button.disabled=true;
 button.setAttribute('aria-busy','true');
 records.textContent=state?'Refreshing…':'Connecting…';
 try{
  const firstLoad=!state;
  state=await req('/api/state');
  if(firstLoad&&pages[page]?.tables){
   const first=pages[page].tables[0];selected=Math.max(0,state.sheets.findIndex(sheet=>sheet.name===first));
  }
  if(!conversationBusy)$('#ai-status').textContent=state.assistantConfigured?'Ready':'Assistant unavailable';
  $('#ask').disabled=conversationBusy||!state.assistantConfigured;
  for(const shortcut of document.querySelectorAll('[data-entry]')){
   const index=state.sheets.findIndex(sheet=>sheet.name===shortcut.dataset.entry&&sheet.editable);
   shortcut.disabled=index<0;
   shortcut.onclick=()=>openEntry(index);
  }
  records.textContent='Records connected';
  records.dataset.state='ok';
  $('#offline-notice').hidden=true;
  draw();
 }catch(e){
  records.textContent=state?'Offline — showing cached records':'Offline — no records loaded';
  records.dataset.state='error';
  $('#offline-message').textContent=records.textContent;
  $('#offline-notice').hidden=page==='settings';
  toast(e.message);
 }finally{
  $('#loading').hidden=true;button.disabled=false;button.removeAttribute('aria-busy');
  if(refreshAfterResume){refreshAfterResume=false;refresh()}
 }
}
function toast(m){const t=$('#toast');t.textContent=m;t.classList.add('show');setTimeout(()=>t.classList.remove('show'),2600)}
function fieldType(label){
 if(/\bdate\b/i.test(label))return 'type="date"';
 if(/\b(egp|amount|grams?|quantity|price|cost|vat|minutes|hours)\b/i.test(label)&&!/\b(id|category|type|description)\b/i.test(label))return 'inputmode="decimal"';
 if(/\b(id|reference|sku)\b/i.test(label))return 'autocorrect="off" autocapitalize="none" spellcheck="false"';
 return '';
}
function openEntry(index=selected,values={}){let s=state?.sheets[index];if(!s?.editable)return;$('#entry-form').dataset.sheet=s.name;$('#form-title').textContent=`Add to ${s.name}`;let fields=s.fields||[];const help=['Sales','Costs & Bills','Receipts','Supplier Payments'].includes(s.name)?'<p class="sub field-help">New customer or supplier? Enter the name as you know it. For linked invoice or bill records, use the exact ID.</p>':'';$('#fields').innerHTML=help+fields.map((f,i)=>`<div class="field ${fields.length<3?'wide':''}"><label for="entry-field-${i}">${esc(f)}</label><input id="entry-field-${i}" name="${esc(f)}"  value="${esc(values[f]??'')}" ${fieldType(f)} ${i===0?'required':''}></div>`).join('');$('#entry-error').hidden=true;$('#entry-dialog').showModal()}
$('#entry-form').onsubmit=async e=>{
 if(e.submitter?.id!=='save-entry')return;e.preventDefault();
 const button=$('#save-entry');if(button.disabled)return;
 const values=Object.fromEntries(new FormData(e.currentTarget).entries()),sheet=e.currentTarget.dataset.sheet;
 button.disabled=true;button.textContent='Saving…';$('#entry-error').hidden=true;
 try{await req('/api/entry',{method:'POST',body:JSON.stringify({sheet,values})});$('#entry-dialog').close();toast('Entry saved');await refresh()}
 catch(err){$('#entry-error').textContent=err.message;$('#entry-error').hidden=false;$('#entry-error').focus()}
 finally{button.disabled=false;button.textContent='Save entry'}
};
$('#add-row').onclick=()=>openEntry(selected);$('#add-equity').onclick=()=>{let i=(state?.sheets||[]).findIndex(s=>s.name==='Capital & Loans');if(i>=0)openEntry(i);else toast('No equity schedule in this workbook')};$('#connection').onclick=refresh;
$('#add-filament').onclick=()=>{const d=new Date();d.setMinutes(d.getMinutes()-d.getTimezoneOffset());$('#filament-date').value=d.toISOString().slice(0,10);$('#filament-form').reset();$('#filament-date').value=d.toISOString().slice(0,10);$('#filament-error').hidden=true;$('#filament-dialog').showModal()};
$('#filament-form').onsubmit=async e=>{if(e.submitter?.id!=='save-filament')return;e.preventDefault();const values=Object.fromEntries(new FormData(e.currentTarget).entries());$('#save-filament').disabled=true;try{await req('/api/filament',{method:'POST',body:JSON.stringify(values)});$('#filament-dialog').close();selected=state.sheets.findIndex(s=>s.name==='Filament stock');toast('Filament added to stock');await refresh()}catch(err){$('#filament-error').hidden=false;$('#filament-error').textContent=err.message;$('#filament-error').focus()}finally{$('#save-filament').disabled=false}};
let aiConversation=[],conversationAction=null,conversationBusy=false,confirmationToken=null;
function setAiFeedback(message,kind=''){
 const feedback=$('#ai-feedback');feedback.textContent=message;feedback.className='ai-feedback '+kind;feedback.hidden=!message;
}
$('#resume-chat').onclick=()=>openAssistant();
function viewSavedTable(name){
 leaveAssistant();location.hash='#ledger';
 setTimeout(()=>{selected=state.sheets.findIndex(sheet=>sheet.name===name);if(selected>=0){$('#record-search').value='';draw();}},0);
}
function addChatMessage(role,message){
 const item=document.createElement('div');item.className=`chat-message ${role}`;
 const who=document.createElement('span');who.className='chat-who';who.textContent=role==='user'?'You':role==='assistant'?'Antigravity':'Status';
 const text=document.createElement('p');text.className='chat-text';text.textContent=message;
 item.append(who,text);$('#chat-log').append(item);$('#review-dialog').scrollTop=$('#review-dialog').scrollHeight;return item;
}
function addSavedSummary(result){
 const card=document.createElement('article');card.className='save-summary';
 const title=document.createElement('h3');title.textContent='✓ Transaction saved';card.append(title);
 const subtitle=document.createElement('p');subtitle.textContent='Here’s what changed in your records.';card.append(subtitle);
 const changes=Array.isArray(result.changes)&&result.changes.length?result.changes:[{sheet:result.sheet,row:result.row,fields:Object.entries(result.values||{}).map(([name,after])=>({name,after}))}];
 for(const change of changes){
  const section=document.createElement('section');section.className='saved-table';
  const heading=document.createElement('h4');heading.textContent=change.sheet;section.append(heading);
  const action=document.createElement('p');action.className='saved-table-action';action.textContent=`1 entry added · Row ${change.row}`;section.append(action);
  const fields=document.createElement('dl');
  for(const field of change.fields||[]){const label=document.createElement('dt');label.textContent=field.name;const value=document.createElement('dd');value.textContent=String(field.after??'—');fields.append(label,value)}
  section.append(fields);card.append(section);
 }

 if(result.related_step){const next=document.createElement('p');next.className='saved-next-step';next.textContent='Next step: '+result.related_step;card.append(next)}
 $('#chat-log').append(card);card.scrollIntoView({block:'nearest',behavior:'smooth'});
}
function showConversationAction(){
 if(conversationAction!=='open_filament_form')return;
 const button=document.createElement('button');button.type='button';button.className='soft chat-guided-action';button.textContent='Open Add new filament';
 button.addEventListener('click',()=>{leaveAssistant();location.hash='#filament';setTimeout(()=>$('#add-filament').click(),80)});
 $('#chat-log').append(button);
}
function setConversationBusy(busy){
 conversationBusy=busy;$('#new-chat').disabled=busy;const button=$('#chat-send');button.disabled=busy;button.classList.toggle('is-loading',busy);button.setAttribute('aria-busy',String(busy));
 button.setAttribute('aria-label',busy?'Waiting for reply':'Send message');$('#chat-reply').readOnly=busy;$('#ask').disabled=busy||!state?.assistantConfigured;
}
function pendingReply(){
 const item=addChatMessage('assistant',''),text=item.querySelector('.chat-text'),dialog=$('#review-dialog');
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 item.setAttribute('aria-busy','true');
 function render(value){
  const follow=dialog.scrollHeight-dialog.scrollTop-dialog.clientHeight<48;
  if(value)text.textContent=value;
  else text.innerHTML='<span class="chat-typing" role="status" aria-label="Antigravity is typing"><i></i><i></i><i></i></span>';
  if(follow)dialog.scrollTop=dialog.scrollHeight;
 }
 render('');
 // Smooth bursts of words, without building a backlog behind a fast model.
 let target='',shown='',timer;
 function advance(){
  const words=target.slice(shown.length).match(/\s*\S+\s*|\s+$/gu)||[];
  shown+=words.slice(0,Math.ceil(words.length/8)).join('');
  render(shown);
  timer=shown===target?null:setTimeout(advance,30);
 }
 function update(value){
  if(!value.startsWith(shown)||reduced.matches||!value){
   clearTimeout(timer);timer=null;shown=value;render(value);
  }
  target=value;
  if(!timer&&shown!==target)advance();
 }
 return {
  update,
  async finish(value){
   update(value);
   while(timer)await new Promise(resolve=>setTimeout(resolve,30));
   item.removeAttribute('aria-busy');
  },
  remove(){clearTimeout(timer);item.remove()}
 };
}
async function requestReply(preview){
 const response=await fetch('/api/assistant',{
  method:'POST',headers:{'Content-Type':'application/json',Accept:'text/event-stream'},
  body:JSON.stringify({conversation:aiConversation,confirmationToken}),signal:AbortSignal.timeout(150000)
 });
 function check(data){
  if(!response.ok||data.error){
   const error=Error(data.error||'Request failed');error.safeToRetry=data.safeToRetry===true;throw error;
  }
  return data;
 }
 if(!response.headers.get('Content-Type')?.includes('text/event-stream'))return check(await response.json());
 const reader=response.body.getReader(),decoder=new TextDecoder();
 let buffer='';
 try{
  while(true){
   const {value,done}=await reader.read();
   if(done)throw Error('The reply was interrupted.');
   buffer+=decoder.decode(value,{stream:true});
   const lines=buffer.split('\n');buffer=lines.pop();
   for(const line of lines){
    if(!line.startsWith('data:'))continue;
    const event=check(JSON.parse(line.slice(5)));
    if(typeof event.preview==='string')preview(event.preview);
    if(event.result)return event.result;
   }
  }
 }finally{reader.cancel().catch(()=>{})}
}
async function askInConversation(){
 setConversationBusy(true);$('#ai-status').textContent='The assistant is responding in chat';
 const pending=pendingReply();
 try{
  const result=await requestReply(pending.update);
  if(typeof result.clarification==='string'){
   await pending.finish(result.clarification);
   confirmationToken=result.confirmationToken||null;aiConversation.push({role:'assistant',content:result.clarification});conversationAction=result.action||null;
   showConversationAction();$('#ai-status').textContent=result.draftOnly?'Reply ready':'The assistant needs another detail';$('#chat-reply').placeholder='Answer the assistant…';
   return;
  }
  if(!result.saved||!Number.isInteger(result.row))throw Error('The workbook did not confirm the save. Check your records before starting this entry again.');
  pending.remove();confirmationToken=null;addSavedSummary(result);
  const view=document.createElement('button');view.type='button';view.className='soft';view.textContent='View saved table';view.onclick=()=>viewSavedTable(result.sheet);$('#chat-log').append(view);
  if(result.related_step){const next=document.createElement('button');next.type='button';next.className='soft';next.textContent='Draft the next step';next.onclick=()=>{leaveAssistant();$('#prompt').value=result.related_step;beginConversation()};$('#chat-log').append(next)}$('#chat-composer').hidden=true;$('#draft-intro').textContent='This entry was saved to your records.';
  $('#prompt').value='';$('#ai-status').textContent='Saved to your records';setAiFeedback(`Saved to ${result.sheet}, row ${result.row}.`,'success');refresh();
 }catch(error){
  pending.remove();
  const message=error.name==='TimeoutError'?'The assistant took too long to respond. Check the records before retrying in case the entry was saved.':error.message||'The assistant could not complete this entry.';
  addChatMessage('status',error.safeToRetry?message:`${message} Close this conversation and check the workbook before starting again.`);$('#chat-composer').hidden=true;$('#ai-status').textContent=error.safeToRetry?'No entry saved — you can retry':'Could not confirm the result';setAiFeedback(message,'error');
  if(error.safeToRetry){const retry=document.createElement('button');retry.type='button';retry.className='soft';retry.textContent='Retry this request';retry.onclick=()=>{retry.remove();$('#chat-composer').hidden=false;fitComposer();askInConversation()};$('#chat-log').append(retry)}
 }finally{setConversationBusy(false);if(!$('#chat-composer').hidden&&page==='assistant')$('#chat-reply').focus({preventScroll:true})}
}
function beginConversation(){
 const message=$('#prompt').value.trim();
 if(!message){setAiFeedback('Describe the transaction first, then choose Draft entry.','error');$('#prompt').focus();return}
 if($('#ask').disabled||!state?.assistantConfigured)return;
 setAiFeedback('');confirmationToken=null;$('#resume-chat').hidden=false;aiConversation=[{role:'user',content:message}];conversationAction=null;$('#chat-log').replaceChildren();$('#chat-composer').hidden=false;$('#chat-reply').value='';fitComposer();$('#chat-reply').placeholder='Type your answer…';
 $('#review-title').textContent='Transaction assistant';$('#draft-intro').textContent='I’ll keep asking until I have enough information to save the entry.';
 addChatMessage('user',message);openAssistant();askInConversation();
}
function sendConversationReply(){
 const message=$('#chat-reply').value.trim();if(conversationBusy)return;if(!state?.assistantConfigured){toast(state?'Assistant unavailable. Use Records for manual entry.':'Still connecting. Try again shortly.');return;}if(!message){$('#chat-reply').focus();return;}
 if(!aiConversation.length){$('#prompt').value=message;beginConversation();return;}
 conversationAction=null;$('.chat-guided-action')?.remove();aiConversation.push({role:'user',content:message});addChatMessage('user',message);$('#chat-reply').value='';fitComposer();askInConversation();
}
$('#ask').onclick=beginConversation;$('#chat-send').onclick=sendConversationReply;
const composerField=$('#chat-reply');
function fitComposer(){
 composerField.style.height='auto';
 composerField.style.height=Math.max(44,composerField.scrollHeight)+'px';
}
composerField.addEventListener('input',fitComposer);
window.addEventListener('resize',fitComposer);
composerField.addEventListener('keydown',event=>{if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing){event.preventDefault();sendConversationReply()}});
function openAssistant(){location.hash='#assistant';if(page!=='assistant')route(true);fitComposer();$('#review-dialog').hidden=false;$('#chat-welcome').hidden=true;}
function leaveAssistant(){location.hash='#overview';}
function resetConversation(){
 if(conversationBusy)return;
 aiConversation=[];confirmationToken=null;conversationAction=null;$('#chat-log').replaceChildren();$('#review-dialog').hidden=true;$('#chat-welcome').hidden=false;$('#chat-composer').hidden=false;$('#chat-reply').value='';fitComposer();$('#chat-reply').placeholder='Message Antigravity…';$('#resume-chat').hidden=true;$('#chat-reply').focus();
}
$('#new-chat').onclick=resetConversation;

// Closing keeps the conversation and any pending result available through Resume chat.
$('#prompt').addEventListener('input',()=>{if($('#ai-feedback').classList.contains('error'))setAiFeedback('')});
$('#prompt').addEventListener('keydown',event=>{if((event.ctrlKey||event.metaKey)&&event.key==='Enter'){event.preventDefault();beginConversation()}});



const pages = {
 settings: {title:'Settings',help:''},
 assistant: {title:'Antigravity', help:'Your AI assistant'},
 overview: {title:'Overview', help:''},
 charts: {title:'Charts', help:''},
 filament: {title:'Filament inventory', help:'Check stock and record material use.', tables:['Filament stock','Filament Inventory']},
 suppliers: {title:'Supplier dues', help:'Review bills, payments and what you owe.', tables:['AP Aging','Costs & Bills','Supplier Payments']},
 income: {title:'Money in', help:'Review earned income, cash receipts and unpaid customer invoices.', tables:['Income Statement','Sales','Receipts','AR Aging']},
 orders: {title:'Orders & IDs', help:'Find jobs, invoice IDs and customer records.', tables:['Job Costing','Sales','Receipts']},
 ledger: {title:'Records', help:'', tables:null},
 equity: {title:'Owner equity', help:'Contributions, draws and earnings'}
};
let page;
const rail = $('.rail');
const nav = $('#page-nav');
const links = [...nav.querySelectorAll('a')];
const mobileMore = $('#mobile-more');
const mobileMoreMenu = $('#mobile-more-menu');
const mobileMoreHashes = new Set(['#filament','#suppliers','#income','#orders','#equity']);
for (const link of links.filter(item=>mobileMoreHashes.has(item.hash))) {
 const item=link.cloneNode(true);
 item.removeAttribute('aria-current');

 mobileMoreMenu.append(item);
}
function closeMobileMore(){mobileMoreMenu.hidden=true;mobileMore.setAttribute('aria-expanded','false')}
mobileMore.addEventListener('click',()=>{
 const open=mobileMoreMenu.hidden;
 mobileMoreMenu.hidden=!open;
 mobileMore.setAttribute('aria-expanded',String(open));
});
mobileMoreMenu.addEventListener('click',event=>{if(event.target.closest('a'))closeMobileMore()});
document.addEventListener('click',event=>{if(!event.target.closest('#mobile-more, #mobile-more-menu'))closeMobileMore()});
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&!mobileMoreMenu.hidden){closeMobileMore();mobileMore.focus()}});
function positionGlass(){
 const active=links.find(link=>link.getAttribute('aria-current')==='page');
 nav.querySelector('.rail-glass').hidden=!active;
 if (!active) return;
 nav.style.setProperty('--active-y',active.offsetTop+'px');
 nav.style.setProperty('--active-x',active.offsetLeft+'px');
 nav.style.setProperty('--active-width',active.offsetWidth+'px');
 nav.style.setProperty('--active-height',active.offsetHeight+'px');
}
function positionSheetGlass(reset=false,fromRect=null){
 const strip=$('#sheets'),active=strip?.querySelector('button.selected'),glass=strip?.querySelector('.sheet-glass');
 if(!strip||!active||!glass||!strip.clientWidth)return;
 const running=glass.getAnimations().some(animation=>animation.playState==='running');
 if(!reset&&!fromRect&&running)return;
 const bounds=strip.getBoundingClientRect();
 const target={x:active.offsetLeft,y:active.offsetTop,width:active.offsetWidth,height:active.offsetHeight};
 const animate=!!fromRect&&!reset&&!matchMedia('(prefers-reduced-motion: reduce)').matches&&target.width>0&&target.height>0;
 glass.getAnimations().forEach(animation=>animation.cancel());
 glass.style.setProperty('--tab-x',target.x+'px');
 glass.style.setProperty('--tab-y',target.y+'px');
 glass.style.setProperty('--tab-width',target.width+'px');
 glass.style.setProperty('--tab-height',target.height+'px');
 if(!glass.classList.contains('is-positioned'))glass.classList.add('is-positioned');
 if(animate){
  const startX=fromRect.left-bounds.left+strip.scrollLeft-strip.clientLeft;
  const startY=fromRect.top-bounds.top+strip.scrollTop-strip.clientTop;
  const startScaleX=fromRect.width/target.width,startScaleY=fromRect.height/target.height;
  glass.animate([
   {transform:`translate3d(${startX}px,${startY}px,0) scale(${startScaleX},${startScaleY})`},
   {transform:`translate3d(${target.x}px,${target.y}px,0) scale(1,1)`}
  ],{duration:240,easing:'cubic-bezier(.22,1,.36,1)'});
 }
}

function revealSheetTab(button){
 const strip=$('#sheets'),left=button.offsetLeft,right=left+button.offsetWidth;
 if(left<strip.scrollLeft)strip.scrollLeft=left;
 else if(right>strip.scrollLeft+strip.clientWidth)strip.scrollLeft=right-strip.clientWidth;
 requestAnimationFrame(()=>positionSheetGlass());
}
function route(focus=false){
 const key=location.hash.slice(1);
 page=Object.hasOwn(pages,key)?key:'overview';
 const current=pages[page];
 if(document.activeElement?.matches('input,textarea,select'))document.activeElement.blur();
 document.body.dataset.page=page;
 $('#loading').hidden=!!state||page==='settings'||$('#records-state').dataset.state==='error';
 document.title=current.title+' · Printing Dot';
 const ledger=Object.hasOwn(current,'tables');
 $('#page-title').textContent=current.title;
 $('#page-sub').textContent=current.help;$('#page-sub').hidden=!current.help||page==='assistant';
 $('#settings-page').hidden=page!=='settings';
 $('#settings-link').hidden=page==='settings';
 $('#settings-back').hidden=page!=='settings';
 if(page!=='settings')$('#settings-back').hash=page;
 $('#new-chat').hidden=page!=='assistant';
 $('#order-tracker').hidden=page==='assistant'||page==='settings';
 $('#offline-notice').hidden=page==='settings'||$('#records-state').dataset.state!=='error';
 if(page==='settings')window.dispatchEvent(new Event('settings:open'));
 $('#shortcuts').hidden=$('#assistant').hidden=$('#metrics').hidden=page!=='overview';
 $('#assistant-page').hidden=page!=='assistant';document.body.classList.toggle('chat-page',page==='assistant');
 $('#report-grid').hidden=!['overview','charts','equity'].includes(page);
 $('#insights').hidden=!['overview','charts'].includes(page);
 $('.trend').hidden=!['overview','charts'].includes(page);
 $('#equity').hidden=page!=='equity';
 $('#ledger').hidden=!ledger;
 $('#ledger-title').textContent=page==='ledger'?'Ledgers and reports':'Workbook records';

 $('#missing-record-help').hidden=page!=='filament';
 $('#record-search').value='';
 links.forEach(link=>link.hash==='#'+page?link.setAttribute('aria-current','page'):link.removeAttribute('aria-current'));
 const isMorePage=mobileMoreHashes.has('#'+page);
 mobileMore.classList.toggle('active',isMorePage);
 if(isMorePage)mobileMore.setAttribute('aria-current','page');else mobileMore.removeAttribute('aria-current');
 mobileMoreMenu.querySelectorAll('a').forEach(link=>link.hash==='#'+page?link.setAttribute('aria-current','page'):link.removeAttribute('aria-current'));
 closeMobileMore();
 const active=links.find(link=>link.hash==='#'+page);
 if (matchMedia('(max-width: 650px)').matches) active?.scrollIntoView({block:'nearest',inline:'nearest'});
 positionGlass();
 if(state){
   const first=current.tables?.[0];
   selected=first?Math.max(0,state.sheets.findIndex(sheet=>sheet.name===first)):0;
   draw();
 }
 for(const section of document.querySelectorAll('main > section:not([hidden])')){
   section.classList.remove('page-enter');
   void section.offsetWidth;
   section.classList.add('page-enter');
 }
 if(focus){window.scrollTo(0,0);if(!document.activeElement?.matches('textarea,input,select'))$('#page-title').focus({preventScroll:true});}requestAnimationFrame(fitLedgerViewport);
}
$('#record-search').addEventListener('input',()=>{tablePage=0;if(state)drawTable()});
$('#clear-search').onclick=()=>{$('#record-search').value='';tablePage=0;if(state)drawTable();$('#record-search').focus()};

new ResizeObserver(positionGlass).observe(rail);
new ResizeObserver(positionSheetGlass).observe($('#sheets'));
$('#sheets').addEventListener('scroll',()=>positionSheetGlass(),{passive:true});
function fitLedgerViewport(){
 const ledger=$('#ledger');if(ledger.hidden)return;
 const table=$('.table-wrap');
 // On touch screens, vertical movement belongs to the page, not a short nested table.
 if(matchMedia('(max-width:650px), (pointer:coarse)').matches){
  ledger.style.height='auto';ledger.style.minHeight='0';ledger.style.maxHeight='none';
  table.style.height='auto';table.style.flex='0 0 auto';table.style.maxHeight='none';
  requestAnimationFrame(updateTableScrollHint);return;
 }
 ledger.style.maxHeight='';table.style.height='';table.style.flex='';
 const viewport=window.visualViewport, bottom=(viewport?.height??innerHeight)+(viewport?.offsetTop??0);
 const railTop=matchMedia('(max-width:650px)').matches?$('.rail').getBoundingClientRect().top:bottom;
 const available=Math.min(bottom,railTop)-ledger.getBoundingClientRect().top-16;
 // On short or heavily zoomed screens, allow normal page scrolling instead of clipping controls.
 ledger.style.height=available>=440?`${Math.min(850,available)}px`:'auto';
 ledger.style.minHeight='0';
 table.style.maxHeight=available>=440?'none':'45dvh';
}
window.addEventListener('resize',fitLedgerViewport);
$('.skip').onclick=event=>{
 event.preventDefault();
 $('#content').focus();
};
window.addEventListener('hashchange',()=>{if(location.hash.slice(1)!==page)route(true)});
document.body.classList.remove('rail-expanded');
$('#previous-page').onclick=()=>{tablePage=Math.max(0,tablePage-1);drawTable()};
$('#next-page').onclick=()=>{tablePage++;drawTable()};
$('#page-size').onchange=()=>{tablePage=0;if(state)drawTable()};
route();
refresh();
new ResizeObserver(updateTableScrollHint).observe($('.table-wrap'));
$('#sheets').addEventListener('click',event=>{if(event.target.closest('button'))requestAnimationFrame(()=>$('.table-wrap').scrollTo({top:0,left:0}))});


function drawInsights(){
 const m=state.metrics||{};
 function bars(items,percent=false){
  const valid=items.filter(x=>Number.isFinite(x[1]));
  if(!valid.length)return '<p class="empty chart-empty">No saved figures available for this chart.</p>';
  const max=Math.max(...valid.map(x=>Math.abs(x[1])),1);
  return '<div class="bar-chart" role="list">'+items.map(([label,value])=>`<div class="bar-row" role="listitem"><div><span>${esc(label)}</span><strong>${Number.isFinite(value)?(percent?value.toFixed(1)+'%':money(value)):'Unavailable'}</strong></div><div class="bar-track"><span class="${value<0?'negative':''}" style="width:${Number.isFinite(value)?Math.abs(value)/max*100:0}%"></span></div></div>`).join('')+'</div>';
 }
 const month=v=>{const d=new Date(typeof v==='number'?(v-25569)*86400000:v);return v==null||isNaN(d)?'Unknown month':d.toLocaleDateString('en',{month:'short',year:'2-digit',timeZone:'UTC'})};
 const margins=(state.trend||[]).filter(r=>Number.isFinite(r[1])&&r[1]!==0&&Number.isFinite(r[2])).map(r=>[month(r[0]),r[2]/r[1]*100]);
 const cards=[['Profit breakdown','Saved revenue, gross profit and net profit · EGP',bars([['Revenue',m.Revenue],['Gross profit',m['Gross profit']],['Net profit',m['Net profit']]])],['Cash & outstanding balances','Separate balances · EGP',bars([['Cash',m.Cash],['Customer receivables',m.Receivables],['Supplier payables',m.Payables]])],['Monthly net margin','Net profit ÷ revenue · months with nonzero revenue',bars(margins,true)]];
 $('#insights').innerHTML=cards.map(([title,subtitle,content])=>`<article class="panel insight-card"><div class="panel-head"><div><h2>${title}</h2><p>${subtitle}</p></div></div>${content}</article>`).join('');
}
