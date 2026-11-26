"""Tab highlight alignment on route entry, fast switches, scroll and resize."""
import threading
from functools import partial
from pathlib import Path
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from playwright.sync_api import sync_playwright, expect
preview=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=str(Path(__file__).resolve().parents[1]/'studio/public')))
threading.Thread(target=preview.serve_forever,daemon=True).start()
state={'assistantConfigured':False,'metrics':{},'trend':[],'sheets':[{'name':n,'headers':['ID'],'fields':['ID'],'rows':[['Test']],'editable':True} for n in ['Job Costing','Sales','Receipts','Filament stock','Filament Inventory','AP Aging','Costs & Bills','Supplier Payments']]}
with sync_playwright() as p:
 browser=p.chromium.launch(args=['--disable-gpu']);page=browser.new_page(viewport={'width':1200,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 page.route('**/api/state',lambda r:r.fulfill(json=state));page.goto(f'http://127.0.0.1:{preview.server_port}/#orders')
 expect(page.locator('#table-caption')).to_have_text('Job Costing')
 def aligned():
  page.wait_for_function("""()=>{const a=document.querySelector('#sheets .selected').getBoundingClientRect(),b=document.querySelector('.sheet-glass').getBoundingClientRect();return Math.max(Math.abs(a.x-b.x),Math.abs(a.y-b.y),Math.abs(a.width-b.width),Math.abs(a.height-b.height))<1.1}""",timeout=15000)
  delta=page.evaluate('''()=>{const a=document.querySelector('#sheets .selected').getBoundingClientRect(),b=document.querySelector('.sheet-glass').getBoundingClientRect();return Math.max(Math.abs(a.x-b.x),Math.abs(a.y-b.y),Math.abs(a.width-b.width),Math.abs(a.height-b.height))}''')
  if delta>=1.1:
   print(page.evaluate("""()=>{let s=document.querySelector('#sheets'),a=s.querySelector('.selected'),b=s.querySelector('.sheet-glass');return {hash:location.hash,scroll:s.scrollLeft,offset:a.offsetLeft,style:s.getAttribute('style'),a:a.getBoundingClientRect().toJSON(),b:b.getBoundingClientRect().toJSON(),transform:getComputedStyle(b).transform}}"""),flush=True)
  assert delta<1.1,delta
  assert page.locator('#sheets .selected').evaluate('(e)=>getComputedStyle(e).backgroundColor')=='rgba(0, 0, 0, 0)'
 for width in [1200,390,768]:
  page.set_viewport_size({'width':width,'height':900})
  for route in ['orders','suppliers','filament','ledger','orders']:
   page.evaluate('(r)=>location.hash=r',route);aligned()
   page.locator('#sheets button').last.click();aligned()
   page.evaluate("document.querySelectorAll('#sheets button').forEach(b=>b.click())");aligned()
  print('PASS aligned single highlight and rapid switching at width',width,flush=True)
 page.emulate_media(reduced_motion='reduce');assert page.locator('.sheet-glass').evaluate('(e)=>getComputedStyle(e).transitionDuration')=='0s'
 page.screenshot(path='/tmp/print-studio-tabs.png');assert not errors,errors
 browser.close()
preview.shutdown()
