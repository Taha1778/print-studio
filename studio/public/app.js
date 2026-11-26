const $=s=>document.querySelector(s), esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));let state=null,selected=0;
async function req(url,opts={}){const r=await fetch(url,{cache:'no-store',headers:{'Content-Type':'application/json'},...opts});const d=await r.json();if(!r.ok){const e=Error(d.error||'Request failed');e.safeToRetry=d.safeToRetry===true;throw e;}return d}
function money(x){if(x==null||x==='')return '—';let n=Number(String(x).replace(/,/g,''));return Number.isFinite(n)?new Intl.NumberFormat('en-US',{maximumFractionDigits:0}).format(n)+' EGP':esc(x)}
function draw(){const ms=state.metrics||{};const items=[['Revenue',ms.Revenue],['Gross profit',ms['Gross profit']],['Net profit',ms['Net profit']],['Cash',ms.Cash],['Receivables',ms.Receivables],['Payables',ms.Payables],['Inventory',ms.Inventory]];$('#metrics').innerHTML=items.map((x,i)=>`<div class="metric"><label>${esc(x[0])}</label><strong>${money(x[1])}</strong></div>`).join('');
const sheets=state.sheets||[];if(!sheets.length){$('#sheets').innerHTML='<span class="empty small">No workbook tables found.</span>';return}const allowed=pages[page].tables;
const indices=allowed?allowed.map(name=>sheets.findIndex(sheet=>sheet.name===name)).filter(i=>i>=0):sheets.map((_,i)=>i);
if(!indices.includes(selected))selected=indices[0]??0;
$('#sheets').innerHTML='<span class="sheet-glass" aria-hidden="true"></span>'+indices.map(i=>{const s=sheets[i];return`<button class="${i===selected?'selected':''}" data-i="${i}" aria-pressed="${i===selected}">${esc(s.name)}</button>`}).join('');document.querySelectorAll('.sheet-tabs button').forEach(b=>b.onclick=()=>{if(+b.dataset.i===selected)return;selected=+b.dataset.i;const glass=$('#sheets .sheet-glass'),previous=glass?.getBoundingClientRect();document.querySelectorAll(".sheet-tabs button").forEach(tab=>{const active=tab===b;tab.classList.toggle("selected",active);tab.setAttribute("aria-pressed",String(active))});revealSheetTab(b);drawTable();positionSheetGlass(false,previous);const area=$('.table-wrap');area.classList.remove('table-switch-enter');void area.offsetWidth;area.classList.add('table-switch-enter')});positionSheetGlass(true);drawTable();drawTrend();drawEquity();drawInsights();requestAnimationFrame(fitLedgerViewport);}
let tablePage=0, sortColumn=-1, sortDirection=1, lastTable='';
function drawTable(){
 const sheet=state.sheets[selected]; if(!sheet)return;
 if(lastTable!==sheet.name){tablePage=0;sortColumn=-1;lastTable=sheet.name}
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
 if(!values.length){$('#chart').innerHTML='<div class="empty">No saved monthly figures. Recalculate and save the workbook in Excel.</div>';return}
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
   return '<path d="'+path+'" fill="none" stroke="'+['#a5c1ad','#cfb484'][i]+'" stroke-width="3"/>';
 });
 $('#chart').innerHTML='<svg viewBox="0 0 680 175" role="img" aria-label="Monthly revenue and net profit in EGP"><line x1="32" x2="648" y1="'+y(0)+'" y2="'+y(0)+'" stroke="#717b76"/>'+lines.join('')+rows.flatMap((r,i)=>[1,2].filter(c=>Number.isFinite(r[c])).map(c=>'<circle cx="'+x(i)+'" cy="'+y(r[c])+'" r="'+(i===focused?6:4)+'" opacity="'+(focused<0||i===focused?1:.28)+'" fill="'+(c===1?'#a5c1ad':'#cfb484')+'"><title>'+esc(monthLabel(r[0]))+' · '+(c===1?'Revenue':'Net profit')+': '+money(r[c])+'</title></circle>')).join('')+rows.map((r,i)=>'<text x="'+x(i)+'" y="169" text-anchor="middle" fill="'+(i===focused?'#eff8f0':'#acb8af')+'" font-size="11">'+monthLabel(r[0])+'</text>').join('')+'</svg>';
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
async function refresh(){if($('#connection').disabled)return;$('#connection').disabled=true;$('#connection').innerHTML='<i></i> Reconnecting…';$('#connection').setAttribute('aria-busy','true');try{const firstLoad=!state;state=await req('/api/state');if(firstLoad&&pages[page]?.tables){const first=pages[page].tables[0];selected=Math.max(0,state.sheets.findIndex(sheet=>sheet.name===first))}$('#ai-status').textContent=state.assistantConfigured?'Ready via '+(state.assistantProvider||'OpenAI'):'Sign in to Antigravity or configure an API key';$('#ask').disabled=conversationBusy||!state.assistantConfigured;$('#connection').className='pill ok';$('#connection').innerHTML='<i></i> Records connected';$('#connection').title='Reconnect records';draw()}catch(e){$('#connection').className='pill';$('#connection').innerHTML=state?'<i></i> Offline · cached records':'<i></i> Offline';$('#connection').title=state?'Offline — showing previously loaded records':'Offline — no records loaded';toast(e.message)}finally{$('#connection').disabled=false;$('#connection').removeAttribute('aria-busy');if(refreshAfterResume){refreshAfterResume=false;refresh();}}}
function toast(m){const t=$('#toast');t.textContent=m;t.classList.add('show');setTimeout(()=>t.classList.remove('show'),2600)}
function openEntry(index=selected,values={}){let s=state?.sheets[index];if(!s?.editable)return;$('#entry-form').dataset.sheet=s.name;$('#form-title').textContent=`Add to ${s.name}`;let fields=s.fields||[];const help=['Sales','Costs & Bills','Receipts','Supplier Payments'].includes(s.name)?'<p class="sub field-help">New customer or supplier? Enter the name as you know it. For linked invoice or bill records, use the exact ID.</p>':'';$('#fields').innerHTML=help+fields.map((f,i)=>`<div class="field ${fields.length<3?'wide':''}"><label for="entry-field-${i}">${esc(f)}</label><input id="entry-field-${i}" name="${esc(f)}" placeholder="${esc(f)}" value="${esc(values[f]??'')}" ${/date/i.test(f)?'type="date"':''} ${i===0?'required':''}></div>`).join('');$('#entry-error').hidden=true;$('#entry-dialog').showModal()}
$('#entry-form').onsubmit=async e=>{
 if(e.submitter?.id!=='save-entry')return;e.preventDefault();
 const button=$('#save-entry');if(button.disabled)return;
 const values=Object.fromEntries(new FormData(e.currentTarget).entries()),sheet=e.currentTarget.dataset.sheet;
 button.disabled=true;button.textContent='Saving…';$('#entry-error').hidden=true;
 try{await req('/api/entry',{method:'POST',body:JSON.stringify({sheet,values})});$('#entry-dialog').close();toast('Entry saved');await refresh()}
 catch(err){$('#entry-error').textContent=err.message;$('#entry-error').hidden=false}
 finally{button.disabled=false;button.textContent='Save entry'}
};
$('#add-row').onclick=()=>openEntry(selected);$('#add-equity').onclick=()=>{let i=(state?.sheets||[]).findIndex(s=>s.name==='Capital & Loans');if(i>=0)openEntry(i);else toast('No equity schedule in this workbook')};$('#connection').onclick=refresh;
$('#add-filament').onclick=()=>{const d=new Date();d.setMinutes(d.getMinutes()-d.getTimezoneOffset());$('#filament-date').value=d.toISOString().slice(0,10);$('#filament-form').reset();$('#filament-date').value=d.toISOString().slice(0,10);$('#filament-dialog').showModal()};
$('#filament-form').onsubmit=async e=>{if(e.submitter?.id!=='save-filament')return;e.preventDefault();const values=Object.fromEntries(new FormData(e.currentTarget).entries());$('#save-filament').disabled=true;try{await req('/api/filament',{method:'POST',body:JSON.stringify(values)});$('#filament-dialog').close();selected=state.sheets.findIndex(s=>s.name==='Filament stock');toast('Filament added to stock');await refresh()}catch(err){toast(err.message)}finally{$('#save-filament').disabled=false}};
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
 const note=document.createElement('p');note.className='saved-report-note';note.textContent='Only the table listed above was written to. Linked Excel reports recalculate when the workbook is opened.';card.append(note);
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
 $('#chat-send-label').textContent=busy?'…':'➤';$('#chat-reply').disabled=busy;$('#ask').disabled=busy||!state?.assistantConfigured;
}
async function askInConversation(){
 setConversationBusy(true);$('#ai-status').textContent='The assistant is responding in chat';

 try{
  const result=await req('/api/assistant',{method:'POST',body:JSON.stringify({conversation:aiConversation,confirmationToken}),signal:AbortSignal.timeout(150000)});
  if(typeof result.clarification==='string'){
   confirmationToken=result.confirmationToken||null;aiConversation.push({role:'assistant',content:result.clarification});conversationAction=result.action||null;
   addChatMessage('assistant',result.clarification);showConversationAction();$('#ai-status').textContent='The assistant needs another detail';$('#chat-reply').placeholder='Answer the assistant…';
   return;
  }
  if(!result.saved||!Number.isInteger(result.row))throw Error('The workbook did not confirm the save. Check your records before starting this entry again.');
  confirmationToken=null;addSavedSummary(result);
  const view=document.createElement('button');view.type='button';view.className='soft';view.textContent='View saved table';view.onclick=()=>viewSavedTable(result.sheet);$('#chat-log').append(view);
  if(result.related_step){const next=document.createElement('button');next.type='button';next.className='soft';next.textContent='Draft the next step';next.onclick=()=>{leaveAssistant();$('#prompt').value=result.related_step;beginConversation()};$('#chat-log').append(next)}$('#chat-composer').hidden=true;$('#draft-intro').textContent='This entry was saved to your records.';
  $('#prompt').value='';$('#ai-status').textContent='Saved to your records';setAiFeedback(`Saved to ${result.sheet}, row ${result.row}.`,'success');refresh();
 }catch(error){
  const message=error.name==='TimeoutError'?'The assistant took too long to respond. Check the records before retrying in case the entry was saved.':error.message||'The assistant could not complete this entry.';
  addChatMessage('status',error.safeToRetry?message:`${message} Close this conversation and check the workbook before starting again.`);$('#chat-composer').hidden=true;$('#ai-status').textContent=error.safeToRetry?'No entry saved — you can retry':'Could not confirm the result';setAiFeedback(message,'error');
  if(error.safeToRetry){const retry=document.createElement('button');retry.type='button';retry.className='soft';retry.textContent='Retry this request';retry.onclick=()=>{retry.remove();$('#chat-composer').hidden=false;askInConversation()};$('#chat-log').append(retry)}
 }finally{setConversationBusy(false);if(!$('#chat-composer').hidden&&page==='assistant')$('#chat-reply').focus()}
}
function beginConversation(){
 const message=$('#prompt').value.trim();
 if(!message){setAiFeedback('Describe the transaction first, then choose Draft entry.','error');$('#prompt').focus();return}
 if($('#ask').disabled||!state?.assistantConfigured)return;
 setAiFeedback('');confirmationToken=null;$('#resume-chat').hidden=false;aiConversation=[{role:'user',content:message}];conversationAction=null;$('#chat-log').replaceChildren();$('#chat-composer').hidden=false;$('#chat-reply').value='';$('#chat-reply').placeholder='Type your answer…';
 $('#review-title').textContent='Transaction assistant';$('#draft-intro').textContent='I’ll keep asking until I have enough information to save the entry.';
 addChatMessage('user',message);openAssistant();askInConversation();
}
function sendConversationReply(){
 const message=$('#chat-reply').value.trim();if(conversationBusy||!state?.assistantConfigured)return;if(!message){$('#chat-reply').focus();return;}
 if(!aiConversation.length){$('#prompt').value=message;beginConversation();return;}
 conversationAction=null;$('.chat-guided-action')?.remove();aiConversation.push({role:'user',content:message});addChatMessage('user',message);$('#chat-reply').value='';askInConversation();
}
$('#ask').onclick=beginConversation;$('#chat-send').onclick=sendConversationReply;
$('#chat-reply').addEventListener('keydown',event=>{if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing){event.preventDefault();sendConversationReply()}});
function openAssistant(){location.hash='#assistant';$('#review-dialog').hidden=false;$('#chat-welcome').hidden=true;}
function leaveAssistant(){location.hash='#overview';}
function resetConversation(){
 if(conversationBusy)return;
 aiConversation=[];confirmationToken=null;conversationAction=null;$('#chat-log').replaceChildren();$('#review-dialog').hidden=true;$('#chat-welcome').hidden=false;$('#chat-composer').hidden=false;$('#chat-reply').value='';$('#chat-reply').placeholder='Message Antigravity…';$('#resume-chat').hidden=true;$('#chat-reply').focus();
}
$('#new-chat').onclick=resetConversation;

