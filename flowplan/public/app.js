const svg = document.querySelector('#graph');
const world = document.querySelector('#world');
const nodesLayer = document.querySelector('#nodes');
const edgesLayer = document.querySelector('#edges');
const canvas = document.querySelector('#canvas');
const inspector = document.querySelector('#inspector');
const saveState = document.querySelector('#save-state');
const W = 1800, H = 680, CARD_W = 260, CARD_H = 122;
fetch('/api/config').then(response => response.json()).then(config => {
  const url = new URL(config.dashboardUrl);
  if (['https:', 'http:'].includes(url.protocol)) document.querySelector('#dashboard-link').href = url.href;
}).catch(() => {});
let plan, positions = {}, selected = null, query = '', zoom = .73, tx = 22, ty = 65;
let pointerMode = null, pointerStart = null, saveTimer;
const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const req = async (path, options = {}) => {
  const response = await fetch(path, {headers: {'Content-Type':'application/json', ...(options.headers || {})}, ...options});
  if (!response.ok) throw new Error(`Request failed (${response.status})`);
  return response.json();
};
function p(id) { return positions[id] || {x:100,y:100}; }
function point(event) { const pt = svg.createSVGPoint(); pt.x = event.clientX; pt.y = event.clientY; return pt.matrixTransform(svg.getScreenCTM().inverse()); }
function worldPoint(event) { const pt = point(event); return {x:(pt.x-tx)/zoom,y:(pt.y-ty)/zoom}; }
function setTransform() { world.setAttribute('transform', `translate(${tx} ${ty}) scale(${zoom})`); }
function render() {
  if (!plan) return;
  const ids = new Set(plan.steps.map(card => card.id));
  edgesLayer.innerHTML = plan.steps.flatMap(card => (card.dependencies || []).filter(id => ids.has(id)).map(dep => {
    const a = p(card.id), b = p(dep), x1 = a.x + CARD_W/2, y1 = a.y + CARD_H/2, x2 = b.x + CARD_W/2, y2 = b.y + CARD_H/2;
    const bend = Math.max(36, Math.abs(x2-x1)*.36);
    const c1 = x1 + (x2>=x1?bend:-bend), c2 = x2 - (x2>=x1?bend:-bend);
    const related = selected && (card.id===selected || dep===selected) ? ' is-related' : '';
    return `<path class="edge${related}" d="M ${x1} ${y1} C ${c1} ${y1}, ${c2} ${y2}, ${x2} ${y2}"/>`;
  })).join('');
  nodesLayer.innerHTML = plan.steps.map(card => {
    const pos=p(card.id), text=`${card.title} ${card.description} ${(card.files||[]).join(' ')}`.toLowerCase();
    const dim=query && !text.includes(query) ? ' dim' : '';
    const hit=query && text.includes(query) ? ' search-hit' : '';
    const active=selected===card.id?' selected':'';
    const title=card.title.length>24?`${esc(card.title.slice(0,23))}…`:esc(card.title);
    return `<g class="node${dim}${hit}${active}" data-id="${esc(card.id)}" transform="translate(${pos.x} ${pos.y})" tabindex="0" role="button" aria-label="${esc(card.title)}">
      <rect width="${CARD_W}" height="${CARD_H}" rx="13"/>
      <circle class="node-dot" cx="20" cy="22" r="4"/>
      <text class="node-kind" x="31" y="25">${esc((card.type||'component').toUpperCase())}</text>
      <text class="node-title" x="17" y="57">${title}</text>
      <text class="node-meta" x="17" y="82">${(card.files||[]).length} files · ${(card.dependencies||[]).length} dependencies</text>
      <text class="node-meta" x="17" y="103">${esc((card.files||[])[0]||'Project component')}</text>
    </g>`;
  }).join('');
  setTransform();
  document.querySelector('#node-count').textContent=plan.steps.length;
}
function showDetails(id) {
  selected=id; render();
  const card=plan.steps.find(item=>item.id===id); if(!card)return;
  const deps=(card.dependencies||[]).map(dep=>plan.steps.find(item=>item.id===dep)).filter(Boolean);
  const dependents=plan.steps.filter(item=>(item.dependencies||[]).includes(id));
  inspector.innerHTML=`<div><span class="inspect-icon">↗</span><p class="kicker">COMPONENT DETAILS</p><h2>${esc(card.title)}</h2><span class="detail-type">${esc(card.type||'component')}</span><p class="detail-description">${esc(card.description||'No description available.')}</p>
    <section class="detail-section"><h3>Files and docs</h3><div class="file-list">${(card.files||[]).map(file=>`<div class="file-chip">${esc(file)}</div>`).join('')||'<p>No files listed.</p>'}</div></section>
    <section class="detail-section"><h3>Depends on · ${deps.length}</h3><div class="connection-list">${deps.map(item=>`<div class="connection-item" data-jump="${esc(item.id)}">${esc(item.title)}<span>Used by ${esc(card.title)}</span></div>`).join('')||'<p>Runs independently in this map.</p>'}</div></section>
    <section class="detail-section"><h3>Used by · ${dependents.length}</h3><div class="connection-list">${dependents.map(item=>`<div class="connection-item" data-jump="${esc(item.id)}">${esc(item.title)}<span>Depends on ${esc(card.title)}</span></div>`).join('')||'<p>No other mapped component depends on this.</p>'}</div></section></div>`;
}
function scheduleSave() {
  saveState.textContent='Saving layout…'; clearTimeout(saveTimer);
  saveTimer=setTimeout(async()=>{try{await req(`/api/plans/${encodeURIComponent(plan.id)}/positions`,{method:'POST',body:JSON.stringify(positions)});saveState.textContent='Layout saved';}catch{saveState.textContent='Could not save';saveState.classList.add('error');}},450);
}
function fit() { zoom=.73;tx=22;ty=65;setTransform(); }
function zoomAt(event,next) { const pt=point(event), before={x:(pt.x-tx)/zoom,y:(pt.y-ty)/zoom};zoom=Math.min(1.4,Math.max(.36,next));tx=pt.x-before.x*zoom;ty=pt.y-before.y*zoom;setTransform(); }
svg.addEventListener('pointerdown',event=>{
  const card=event.target.closest('[data-id]');
  svg.setPointerCapture(event.pointerId);
  const pt=point(event);
  if(card){const id=card.dataset.id, wp=worldPoint(event), pos=p(id);pointerMode={kind:'node',id,dx:wp.x-pos.x,dy:wp.y-pos.y,moved:false};showDetails(id);}
  else pointerMode={kind:'pan',x:pt.x,y:pt.y,tx,ty};
});
svg.addEventListener('pointermove',event=>{
  if(!pointerMode)return;
  const pt=point(event);
  if(pointerMode.kind==='pan'){tx=pointerMode.tx+pt.x-pointerMode.x;ty=pointerMode.ty+pt.y-pointerMode.y;setTransform();}
  else {const wp=worldPoint(event);positions[pointerMode.id]={x:Math.round(wp.x-pointerMode.dx),y:Math.round(wp.y-pointerMode.dy)};pointerMode.moved=true;render();}
});
svg.addEventListener('pointerup',()=>{if(pointerMode?.kind==='node'&&pointerMode.moved)scheduleSave();pointerMode=null;});
svg.addEventListener('pointercancel',()=>pointerMode=null);
svg.addEventListener('wheel',event=>{event.preventDefault();zoomAt(event,zoom*(event.deltaY<0?1.1:.9));},{passive:false});
svg.addEventListener('click',event=>{const jump=event.target.closest('[data-jump]');if(jump){showDetails(jump.dataset.jump);return;}const card=event.target.closest('[data-id]');if(card)showDetails(card.dataset.id);});
inspector.addEventListener('click',event=>{const jump=event.target.closest('[data-jump]');if(jump)showDetails(jump.dataset.jump);});
svg.addEventListener('keydown',event=>{if((event.key==='Enter'||event.key===' ')&&event.target.matches('[data-id]')){event.preventDefault();showDetails(event.target.dataset.id);}});
document.querySelector('#zoom-in').onclick=()=>zoomAt({clientX:canvas.getBoundingClientRect().left+canvas.clientWidth/2,clientY:canvas.getBoundingClientRect().top+canvas.clientHeight/2},zoom*1.15);
document.querySelector('#zoom-out').onclick=()=>zoomAt({clientX:canvas.getBoundingClientRect().left+canvas.clientWidth/2,clientY:canvas.getBoundingClientRect().top+canvas.clientHeight/2},zoom/1.15);
document.querySelector('#zoom-reset').onclick=fit;
document.querySelector('#search').addEventListener('input',event=>{query=event.target.value.trim().toLowerCase();render();});
document.addEventListener('keydown',event=>{if(event.key==='/'&&!['INPUT','TEXTAREA'].includes(document.activeElement.tagName)){event.preventDefault();document.querySelector('#search').focus();}if(event.key==='Escape')document.querySelector('#search').blur();});
(async()=>{try{const state=await req('/api/state');plan=state.plans[0];if(!plan)throw new Error('The project map has no plan yet.');positions=state.positions?.[plan.id]||{};for(const card of plan.steps)if(!positions[card.id])positions[card.id]={x:100,y:100};document.querySelector('#plan-title').textContent=plan.title;document.querySelector('#plan-description').textContent=plan.description;document.querySelector('#loading').classList.add('hidden');render();saveState.textContent='Ready';}catch(error){document.querySelector('#loading').innerHTML=`<span class="error">${esc(error.message)} Refresh this page to retry.</span>`;}})();
