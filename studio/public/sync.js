(() => {
 const notice=document.getElementById('sync-notice'),noticeText=document.getElementById('sync-notice-text');
 const review=document.getElementById('sync-review'),dialog=document.getElementById('sync-dialog');
 let status=null,busy=false,lastSync=null;
 function render(){
  if(!status?.enabled){notice.hidden=true;return}
  const conflicts=status.conflicts||[];
  notice.hidden=!(conflicts.length||status.error);
  noticeText.textContent=conflicts.length?`${conflicts.length} spreadsheet change${conflicts.length===1?'':'s'} need review.`:status.error?'Spreadsheet sync needs attention.': '';
  review.hidden=!(conflicts.length||status.error);
  review.textContent=conflicts.length?'Review conflicts':'View details';
  document.getElementById('sync-summary').textContent=status.error|| (conflicts.length?'Both versions changed. Choose the version to keep for each record. Sync waits until all conflicts are resolved.':status.lastSync?`Syncs every minute. Last synced ${new Date(status.lastSync).toLocaleString()}.`:'First sync is pending. Records are saved in the database.');
  const list=document.getElementById('sync-conflicts');list.replaceChildren();
  for(const conflict of conflicts){
   const section=document.createElement('section');section.className='sync-conflict';
   const heading=document.createElement('h3');heading.textContent=`${conflict.sheet} · row ${conflict.row}`;section.append(heading);
   const versions=document.createElement('div');versions.className='sync-versions';
   for(const [choice,label] of [['database','Dashboard'],['excel','Excel']]){
    const version=document.createElement('div');const title=document.createElement('h4');title.textContent=label;
    const content=document.createElement('pre');content.textContent=JSON.stringify(conflict[choice],null,2);
    const button=document.createElement('button');button.type='button';button.className='soft';button.textContent=`Keep ${label} version`;button.disabled=busy;
    button.onclick=async()=>{busy=true;render();try{const response=await fetch('/api/sync/resolve',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:conflict.token,choice})});const result=await response.json();if(!response.ok)throw Error(result.error);status=result;render();}catch(e){document.getElementById('sync-summary').textContent=e.message;}finally{busy=false;list.querySelectorAll('button').forEach(b=>b.disabled=false)}};
    version.append(title,content,button);versions.append(version);
   }
   section.append(versions);list.append(section);
  }
 }
 async function poll(){
  if(busy)return;
  try{const response=await fetch('/api/sync',{cache:'no-store'});if(!response.ok)return;status=await response.json();render();
   if(lastSync&&status.lastSync!==lastSync&&!document.querySelector('dialog[open]')&&typeof refresh==='function')refresh();
   lastSync=status.lastSync;
  }catch{notice.hidden=false;noticeText.textContent='Spreadsheet sync status is unavailable.';review.hidden=true}
 }
 window.addEventListener('app:resume',poll);
 review.onclick=()=>{dialog.showModal();poll()};poll();setInterval(poll,30000);
})();