// Closing keeps the conversation and any pending result available through Resume chat.
$('#prompt').addEventListener('input',()=>{if($('#ai-feedback').classList.contains('error'))setAiFeedback('')});
$('#prompt').addEventListener('keydown',event=>{if((event.ctrlKey||event.metaKey)&&event.key==='Enter'){event.preventDefault();beginConversation()}});



const pages = {
 assistant: {title:'Antigravity', help:'Your AI assistant'},
 overview: {title:'Business overview', help:'Accrual accounting in EGP'},
 charts: {title:'Charts', help:'Monthly revenue and net profit from accounting records'},
 filament: {title:'Filament inventory', help:'Review stock by SKU and find movements by color or job ID.', tables:['Filament stock','Filament Inventory']},
 suppliers: {title:'Supplier dues', help:'Use AP Aging to review outstanding amounts by age. Open bills for due dates and Supplier Payments for settlements.', tables:['AP Aging','Costs & Bills','Supplier Payments']},
 income: {title:'Money in', help:'Review earned income, cash receipts and unpaid customer invoices.', tables:['Income Statement','Sales','Receipts','AR Aging']},
 orders: {title:'Orders & IDs', help:'Find jobs, invoice IDs and customer records.', tables:['Job Costing','Sales','Receipts']},
 ledger: {title:'Workbook tables', help:'Browse the complete set of ledgers and reports.', tables:null},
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
 item.setAttribute('role','menuitem');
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
document.addEventListener('keydown',event=>{if(event.key==='Escape')closeMobileMore()});
function positionGlass(){
 const active=links.find(link=>link.getAttribute('aria-current')==='page');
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
 const ledger=Object.hasOwn(current,'tables');
 $('#page-title').textContent=current.title;
 $('#page-sub').textContent=current.help;$('#page-sub').hidden=page==='assistant';
 $('#assistant').hidden=$('#metrics').hidden=page!=='overview';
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
 if(focus){window.scrollTo(0,0);}requestAnimationFrame(fitLedgerViewport);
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
function syncKeyboardViewport(){
 const viewport=window.visualViewport;
 // Mobile Safari can report transient visualViewport dimensions during keyboard
 // animation. Keep app chrome stable; only use those values to scroll the dialog.
 document.documentElement.style.setProperty('--keyboard-vv-height',`${viewport?.height??window.innerHeight}px`);
 const layoutHeight=Math.max(window.innerHeight,document.documentElement.clientHeight);
 const keyboardInset=Math.max(0,layoutHeight-((viewport?.height??window.innerHeight)+(viewport?.offsetTop??0)));
 const visualHeight=viewport?.height??window.innerHeight;
 const screenHeight=window.screen?.height??layoutHeight;
 const keyboardVisible=keyboardInset>140||(screenHeight-visualHeight>140&&visualHeight<screenHeight*.78);
 const keyboardOpen=document.activeElement?.id==='chat-reply'&&keyboardVisible;
 document.documentElement.style.setProperty('--keyboard-bottom-inset',`${keyboardOpen?keyboardInset:0}px`);
 document.body.classList.toggle('chat-keyboard-open',keyboardOpen);
 document.documentElement.style.setProperty('--keyboard-vv-top',`${viewport?.offsetTop??0}px`);
 positionGlass();positionSheetGlass();fitLedgerViewport();
 requestAnimationFrame(keepFocusedFieldVisible);
}
function keepFocusedFieldVisible(){
 const field=document.activeElement;
 if(!field?.matches('input,textarea,select'))return;
 const dialog=field.closest('dialog[open]');
 if(!dialog){
  if(field.id==='chat-reply'){
   // The composer is anchored to the visual viewport while the keyboard is open.
   return;
  }
  return;
 }
 const viewport=window.visualViewport;
 const top=viewport?.offsetTop??0;
 const bottom=top+(viewport?.height??window.innerHeight);
 const rect=field.getBoundingClientRect();
 const margin=16;
 if(rect.bottom>bottom-margin)dialog.scrollBy({top:rect.bottom-(bottom-margin),behavior:'smooth'});
 else if(rect.top<top+margin)dialog.scrollBy({top:rect.top-(top+margin),behavior:'smooth'});
}
window.visualViewport?.addEventListener('resize',syncKeyboardViewport);
window.visualViewport?.addEventListener('scroll',syncKeyboardViewport,{passive:true});
window.addEventListener('resize',syncKeyboardViewport);
document.addEventListener('focusin',event=>{
 if(!event.target?.matches('input,textarea,select')||(!event.target.closest('dialog[open]')&&event.target.id!=='chat-reply'))return;
 // Prevent the browser's delayed focus scroll from fighting the dialog's own
 // keyboard-aware scroll. Inputs use >=16px text to avoid iOS focus zoom.
 syncKeyboardViewport();
 setTimeout(keepFocusedFieldVisible,120);
 setTimeout(keepFocusedFieldVisible,360);
});
document.addEventListener('focusout',event=>{if(event.target?.id==='chat-reply')setTimeout(syncKeyboardViewport,0)});
syncKeyboardViewport();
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
